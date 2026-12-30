"""Model của một xe web. Mỗi lần ngắt thao tác đều đổi epoch để loại lệnh cũ."""

from collections import deque
from dataclasses import dataclass
from math import atan2, degrees, hypot, isfinite, radians, remainder, tau
import time

from rover .core .activity import Activity
from rover .core .model import ArmAck, Attitude, GpsSpeed, Heartbeat, LinkState, LocalPosition
from rover .core .vehicle import ArmControl, DriveController, LinkMonitor, VehicleProfile
from rover .hal import CameraAim, DriveHistory, VehicleLink


COMMAND_TIMEOUT_S = 0.4
MAX_REVERSE = 0.25


@dataclass (frozen = True)
class MapFrame:
    """Gốc PX4 của xe và phạm vi ảnh sân trong hệ Gazebo Đông–Bắc."""

    world: str
    bounds: tuple [float, float, float, float]
    east: float
    north: float

    def world_position (self, north: float, east: float) -> tuple [float, float]:
        return self .east + east, self .north + north

    def local_position (self, east: float, north: float) -> tuple [float, float]:
        return north - self .north, east - self .east

    def contains (self, east: float, north: float) -> bool:
        west, south, right, top = self .bounds
        if self .world == "yard":
            west, south, right, top = max (-30, west), max (-30, south), min (30, right), min (30, top)
        return west <= east <= right and south <= north <= top


class VehicleModel:
    def __init__ (self, name: str, link: VehicleLink, profile: VehicleProfile, *, history: DriveHistory | None = None):
        self .name = name
        self .history = history
        self .camera: CameraAim | None = None
        self .map_frame: MapFrame | None = None
        self ._position = None
        self ._position_at = 0.0
        self .sim_heading: float | None = None
        self ._route = []
        self ._route_target = None
        self ._route_status = ""
        self ._progress_at = 0.0
        self ._best_distance = float ("inf")
        self ._arrival_at = None
        self ._end_reason = ""
        self ._track_at = 0.0
        self ._link = link
        self ._profile = profile
        self ._monitor = LinkMonitor ()
        self ._arm = ArmControl ()
        self ._state = LinkState .WAITING
        self ._keyboard = DriveController (profile, max_reverse = MAX_REVERSE)
        self ._keys = None
        self ._keys_at = 0.0
        self .driver = None
        self .driver_name = None
        self .leaving = False
        self ._arming = False
        self ._lock_retry = None
        self ._last_seen = 0.0
        self ._attitude = None
        self ._attitude_at = 0.0
        self ._speed = None
        self ._gps_at = 0.0
        self ._left_at = 0.0
        self .epoch = 0
        self .emergency = False
        self .throttle = self .steer = 0.0
        self ._log = deque (maxlen = 8)
        self ._activity = Activity ()

    def _note (self, text: str) -> None:
        if self .history is not None and self .driver is not None:
            self .history .event (text)
        self ._log .append (time .strftime ("%H:%M:%S ") + self .name + ": " + text)

    def _is_driver (self, who) -> bool:
        return who is not None and who is self .driver and not self .leaving

    def can_drive (self) -> bool:
        return (self ._is_driver (self .driver) and self ._state == LinkState .CONNECTED
                and self ._arm .armed is True and self ._lock_retry is None and not self .emergency)

    def can_arm (self) -> bool:
        return (self ._is_driver (self .driver) and self ._state == LinkState .CONNECTED
                and self ._arm .armed is False and not self ._arming
                and self ._lock_retry is None and self ._arrival_at is None)

    def take (self, who, name: str, now: float) -> bool:
        if who is None or self .driver is not None:
            return False
        self .driver = who
        self .driver_name = name
        self ._activity = Activity ()
        self ._track_at = now
        if self .history is not None:
            self .history .session_started (name)
        self ._last_seen = now
        self ._reset ()
        self ._note (f"{name} đã nhận quyền lái")
        return True

    def leave (self, who, reason: str, now: float) -> None:
        if self ._is_driver (who):
            self .leaving = True
            self ._left_at = now
            self ._end_reason = reason
            self ._lock (reason, now)

    def _send (self) -> None:
        if self ._state == LinkState .CONNECTED:
            self ._link .send_drive (self .throttle, self .steer * self ._profile .max_steer)

    def _reset (self, reason = "Lộ trình đã dừng.") -> None:
        if self ._route_target is not None:
            self ._route_status = reason
            self ._route_target = None
        self ._keys = None
        self ._keyboard .stop ()
        self .throttle = self .steer = 0.0
        self .epoch += 1
        self ._send ()

    def zero (self, who, now: float, by_button: bool = True) -> None:
        if self ._is_driver (who):
            reason = "Phanh" if by_button else "Mất tiêu điểm"
            self ._reset (reason)
            self ._note (reason)

    def away (self, who, reason: str, now: float) -> None:
        if self ._is_driver (who):
            self ._lock (reason, now)

    def emergency_stop (self, who, now: float) -> None:
        if self ._is_driver (who):
            self .emergency = True
            self ._lock (f"{self .driver_name} bấm DỪNG KHẨN", now)

    def _lock (self, reason: str, now: float) -> None:
        self ._reset (reason)
        self ._arming = False
        self ._lock_retry = now
        self ._note (reason)
        self ._retry_lock (now)

    def _retry_lock (self, now: float) -> None:
        # PX4 có thể báo đã khóa trễ, chỉ HEARTBEAT mới kết thúc việc thử lại.
        if self ._lock_retry is not None and now >= self ._lock_retry and self ._state == LinkState .CONNECTED:
            self ._arm .request (False, self ._state)
            self ._link .send_arm (False)
            self ._lock_retry = now + 0.25

    def request_arm (self, who, arm: bool, now: float) -> None:
        if not self ._is_driver (who):
            return
        if not arm:
            self ._lock ("Yêu cầu khóa", now)
            return
        if not self .can_arm ():
            return
        send, message = self ._arm .request (True, self ._state)
        self ._note (message)
        if send:
            self ._reset ()
            self ._last_seen = now
            self ._arming = True
            self .emergency = False
            self ._link .send_manual_mode ()
            self ._link .send_arm (True)

    def _expired (self, now: float) -> bool:
        if (self .can_drive () or self ._arming) and now - self ._last_seen > COMMAND_TIMEOUT_S:
            self ._lock ("Quá 0,4 s không có lệnh lái", now)
            return True
        return False

    def _accept (self, who, epoch, now: float) -> bool:
        if not self ._is_driver (who) or type (epoch) is not int or epoch != self .epoch:
            return False
        # Kiểm hạn trước khi cập nhật để lệnh trễ giữa hai tick không khôi phục ga.
        if self ._expired (now):
            return False
        self ._last_seen = now
        return self .can_drive ()

    def _set_drive (self, throttle: float, steer: float) -> None:
        if not self .throttle and throttle:
            self ._link .send_manual_mode ()
        self .throttle = throttle
        self .steer = steer

    def command (self, who, epoch, throttle, steer, now: float) -> bool:
        if not all (type (v) in (int, float) and -1 <= v <= 1 for v in (throttle, steer)):
            return False
        if not self ._accept (who, epoch, now):
            return False
        if self ._route_target is not None:
            if throttle or steer:
                self ._reset ("Đã chuyển về lái thủ công.")
            return True
        self ._keys = None
        self ._set_drive (max (-MAX_REVERSE, throttle), steer)
        return True

    def camera_look (self, who, pan, tilt) -> None:
        if self .driver is not who or self .leaving or self .camera is None:
            return
        if all (type (angle) in (int, float) and -1e9 <= angle <= 1e9 for angle in (pan, tilt)):
            self .camera .set_look ((pan + 180) % 360 - 180, max (-30, min (30, tilt)))

    def edit_route (self, who, epoch, action, point) -> bool:
        frame = self .map_frame
        if (not self ._is_driver (who) or type (epoch) is not int or epoch != self .epoch
                or frame is None or self ._route_target is not None):
            return False
        if action == "add":
            if (len (self ._route) >= 64 or not isinstance (point, list) or len (point) != 2
                    or not all (type (v) in (int, float) for v in point) or not frame .contains (*point)):
                return False
            self ._route .append (tuple (point))
        elif action == "undo" and self ._route:
            self ._route .pop ()
        elif action == "clear":
            self ._route .clear ()
        else:
            return False
        return True

    def start_route (self, who, epoch, now: float, *, map_ready: bool) -> bool:
        if not self ._is_driver (who) or type (epoch) is not int or epoch != self .epoch:
            return False
        if self ._route_target is not None:
            return False
        frame = self .map_frame
        if self ._expired (now) or not self .can_drive ():
            self ._route_status = "Xe chưa sẵn sàng tự hành."
        elif not map_ready or frame is None:
            self ._route_status = "Thiếu ảnh hoặc quy đổi của sân."
        elif not self ._route or not all (frame .contains (*point) for point in self ._route):
            self ._route_status = "Cần lộ trình hợp lệ trong sân."
        elif (self ._position is None or self ._attitude is None
              or now - self ._position_at > 1 or now - self ._attitude_at > 1):
            self ._route_status = "Thiếu vị trí hoặc hướng xe."
        else:
            self ._reset ()
            self ._arrival_at = None
            self ._route_target = 0
            self ._best_distance = float ("inf")
            self ._progress_at = now
            self ._route_status = "Đang tự hành."
            self ._note (self ._route_status)
            return True
        return False

    def cancel_route (self, who, epoch) -> bool:
        if (not self ._is_driver (who) or type (epoch) is not int or epoch != self .epoch
                or self ._route_target is None):
            return False
        self ._reset ("Người lái đã hủy lộ trình.")
        self ._note (self ._route_status)
        return True

    def _follow_route (self, now: float) -> None:
        frame = self .map_frame
        if self ._position is None or self ._attitude is None or frame is None:
            self ._lock ("Mất vị trí hoặc hướng xe, đã hủy lộ trình.", now)
            return
        north, east = self ._position
        if not frame .contains (*frame .world_position (north, east)):
            self ._lock ("Xe ra ngoài phạm vi sân, đã hủy lộ trình.", now)
            return
        while True:
            dest_north, dest_east = frame .local_position (*self ._route [self ._route_target])
            dn, de = dest_north - north, dest_east - east
            distance = hypot (dn, de)
            last = self ._route_target == len (self ._route) - 1
            if distance > (0.5 if last else 1.3):
                break
            if last:
                self ._arrival_at = now
                self ._lock ("Đã tới đích, đang xác nhận xe đứng yên.", now)
                return
            self ._route_target += 1
            self ._best_distance = float ("inf")
        if distance < self ._best_distance - 0.1:
            self ._best_distance = distance
            self ._progress_at = now
        if now - self ._progress_at > 5:
            self ._lock ("Xe không tiến gần điểm bám, đã khóa và hủy lộ trình.", now)
            return
        error = remainder (atan2 (de, dn) - radians (self ._attitude [2]), tau)
        self ._set_drive (0.35, max (-1.0, min (1.0, 2 * error)))

    def drive_keys (self, who, epoch, throttle_dir, steer_dir, brake, now: float) -> bool:
        if type (brake) is not bool or not all (type (v) is int and -1 <= v <= 1 for v in (throttle_dir, steer_dir)):
            return False
        if not self ._accept (who, epoch, now):
            return False
        if self ._route_target is not None:
            if brake:
                self .zero (who, now)
            elif throttle_dir or steer_dir:
                self ._reset ("Đã chuyển về lái thủ công.")
            return True
        if brake and (self ._keys is None or not self ._keys [2]):
            self .zero (who, now)
        if self ._keys is None:
            self ._keyboard .start (self .throttle, self .steer * self ._profile .max_steer)
            self ._keys_at = now
        self ._keys = (throttle_dir, steer_dir, brake)
        return True

    def _heartbeat (self, event: Heartbeat, now: float) -> None:
        self ._monitor .on_heartbeat (now)
        if self ._arm .armed != event .armed:
            self ._reset ()
            self ._note ("Xe đã mở khóa" if event .armed else "Xe đã khóa")
            if event .armed and not self ._arming:
                # Không nhận lại quyền chạy từ một xác nhận mở khóa đến muộn.
                self ._lock_retry = now
        self ._arm .on_heartbeat (event .armed)
        if event .armed:
            self ._arming = False
        else:
            self ._lock_retry = None

    def tick (self, now: float) -> None:
        position = None
        for event in self ._link .poll ():
            if isinstance (event, Heartbeat):
                self ._heartbeat (event, now)
            elif isinstance (event, ArmAck):
                self ._note (self ._arm .on_ack (event))
                if not event .accepted:
                    self ._arming = False
            elif isinstance (event, LocalPosition):
                position = event
            elif isinstance (event, Attitude):
                angles = (event .roll, event .pitch, event .yaw)
                self ._attitude = tuple (map (degrees, angles)) if all (map (isfinite, angles)) else None
                self ._attitude_at = now
            elif isinstance (event, GpsSpeed):
                self ._speed = event .speed
                self ._gps_at = now

        state = self ._monitor .state (now)
        if state != self ._state:
            self ._state = state
            if state == LinkState .LOST:
                self ._lock ("Mất kết nối xe", now)
            elif state == LinkState .CONNECTED:
                self ._note ("Đã kết nối xe")
        if now - self ._gps_at > 1 or state != LinkState .CONNECTED:
            self ._speed = None
        if now - self ._attitude_at > 1 or state != LinkState .CONNECTED:
            self ._attitude = None
        if position is not None:
            self ._position = (position .x, position .y) if all (map (isfinite, (position .x, position .y))) else None
            self ._position_at = now
        if now - self ._position_at > 1 or state != LinkState .CONNECTED:
            self ._position = None
        if (self .history is not None and self .driver is not None and self ._attitude is not None
                and position is not None and now - self ._track_at >= 0.2
                and all (map (isfinite, (position .x, position .y)))):
            self .history .track (position .x, position .y, self ._attitude [2] % 360, self ._shown_speed ())
            self ._track_at = now
        self ._expired (now)
        self ._retry_lock (now)
        if (self .leaving and self ._lock_retry is None and self ._arm .armed is False
                and self ._gps_at > self ._left_at and self ._speed is not None and 0 <= self ._speed <= 0.1):
            self ._note ("Đã nhả quyền lái")
            if self .history is not None:
                self .history .session_ended (self ._end_reason)
            self .driver = self .driver_name = None
            self .leaving = False
        if (self ._arrival_at is not None and self ._arm .armed is False and self ._gps_at > self ._arrival_at
                and self ._speed is not None and 0 <= self ._speed <= 0.1):
            self ._arrival_at = None
            self ._route_status = "Đã tới đích và xe đã đứng yên."
            self ._note (self ._route_status)
        if self ._route_target is not None and self .can_drive ():
            self ._follow_route (now)
        elif self ._keys is not None and self .can_drive ():
            self ._keyboard .update (*self ._keys, now - self ._keys_at)
            self ._keys_at = now
            throttle, steer = self ._keyboard .setpoint ()
            self ._set_drive (throttle, steer / self ._profile .max_steer)
        if self .driver is not None:
            speed = self ._shown_speed ()
            if speed is not None and (not isfinite (speed) or speed < 0):
                speed = None
            activity = self ._activity .update (self .throttle, self .steer, speed, self ._gps_at, now)
            if activity is not None:
                self ._note (activity)
        self ._send ()

    def _shown_speed (self) -> float | None:
        """Lọc nhiễu GPS cho hiển thị và lịch sử."""
        speed = self ._speed
        return 0.0 if speed is not None and 0 <= speed < 0.1 else speed

    def snapshot (self) -> dict:
        roll, pitch, yaw = self ._attitude or (None, None, None)
        heading = self .sim_heading if self .sim_heading is not None else (None if yaw is None else yaw % 360)
        pan, tilt = self .camera .look if self .camera is not None else (None, None)
        frame = self .map_frame
        map_position = frame .world_position (*self ._position) if frame is not None and self ._position is not None else None
        return dict (roll = roll, pitch = pitch, heading = heading,
                     camera_pan = pan, camera_tilt = tilt,
                     map_world = frame .world if frame is not None else None, map_position = map_position,
                     route = list (self ._route),
                     route_target = self ._route_target, route_status = self ._route_status,
                     vehicle = self .name, driver = self .driver_name, link = self ._state .name,
                     armed = self ._arm .armed if self ._state == LinkState .CONNECTED else None,
                     emergency = self .emergency, can_drive = self .can_drive (), can_arm = self .can_arm (),
                     arming = self ._arming, epoch = self .epoch,
                     throttle = self .throttle, steer = self .steer, speed = self ._shown_speed (),
                     stopping = self ._lock_retry is not None or self .leaving or self ._arrival_at is not None,
                     log = list (self ._log))

    def close (self) -> None:
        self ._reset ()
        self ._link .close ()
