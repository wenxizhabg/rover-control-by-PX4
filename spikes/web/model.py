"""Model (MVC): trạng thái và mọi quy tắc an toàn của MỘT xe. Không biết gì về WebSocket, trang web hay pymavlink; nói chuyện với xe qua VehicleLink (rover/hal.py).

Cần ga không tự về 0 khi buông tay, nên Model phải tự đưa ga về 0 khi có sự cố. Cơ chế là "lượt lái" (epoch):
- Mỗi lệnh lái phải kèm số epoch hiện tại; lệnh mang số cũ bị bỏ qua.
- Mọi sự cố (mất lệnh từ người lái, mất xe, xe khóa, dừng khẩn) đều đưa ga, lái về 0 và tăng epoch.
- Trang web thấy epoch mới thì kéo cần ga trên màn hình về 0 rồi mới gửi lệnh với số mới.
Nhờ vậy các gói lệnh cũ bị kẹt trên mạng rồi tới dồn một lúc không thể làm xe chạy lại.
"""

import math
from collections import deque

from rover .core .model import ArmAck, Attitude, Heartbeat, LinkState, LocalPosition
from rover .core .vehicle import ArmControl, LinkMonitor, VehicleProfile
from rover .hal import VehicleLink

# Quá thời gian này không có lệnh nào từ người lái thì coi là mất người lái (trang web gửi 20 lệnh / giây, tức cho phép mất khoảng 8 lệnh liền).
COMMAND_TIMEOUT_S = 0.4


def _unit (value) -> float:
    """Đổi giá trị từ trang web thành số trong [-1, 1]; không phải số (kể cả NaN) thì trả 0."""
    if isinstance (value, bool) or not isinstance (value, (int, float)) or not math .isfinite (value):
        return 0.0
    return max (-1.0, min (1.0, float (value)))


class VehicleModel:
    """Một xe: nhận lệnh đã được Controller chuyển vào, giữ quy tắc an toàn, gửi lệnh cho xe."""

    def __init__ (self, name: str, link: VehicleLink, profile: VehicleProfile) -> None:
        self .name = name
        self ._link = link
        self ._profile = profile
        self ._monitor = LinkMonitor ()
        self ._arm = ArmControl ()
        self ._link_state = LinkState .WAITING
        self ._position: LocalPosition | None = None
        self ._attitude: Attitude | None = None
        self .throttle = 0.0
        self .steer = 0.0
        self .epoch = 1
        self .emergency = False
        self ._last_command: float | None = None  # thời điểm lệnh lái gần nhất; None là chưa có người lái
        self .events: deque [tuple [float, str]] = deque (maxlen = 50)

    # ---- Lệnh từ Controller ----

    def command (self, epoch, throttle, steer, now: float) -> bool:
        """Lệnh lái từ người lái. Trả False nếu bị bỏ qua (sai epoch hoặc chưa lái được)."""
        if epoch != self .epoch:
            return False
        self ._last_command = now
        throttle, steer = _unit (throttle), _unit (steer)
        if not self .can_drive ():
            # Cần ga lệch khỏi 0 khi chưa lái được: bắt kéo về 0, để lúc mở khóa xe không vọt đi.
            if throttle != 0.0:
                self .halt ("chưa lái được, kéo cần ga về 0", now)
            return False
        if self .throttle == 0.0 and self .steer == 0.0 and (throttle or steer):
            # Bắt đầu lái: đưa xe về Manual để thoát Hold (kết quả spike US-03b/T0).
            self ._link .send_manual_mode ()
        self .throttle, self .steer = throttle, steer
        self ._send ()
        return True

    def request_arm (self, arm: bool, now: float) -> None:
        """Mở khóa hoặc khóa xe. Lần nào cũng bắt đầu với ga = 0."""
        if arm:
            self .emergency = False
        self .halt ("", now)
        should_send, message = self ._arm .request (arm, self ._link_state)
        if should_send:
            if arm:
                self ._link .send_manual_mode ()
            self ._link .send_arm (arm)
        self .note (message, now)

    def emergency_stop (self, now: float) -> None:
        """Dừng khẩn: ga = 0, chốt tới khi mở khóa lại, gửi lệnh khóa."""
        self .emergency = True
        self .note ("DỪNG KHẨN", now)
        self .request_arm (False, now)

    def halt (self, reason: str, now: float) -> None:
        """Đưa ga, lái về 0 ngay và đổi epoch để mọi lệnh cũ mất hiệu lực."""
        self .throttle = self .steer = 0.0
        self .epoch += 1
        self ._last_command = None
        self ._send ()
        if reason:
            self .note (f"ga = 0: {reason}", now)

    # ---- Vòng lặp ----

    def tick (self, now: float) -> None:
        """Gọi đều khoảng 30 lần / giây: đọc gói của xe, kiểm tra an toàn, gửi MANUAL_CONTROL."""
        could_drive = self .can_drive ()
        for event in self ._link .poll ():
            if isinstance (event, Heartbeat):
                self ._monitor .on_heartbeat (now)
                if self ._arm .armed is not None and self ._arm .armed != event .armed:
                    self .note ("xe đã mở khóa" if event .armed else "xe đã khóa", now)
                self ._arm .on_heartbeat (event .armed)
            elif isinstance (event, ArmAck):
                self .note (f"{self ._arm .on_ack (event)} (result={event .result})", now)
            elif isinstance (event, LocalPosition):
                self ._position = event
            elif isinstance (event, Attitude):
                self ._attitude = event

        state = self ._monitor .state (now)
        if state != self ._link_state:
            self .note (f"kết nối xe {self ._link_state .name} -> {state .name}", now)
            self ._link_state = state

        if could_drive and not self .can_drive ():
            self .halt ("xe khóa hoặc mất kết nối xe", now)
        elif self ._last_command is not None and now - self ._last_command > COMMAND_TIMEOUT_S:
            self .halt ("mất lệnh từ người lái", now)
        self ._send ()

    def can_drive (self) -> bool:
        """Lái được khi còn kết nối xe, xe đã mở khóa và không dừng khẩn."""
        return self ._link_state == LinkState .CONNECTED and self ._arm .armed is True and not self .emergency

    def snapshot (self) -> dict:
        """Số liệu cho View."""
        pos, att = self ._position, self ._attitude
        return {
            "vehicle": self .name,
            "link": self ._link_state .name,
            "armed": self ._arm .armed,
            "emergency": self .emergency,
            "can_drive": self .can_drive (),
            "epoch": self .epoch,
            "throttle": round (self .throttle, 3),
            "steer": round (self .steer, 3),
            "speed": None if pos is None else round (math .hypot (pos .vx, pos .vy), 2),
            "roll": None if att is None else round (math .degrees (att .roll), 1),
            "pitch": None if att is None else round (math .degrees (att .pitch), 1),
            "log": [text for _, text in list (self .events) [-6:]],
        }

    def note (self, text: str, now: float) -> None:
        """Ghi một dòng nhật ký."""
        self .events .append ((now, text))
        print (f"[{self .name}] {text}", flush = True)

    def close (self) -> None:
        """Đưa ga về 0 rồi đóng kênh xe."""
        self .throttle = self .steer = 0.0
        self ._send ()
        self ._link .close ()

    def _send (self) -> None:
        """Gửi mức ga, lái hiện tại. Gửi cả khi bằng 0 vì PX4 cần dòng MANUAL_CONTROL liên tục."""
        if self ._link_state == LinkState .CONNECTED:
            self ._link .send_drive (self .throttle, self .steer * self ._profile .max_steer)
