"""Xe giả cho chế độ --demo: đủ hàm của VehicleLink nhưng không mở cổng mạng, để làm trang web mà không cần PX4 và Gazebo."""

import math
import time
from typing import Callable

from rover .core .model import ArmAck, Attitude, GpsPosition, GpsSpeed, Heartbeat, LocalPosition, VehicleEvent, VehicleInfo

INFO = VehicleInfo (system_id = 1, component_id = 1, autopilot = "DEMO", vehicle_type = "GROUND_ROVER")
MAX_SPEED = 3.0          # m/s khi ga hết cỡ, gần bằng xe ackermann trong Gazebo
ACCELERATION = 3.0       # m/s2
LOCK_DECELERATION = 6.0  # m/s2: từ tốc độ cao nhất dừng trong 0,5 giây
TURN_RADIUS = 1.5        # m khi bẻ hết lái
TILT = math .radians (4)     # nghiêng nhiều nhất khi chạy hết tốc độ


class DemoVehicleLink:
    """Một xe giả chạy trên mặt phẳng, lắc nhẹ khi chạy để thử chân trời giả, đứng yên thì nằm phẳng."""

    def __init__ (self, clock: Callable [[], float] = time .monotonic) -> None:
        self ._clock = clock
        self ._started = self ._last = clock ()
        self ._next_heartbeat = self ._started
        self ._armed = False
        self ._acks: list [ArmAck] = []
        self ._forward = self ._turn = 0.0
        self ._speed = 0.0  # âm là đang lùi
        self ._x = self ._y = self ._yaw = 0.0
        self .packets_received = 0

    def poll (self) -> list [VehicleEvent]:
        """Tính xe chạy tới thời điểm này rồi trả số liệu mới."""
        now = self ._clock ()
        yawspeed = self ._move (now - self ._last)
        self ._last = now
        events: list [VehicleEvent] = [*self ._acks]
        self ._acks = []
        if now >= self ._next_heartbeat:
            self ._next_heartbeat = now + 1.0
            events .append (Heartbeat (INFO, armed = self ._armed))
        elapsed = now - self ._started
        tilt = TILT * abs (self ._speed) / MAX_SPEED
        events += [
            LocalPosition (self ._x, self ._y, 0.0, self ._speed * math .cos (self ._yaw), self ._speed * math .sin (self ._yaw), 0.0),
            # Hai chu kỳ khác nhau để thấy đủ các kiểu nghiêng ngang và dọc.
            Attitude (tilt * math .sin (elapsed * math .tau / 8), tilt * math .sin (elapsed * math .tau / 11), self ._yaw, yawspeed),
            GpsSpeed (abs (self ._speed)),
            GpsPosition (self ._x, self ._y),
        ]
        self .packets_received += len (events)
        return events

    def _move (self, dt: float) -> float:
        """Cập nhật tốc độ, hướng, vị trí; trả tốc độ quay (rad/s)."""
        target = MAX_SPEED * self ._forward if self ._armed else 0.0
        step = (ACCELERATION if self ._armed else LOCK_DECELERATION) * dt
        self ._speed += max (-step, min (step, target - self ._speed))
        # Xe kiểu ô tô: đứng yên thì không quay, lùi thì đầu xe quay ngược lại.
        yawspeed = self ._speed * self ._turn / TURN_RADIUS
        self ._yaw = math .remainder (self ._yaw + yawspeed * dt, math .tau)
        self ._x += self ._speed * math .cos (self ._yaw) * dt
        self ._y += self ._speed * math .sin (self ._yaw) * dt
        return yawspeed

    def send_arm (self, arm: bool) -> None:
        self ._armed = arm
        self ._acks .append (ArmAck (accepted = True))

    def send_drive (self, forward: float, turn: float) -> None:
        self ._forward, self ._turn = forward, turn

    def send_manual_mode (self) -> None:
        """Xe giả luôn nhận lệnh lái, không có chế độ khác."""

    def close (self) -> None:
        """Không có cổng nào để đóng."""
