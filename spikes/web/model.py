"""Model của một xe, kế thừa cơ chế epoch từ SPIKE-1 của bản thử trước."""

import math
import time
from collections import deque
from dataclasses import dataclass

from rover .core .model import ArmAck, Heartbeat, LinkState
from rover .core .vehicle import ArmControl, LinkMonitor, VehicleProfile
from rover .hal import VehicleLink


@dataclass (frozen = True)
class GpsSpeed:
    speed: float | None


def _unit (value):
    if type (value) not in (int, float) or abs (value) > 1 or not math .isfinite (value):
        return 0.0
    return float (value)


class VehicleModel:
    def __init__ (self, name: str, link: VehicleLink, profile: VehicleProfile):
        self .name = name
        self ._link = link
        self ._profile = profile
        self ._monitor = LinkMonitor ()
        self ._arm = ArmControl ()
        self ._state = LinkState .WAITING
        self .driver = None
        self ._leaving = False
        self ._locking = False
        self ._arming = False
        self ._retry = 0
        self ._last = 0
        self ._speed = None
        self ._gps_time = 0
        self ._release_time = 0
        self .epoch = 0
        self .emergency = False
        self .throttle = self .steer = 0.0
        self .events = deque (maxlen = 8)
        self .history = None

    def note (self, text):
        if self .history is not None:
            self .history .event (text)
        self .events .append (time .strftime ("%H:%M:%S ") + text)

    @property
    def leaving (self):
        return self ._leaving

    def can_drive (self):
        return (self .driver is not None and self ._state == LinkState .CONNECTED
                and self ._arm .armed is True and not self ._locking
                and not self .emergency and not self ._leaving)

    def _zero (self):
        self .throttle = self .steer = 0.0
        self .epoch += 1
        self ._send ()

    def _lock (self, now, reason):
        self ._zero ()
        self ._locking = True
        self ._arming = False
        self .note (reason)
        self ._retry = now
        self ._retry_lock (now)

    def _retry_lock (self, now):
        if self ._locking and self ._state == LinkState .CONNECTED and now >= self ._retry:
            self ._arm .request (False, self ._state)
            self ._link .send_arm (False)
            self ._retry = now + 0.25

    def handle (self, who, data, now):
        action = data .get ("type")
        if action == "take" and self .driver is None:
            self .driver = who
            if self .history is not None:
                self .history .session_started (who .name)
            self ._last = now
            self ._zero ()
            self .note ("Đã nhận quyền lái")
            return
        if who is not self .driver or self ._leaving:
            return
        if action in ("away", "release", "disarm", "estop"):
            self ._leaving = action == "release"
            if self ._leaving:
                self ._release_time = now
            self .emergency |= action == "estop"
            reasons = {"away": "Trang bị ẩn", "release": "Rời trang", "disarm": "Yêu cầu khóa", "estop": "DỪNG KHẨN"}
            self ._lock (now, reasons [action])
        elif action == "zero":
            self ._zero ()
            self .note ("Mất tiêu điểm" if data .get ("by") == "blur" else "Phanh")
        elif action == "arm" and not self ._locking and not self ._arming and self ._arm .armed is False:
            send, message = self ._arm .request (True, self ._state)
            if send:
                self ._zero ()
                self ._last = now
                self .emergency = False
                self ._arming = True
                self ._link .send_manual_mode ()
                self ._link .send_arm (True)
            self .note (message)
        elif action == "drive" and type (data .get ("epoch")) is int and data ["epoch"] == self .epoch:
            if self ._expired (now):
                return
            self ._last = now
            if self .can_drive ():
                throttle = max (-0.25, _unit (data .get ("throttle")))
                if not self .throttle and throttle:
                    self ._link .send_manual_mode ()
                self .throttle = throttle
                self .steer = _unit (data .get ("steer"))

    def _expired (self, now):
        # Một gói đến trễ ngay trước tick cũng không được phép nối lại ga cũ.
        if (self .can_drive () or self ._arming) and now - self ._last > 0.4:
            self ._lock (now, "Quá 0,4 s không có lệnh lái")
            return True
        return False

    def tick (self, now):
        for event in self ._link .poll ():
            if isinstance (event, Heartbeat):
                self ._monitor .on_heartbeat (now)
                if event .armed and not self ._arm .armed and not self ._arming:
                    # HEARTBEAT mở khóa đến muộn sau khi đã dừng không được khôi phục quyền chạy.
                    self ._locking = True
                    self ._retry = now
                if self ._arm .armed != event .armed:
                    self ._zero ()
                    self .note ("Xe đã mở khóa" if event .armed else "Xe đã khóa")
                self ._arm .on_heartbeat (event .armed)
                if event .armed:
                    self ._arming = False
                else:
                    self ._locking = False
            elif isinstance (event, GpsSpeed):
                self ._speed = event .speed
                self ._gps_time = now
            elif isinstance (event, ArmAck):
                self .note (self ._arm .on_ack (event))
                if not event .accepted:
                    self ._arming = False

        state = self ._monitor .state (now)
        if state != self ._state:
            self ._state = state
            if state == LinkState .LOST:
                self ._lock (now, "Mất kết nối xe")
            elif state == LinkState .CONNECTED:
                self .note ("Đã kết nối xe")
        if now - self ._gps_time > 1 or state != LinkState .CONNECTED:
            self ._speed = None
        if self ._arm .armed and (self .driver is None or self ._leaving) and not self ._locking:
            self ._lock (now, "Không có người lái")
        self ._expired (now)
        self ._retry_lock (now)
        if (self ._leaving and not self ._locking and self ._arm .armed is False
                and self ._gps_time > self ._release_time and self ._speed is not None and self ._speed <= 0.1):
            self .driver = None
            self ._leaving = False
            self .note ("Đã nhả quyền lái")
            if self .history is not None:
                self .history .session_ended ("Đã khóa và đứng yên")
        self ._send ()

    def _send (self):
        if self ._state == LinkState .CONNECTED:
            self ._link .send_drive (self .throttle, self .steer * self ._profile .max_steer)

    def snapshot (self):
        log = list (self .events)
        if self .history is not None and self .history .dropped:
            log .append (f"Máy chủ đã bỏ {self .history .dropped} dòng lịch sử")
        return dict (vehicle = self .name, link = self ._state .name, armed = self ._arm .armed,
                     emergency = self .emergency, can_drive = self .can_drive (), epoch = self .epoch,
                     throttle = self .throttle, steer = self .steer, speed = self ._speed,
                     stopping = self ._locking or self ._leaving, arming = self ._arming, log = log)

    def close (self):
        self ._zero ()
        self ._link .close ()
