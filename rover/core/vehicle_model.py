"""Model (MVC): trạng thái và mọi quy tắc an toàn của MỘT xe. Không biết gì về WebSocket, trang web hay pymavlink; nói chuyện với xe qua VehicleLink (rover/hal.py).

Cần ga không tự về 0 khi buông tay, nên Model phải tự đưa ga về 0 khi có sự cố. Cơ chế là "lượt lái" (epoch):
- Mỗi lệnh lái phải kèm số epoch hiện tại; lệnh mang số cũ bị bỏ qua.
- Mọi sự cố (mất lệnh từ người lái, mất xe, xe khóa, dừng khẩn) đều đưa ga, lái về 0 và tăng epoch.
- Trang web thấy epoch mới thì kéo cần ga trên màn hình về 0 rồi mới gửi lệnh với số mới.
Nhờ vậy các gói lệnh cũ bị kẹt trên mạng rồi tới dồn một lúc không thể làm xe chạy lại.

Quyền lái cũng nằm ở đây vì là quy tắc an toàn: mỗi xe một người lái, chỉ lệnh của người đó có tác dụng. Mất người lái thì
xe bị khóa, và chỉ khi xe đã khóa và đứng yên thì quyền lái mới nhả cho người khác.
"""

import math
import time
from collections import deque
from dataclasses import replace

from rover .core .activity import Activity
from rover .core .model import ArmAck, Attitude, GpsPosition, GpsSpeed, Heartbeat, LinkState, LocalPosition
from rover .core .vehicle import ArmControl, DriveController, LinkMonitor, VehicleProfile
from rover .hal import DriveHistory, VehicleLink

# Quá thời gian này không có lệnh nào từ người lái thì coi là mất người lái (trang web gửi 20 lệnh / giây, tức cho phép mất khoảng 8 lệnh liền).
COMMAND_TIMEOUT_S = 0.4
# Người lái còn mở trang nhưng im lặng quá lâu (ví dụ khóa màn hình rồi bỏ đi) thì mất luôn quyền lái.
SEAT_TIMEOUT_S = 5.0
# Coi là đứng yên khi xe đã khóa và tốc độ dưới mức này liên tục một lúc (xe đứng yên vẫn báo khoảng 0,05 m/s).
STOPPED_SPEED = 0.15
STOPPED_FOR_S = 0.3
# Khi không có tốc độ GPS thì chỉ còn số PX4 ước lượng, sai nhiều sau khi dừng gấp. Theo Gazebo, xe đứng yên sau tối đa
# 0,5 s từ lúc khóa, nên đã khóa liên tục chừng này thì cũng coi là đứng yên.
LOCKED_FOR_S = 2.0
# Số đo cũ hơn mức này thì không dùng nữa. Tốc độ GPS cũ thì quay về số PX4 ước lượng.
FRESH_S = 1.0
# Dưới mức này là nhiễu đo, hiện 0 trên màn hình.
SPEED_NOISE = 0.1
# Khoảng cách giữa hai điểm đường chạy gửi đi lưu.
TRACK_EVERY_S = 0.2


def _unit (value) -> float:
    """Đổi giá trị từ trang web thành số trong [-1, 1]; không phải số (kể cả NaN) thì trả 0."""
    if isinstance (value, bool) or not isinstance (value, (int, float)) or not math .isfinite (value):
        return 0.0
    return max (-1.0, min (1.0, float (value)))


def _key (value) -> int:
    """Hướng của phím đang giữ: -1, 0 hoặc 1; giá trị lạ từ trang web coi như không giữ."""
    return int (value) if not isinstance (value, bool) and value in (-1, 0, 1) else 0


class NoHistory:
    """Không lưu lịch sử (dùng trong test hoặc khi chạy với --no-db)."""

    def session_started (self, operator: str) -> None: ...
    def session_ended (self, reason: str) -> None: ...
    def event (self, text: str) -> None: ...
    def track (self, x: float, y: float, heading: float, speed: float | None) -> None: ...

MAX_REVERSE = 0.25       # khách hàng chốt 28/12/2026: lùi chậm, tối đa 25% ga


class VehicleModel:
    """Một xe: nhận lệnh đã được Controller chuyển vào, giữ quy tắc an toàn, gửi lệnh cho xe."""

    def __init__ (self, name: str, link: VehicleLink, profile: VehicleProfile, history: DriveHistory | None = None) -> None:
        self .name = name
        self ._link = link
        self ._profile = profile
        self ._history = history or NoHistory ()  # nơi lưu lịch sử; các hàm của nó không được chờ và không báo lỗi
        self ._monitor = LinkMonitor ()
        self ._arm = ArmControl ()
        self ._link_state = LinkState .WAITING
        self ._position: LocalPosition | None = None
        self ._position_at = 0.0
        self ._gps: tuple [float, float] | None = None  # (tốc độ, lúc nhận)
        self ._now = 0.0
        self ._activity = Activity ()
        self ._attitude: Attitude | None = None
        self._attitude_at = 0.0
        self.route: list[tuple[float, float]] = []
        self.target: int | None = None
        self._best_distance = math.inf
        self._progress_at = 0.0
        self .throttle = 0.0
        self .steer = 0.0
        # Lái bằng phím: _keys là (ga, lái, phanh) đang giữ, None là đang lái bằng cần gạt.
        # _send nhân max_steer nên bộ lái phím phải tính theo thang [-1, 1], nếu không sẽ bị nhân hai lần.
        self ._keyboard = DriveController (replace (profile, max_steer = 1.0, steer_rate_per_s = profile .steer_rate_per_s / profile .max_steer), MAX_REVERSE)
        self ._keys: tuple [int, int, bool] | None = None
        self ._keys_at = 0.0  # lần cuối tính mức ga theo phím
        self .epoch = 1
        self .emergency = False
        # Quyền lái: driver là mã của trang web đang lái (None là chưa ai lái); leaving là người đó đã đi, đang chờ xe dừng hẳn.
        self .driver = None
        self .driver_name = ""
        self .leaving = False
        self ._leave_reason = ""
        # Đường chạy: vị trí mới nhất (x, y, lúc nhận) của từng nguồn, và nguồn dùng cho lần lái này (None là chưa chọn).
        self ._places: dict [type, tuple [float, float, float]] = {}
        self ._track_source: type | None = None
        self ._tracked_at = -1.0  # lúc nhận của vị trí đã gửi gần nhất
        self ._next_track = 0.0
        self ._last_seen = 0.0
        self ._still_since: float | None = None   # tốc độ gần 0 từ lúc nào
        self ._locked_since: float | None = None  # xe báo đã khóa từ lúc nào (chỉ tính khi leaving)
        self ._lock_retry: float | None = None  # thời điểm gửi lại lệnh khóa nếu xe vẫn chưa khóa
        self .events: deque [tuple [str, str]] = deque (maxlen = 50)

    # ---- Lệnh từ Controller ----

    def take (self, who, name: str, now: float) -> bool:
        """Xin quyền lái. Trả False nếu xe đang có người lái, hoặc người cũ vừa đi mà xe chưa dừng."""
        if self .driver is not None:
            return self .driver is who and not self .leaving
        self .driver, self .driver_name, self .leaving = who, name, False
        self ._last_seen = now
        self ._track_source = None
        self.route.clear()
        self ._history .session_started (name)
        self .halt (f"{name} vào lái", now)
        return True

    def leave (self, who, reason: str, now: float) -> None:
        """Người lái nhả quyền hoặc mất kết nối: khóa xe ngay; quyền lái chỉ nhả khi xe đã dừng (xem tick)."""
        if self ._is_driver (who):
            self .leaving = True
            self ._leave_reason = reason
            self ._still_since = self ._locked_since = None
            self .lock (f"{self .driver_name} {reason}" + (", tự khóa xe" if self ._arm .armed else ""), now)

    def away (self, who, reason: str, now: float) -> None:
        """Người lái tạm rời trang (chuyển tab, khóa màn hình): khóa xe nhưng vẫn giữ quyền lái cho họ một lúc."""
        if self ._is_driver (who):
            self .lock (f"{self .driver_name} {reason}" + (", tự khóa xe" if self ._arm .armed else ""), now)

    def zero (self, who, now: float, by_button: bool = True) -> None:
        """Người lái bấm Ga = 0, hoặc trang web mất tiêu điểm (bấm sang chỗ khác)."""
        if self ._is_driver (who):
            if by_button:
                self .halt (f"{self .driver_name} bấm Ga = 0", now)
            else:
                self .halt (f"{self .driver_name} bấm ra ngoài trang, ga về 0" if self .throttle else "", now)

    def _fix(self, now: float) -> tuple[float, float] | None:
        """Vị trí Bắc, Đông và hướng phải cùng còn mới."""
        gps = self._places.get(GpsPosition)
        if not gps or not self._attitude or now - min(gps[2], self._attitude_at) > FRESH_S:
            return None
        if not all(math.isfinite(v) for v in (*gps[:2], self._attitude.yaw)):
            return None
        return gps[:2]

    def route_action(self, who, epoch, action, point, now: float) -> None:
        """US-12: sửa đường khi dừng tự chạy. Chỉ tin từ người lái mới gia hạn quyền."""
        if not self._is_driver(who) or type(epoch) is not int or epoch != self.epoch:
            return
        if self.target is not None:
            if action == "alive" and now - self._last_seen <= COMMAND_TIMEOUT_S:
                self._last_seen = now
            return
        if action == "clear":
            self.route.clear()
        elif action == "undo" and self.route:
            self.route.pop()
        elif action == "add" and len(self.route) < 24:
            if not isinstance(point, list) or len(point) != 2:
                return
            if not all(type(v) in (int, float) and -10000 <= v <= 10000 for v in point):
                return
            origin = self.route[-1] if self.route else self._fix(now)
            if origin and math.dist(point, origin) <= 50:
                self.route.append(tuple(point))
        elif action == "start" and self.route and self.can_drive():
            position = self._fix(now)
            if position is None or self._lock_retry is not None or now - self._last_seen > COMMAND_TIMEOUT_S:
                return
            if math.dist(position, self.route[0]) > 50:
                self.note("điểm đầu cách xe quá 50 m, hãy chọn lại", now)
                return
            self.halt("bắt đầu lộ trình", now)
            self.target = 0
            self._last_seen = self._progress_at = now
            self._best_distance = math.inf
            self._link.send_manual_mode()

    def _follow_route(self, now: float) -> None:
        """Bám từng điểm theo spike 6. Không tự gia hạn thời gian nhận tin từ trang lái."""
        position = self._fix(now)
        if position is None:
            self.lock("mất vị trí hoặc hướng, hủy lộ trình", now)
            return
        while self.target is not None:
            north, east = self.route[self.target]
            dn, de = north - position[0], east - position[1]
            distance = math.hypot(dn, de)
            last = self.target == len(self.route) - 1
            if distance > (0.5 if last else 1.3):
                break
            if last:
                self.lock("đã tới đích, khóa xe", now)
                return
            self.target += 1
            self._best_distance = math.inf
        if distance < self._best_distance - 0.1:
            self._best_distance = distance
            self._progress_at = now
        if now - self._progress_at > 5:
            self.lock("xe không tiến gần đích, hủy lộ trình", now)
            return
        error = math.remainder(math.atan2(de, dn) - self._attitude.yaw, math.tau)
        self.steer = max(-1.0, min(1.0, 2 * error))
        self.throttle = 0.35

    def command (self, who, epoch, throttle, steer, now: float) -> bool:
        """Lệnh lái. Trả False nếu bị bỏ qua (không phải người lái, sai epoch hoặc chưa lái được)."""
        throttle, steer = max (-MAX_REVERSE, _unit (throttle)), _unit (steer)
        if not self ._accept (who, epoch, throttle, steer, "chưa mở khóa, kéo ga về 0 đã", now):
            return False
        self ._keys = None
        self .throttle, self .steer = throttle, steer
        self ._send ()
        return True

    def drive_keys (self, who, epoch, throttle_dir, steer_dir, brake, now: float) -> bool:
        """Phím đang giữ. Chỉ ghi nhận, mức ga tăng giảm dần trong tick. Trả False nếu bị bỏ qua, như command."""
        throttle_dir, steer_dir, brake = _key (throttle_dir), _key (steer_dir), brake is True
        if brake:
            throttle_dir = steer_dir = 0
        if not self ._accept (who, epoch, throttle_dir, steer_dir, "chưa mở khóa, nhả phím ra đã", now):
            return False
        if self ._keys is None:
            self ._keyboard .start (self .throttle, self .steer)
            self ._keys_at = now
        self ._keys = (throttle_dir, steer_dir, brake)
        if brake:
            self ._keyboard .stop ()
            self .throttle = self .steer = 0.0
            self ._send ()
        return True

    def _accept (self, who, epoch, throttle: float, steer: float, hint: str, now: float) -> bool:
        """Kiểm chung cho lệnh từ cần gạt và từ phím: đúng người lái, đúng epoch, xe lái được."""
        if not self ._is_driver (who):
            return False
        if epoch != self .epoch:
            return False
        self ._last_seen = now
        if self.target is not None:
            self.halt("đã chuyển về lái tay", now)
            return False
        if not self .can_drive ():
            # Đang đẩy ga khi chưa lái được: bắt về 0, để lúc mở khóa xe không vọt đi.
            if throttle:
                repeated = self .events and self .events [-1] [1] == hint
                self .halt ("" if repeated else hint, now)
            return False
        holding = self ._keys is not None and any (self ._keys [:2])  # phím vẫn đang giữ thì đã gửi ở lần bấm đầu
        if self .throttle == 0.0 and self .steer == 0.0 and (throttle or steer) and not holding:
            # Bắt đầu lái: đưa xe về Manual để thoát Hold (kết quả spike US-03b/T0).
            self ._link .send_manual_mode ()
        return True

    def request_arm (self, who, arm: bool, now: float) -> None:
        """Người lái mở khóa hoặc khóa xe."""
        if self ._is_driver (who):
            self ._last_seen = now
            self ._request_arm (arm, now)

    def _request_arm (self, arm: bool, now: float) -> None:
        """Lần nào cũng bắt đầu với ga = 0."""
        self ._lock_retry = None if arm else now + 1.0
        if arm:
            self .emergency = False
        self .halt ("", now)
        should_send, message = self ._arm .request (arm, self ._link_state)
        if should_send:
            if arm:
                self ._link .send_manual_mode ()
            self ._link .send_arm (arm)
        else:
            self .note (message, now)

    def emergency_stop (self, who, now: float) -> None:
        """Dừng khẩn: ga = 0, chốt tới khi mở khóa lại, gửi lệnh khóa."""
        if self ._is_driver (who):
            self .emergency = True
            self .note (f"{self .driver_name} bấm DỪNG KHẨN", now)
            self ._request_arm (False, now)

    def lock (self, reason: str, now: float) -> None:
        """Đưa ga về 0 và khóa xe (chỉ để ga = 0 thì xe còn trôi khoảng 3 s, khóa thì dừng trong khoảng 0,5 s)."""
        # Luôn gửi lệnh khóa, kể cả khi xe báo đang khóa: người lái có thể vừa bấm mở khóa mà xe chưa kịp báo.
        self .halt (reason, now)
        self ._request_arm (False, now)

    def halt (self, reason: str, now: float) -> None:
        """Đưa ga, lái về 0 ngay và đổi epoch để mọi lệnh cũ mất hiệu lực."""
        self .throttle = self .steer = 0.0
        self ._keys = None
        self ._keyboard .stop ()
        self.target = None
        self .epoch += 1
        self ._send ()
        if reason:
            self .note (reason, now)

    # ---- Vòng lặp ----

    def tick (self, now: float) -> None:
        """Gọi đều khoảng 30 lần / giây: đọc gói của xe, kiểm tra an toàn, gửi MANUAL_CONTROL."""
        self ._now = now
        could_drive = self .can_drive ()
        for event in self ._link .poll ():
            if isinstance (event, Heartbeat):
                self ._monitor .on_heartbeat (now)
                if self ._arm .armed is not None and self ._arm .armed != event .armed:
                    self .note ("đã mở khóa, lái được" if event .armed else "đã khóa", now)
                self ._arm .on_heartbeat (event .armed)
            elif isinstance (event, ArmAck):
                text = self ._arm .on_ack (event)
                if not event .accepted:  # được thì đã có dòng "đã mở khóa" / "đã khóa", chỉ ghi khi bị từ chối
                    self .note (f"{text} (mã {event .result})", now)
            elif isinstance (event, LocalPosition):
                self ._position, self ._position_at = event, now
                self ._places [LocalPosition] = (event .x, event .y, now)
            elif isinstance (event, GpsPosition):
                self ._places [GpsPosition] = (event .x, event .y, now)
            elif isinstance (event, GpsSpeed):
                self ._gps = (event .speed, now)
            elif isinstance (event, Attitude):
                self ._attitude = event
                self._attitude_at = now

        state = self ._monitor .state (now)
        if state != self ._link_state:
            self .note ("đã thấy xe" if state == LinkState .CONNECTED else "mất tín hiệu xe", now)
            self ._link_state = state

        if could_drive and not self .can_drive ():
            self .halt ("", now)  # lý do đã có ở dòng "đã khóa" hoặc "mất tín hiệu xe"
        elif self .driver is not None and self .can_drive () and self ._lock_retry is None and now - self ._last_seen > COMMAND_TIMEOUT_S:
            self .lock (f"{self .driver_name} bị đứng mạng, khóa xe", now)
        if self.target is not None:
            self._follow_route(now)
        self ._keep_locking (now)
        self ._track (now)
        self ._update_seat (now)
        if self ._keys is not None:
            self ._keyboard .update (*self ._keys, now - self ._keys_at)
            self ._keys_at = now
            self .throttle, self .steer = self ._keyboard .setpoint ()
        speed = self ._shown_speed ()
        if speed is not None or self .throttle:  # không biết tốc độ thì không được ghi là xe đã dừng
            doing = self ._activity .update (self .throttle, self .steer, speed or 0.0, now)
            if doing:
                self .note (doing, now)
        self ._send ()

    def _keep_locking (self, now: float) -> None:
        """Gói lệnh khóa có thể mất hoặc bị từ chối: gửi lại mỗi giây tới khi xe báo đã khóa."""
        if self ._lock_retry is None:
            return
        if self ._arm .armed is False:
            self ._lock_retry = None
        elif now >= self ._lock_retry and self ._link_state == LinkState .CONNECTED:
            self ._link .send_arm (False)
            self ._lock_retry = now + 1.0
            self .note ("chưa khóa được, thử lại", now)

    def _track (self, now: float) -> None:
        """Gửi điểm đường chạy đi lưu khi xe còn người giữ quyền lái, kể cả lúc họ vừa rời mà xe chưa dừng."""
        if self .driver is None or now < self ._next_track or self ._link_state != LinkState .CONNECTED:
            return
        if self ._track_source is None:
            # Hai nguồn có gốc tọa độ khác nhau, đổi giữa chừng thì đường vẽ bị nhảy: chọn một lần cho cả lần lái, ưu tiên GPS.
            fresh = [source for source in (GpsPosition, LocalPosition) if source in self ._places and now - self ._places [source] [2] <= FRESH_S]
            if not fresh:
                return
            self ._track_source = fresh [0]
        x, y, at = self ._places [self ._track_source]
        # Chỉ gửi vị trí mới: GPS cũng khoảng 5 lần mỗi giây nên lấy số cũ sẽ có điểm trùng rồi nhảy; mất GPS thì tự bỏ điểm.
        if at <= self ._tracked_at or self ._attitude is None:
            return
        self ._tracked_at = at
        # Cộng dồn theo lịch để đúng 5 điểm mỗi giây dù nhịp tick không chia hết; nghỉ lâu thì bắt đầu lịch mới.
        self ._next_track = max (self ._next_track, now - TRACK_EVERY_S) + TRACK_EVERY_S
        self ._history .track (x, y, self ._attitude .yaw, self ._shown_speed ())

    def _update_seat (self, now: float) -> None:
        """Nhả quyền lái khi người lái đã đi VÀ xe đã khóa, đứng yên. Mất kết nối xe thì không xác nhận được, nên giữ nguyên."""
        if self .driver is None:
            return
        if not self .leaving and now - self ._last_seen > SEAT_TIMEOUT_S:
            self .leave (self .driver, "vắng quá 5 s", now)
        if not self .leaving:
            return
        if self ._link_state == LinkState .WAITING:
            stopped = True  # chưa từng thấy xe thì không có gì phải chờ
        elif self ._link_state != LinkState .CONNECTED or self ._arm .armed is not False:
            self ._still_since = self ._locked_since = None
            stopped = False
        else:
            speed = self ._speed ()
            if self ._locked_since is None:
                self ._locked_since = now
            if speed is None or speed >= STOPPED_SPEED:
                self ._still_since = None
            elif self ._still_since is None:
                self ._still_since = now
            stopped = now - self ._locked_since >= LOCKED_FOR_S or (self ._still_since is not None and now - self ._still_since >= STOPPED_FOR_S)
        if stopped:
            self .note (f"xe dừng, {self .driver_name} hết quyền lái", now)
            self ._history .session_ended (self ._leave_reason)
            self .driver, self .driver_name, self .leaving = None, "", False

    def _is_driver (self, who) -> bool:
        return who is not None and who is self .driver and not self .leaving

    def _speed (self) -> float | None:
        """Tốc độ để xét nhả quyền lái: GPS nếu còn mới, không thì số PX4 ước lượng gần nhất."""
        if self ._gps_fresh ():
            return self ._gps [0]
        return None if self ._position is None else math .hypot (self ._position .vx, self ._position .vy)

    def _gps_fresh (self) -> bool:
        return self ._gps is not None and self ._now - self ._gps [1] <= FRESH_S

    def _shown_speed (self) -> float | None:
        """Tốc độ để hiện và ghi nhật ký; None là không biết (mất tín hiệu xe hoặc số đo đã cũ), không giữ số cũ."""
        if self ._link_state != LinkState .CONNECTED or not (self ._gps_fresh () or self ._now - self ._position_at <= FRESH_S):
            return None
        speed = self ._speed ()
        return 0.0 if speed is not None and speed < SPEED_NOISE else speed

    def can_drive (self) -> bool:
        """Lái được khi còn kết nối xe, xe đã mở khóa và không dừng khẩn."""
        return self ._link_state == LinkState .CONNECTED and self ._arm .armed is True and not self .emergency

    def snapshot (self) -> dict:
        """Số liệu cho View."""
        speed = self ._shown_speed ()
        att = self ._attitude if self ._link_state == LinkState .CONNECTED else None  # mất tín hiệu thì không giữ góc cũ
        return {
            "vehicle": self .name,
            "position": self._fix(self._now) if self._link_state == LinkState.CONNECTED else None,
            "route": list(self.route),
            "target": self.target,
            "link": self ._link_state .name,
            "armed": self ._arm .armed,
            "emergency": self .emergency,
            "can_drive": self .can_drive (),
            "epoch": self .epoch,
            "throttle": round (self .throttle, 3),
            "steer": round (self .steer, 3),
            "speed": None if speed is None else round (speed, 2),
            "driver": self .driver_name,
            "stopping": self .leaving,
            "roll": None if att is None else round (math .degrees (att .roll), 1),
            "pitch": None if att is None else round (math .degrees (att .pitch), 1),
            "heading": None if att is None else round (math .degrees (att .yaw)) % 360,  # 0 là Bắc, tăng theo chiều kim đồng hồ
            "log": [f"{clock} {self .name}: {text}" for clock, text in list (self .events) [-6:]],
        }

    def note (self, text: str, now: float) -> None:
        """Ghi một dòng nhật ký."""
        self .events .append ((time .strftime ("%H:%M:%S"), text))
        self ._history .event (text)
        print (f"[{self .name}] {text}", flush = True)

    def close (self) -> None:
        """Đưa ga về 0 rồi đóng kênh xe."""
        self .throttle = self .steer = 0.0
        self ._send ()
        if self .driver is not None:
            self ._history .session_ended (self ._leave_reason if self .leaving else "tắt máy chủ")
        self ._link .close ()

    def _send (self) -> None:
        """Gửi mức ga, lái hiện tại. Gửi cả khi bằng 0 vì PX4 cần dòng MANUAL_CONTROL liên tục."""
        if self ._link_state == LinkState .CONNECTED:
            self ._link .send_drive (self .throttle, self .steer * self ._profile .max_steer)
