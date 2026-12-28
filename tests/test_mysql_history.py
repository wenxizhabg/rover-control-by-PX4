"""Test phần lưu lịch sử, không cần MySQL. Chạy: pytest"""

import time

from fakes import FakeVehicleLink
from rover .core .model import Heartbeat
from rover .core .vehicle import PROFILES
from rover .core .vehicle_model import VehicleModel
from rover .drivers .mysql_history import HistoryWriter, VehicleHistory
from test_vehicle_model import DRIVER, INFO, moving

NOWHERE = {"host": "127.0.0.1", "port": 1, "user": "x", "password": "x", "database": "x", "connect_timeout": 1}


class Recorder:
    def __init__ (self): self .calls = []
    def session_started (self, operator): self .calls .append (("start", operator))
    def session_ended (self, reason): self .calls .append (("end", reason))
    def event (self, text): self .calls .append (("event", text))


def test_one_session_from_take_until_vehicle_stopped ():
    link, history = FakeVehicleLink (), Recorder ()
    model = VehicleModel ("xe", link, PROFILES ["ackermann"], history)
    link .push (Heartbeat (INFO, armed = True))
    model .tick (0.0)
    model .take (DRIVER, "An", 0.0)
    model .leave (DRIVER, "nhả lái", 0.1)
    assert not any (kind == "end" for kind, _ in history .calls)
    link .push (Heartbeat (INFO, armed = False))
    link .push (moving (0.0))
    model .tick (0.2)
    model .tick (0.6)
    marks = [call for call in history .calls if call [0] != "event"]
    assert marks == [("start", "An"), ("end", "nhả lái")]


def test_mysql_down_never_blocks_or_raises ():
    writer = HistoryWriter (NOWHERE, retry_s = 0.05, max_waiting = 10)
    history = VehicleHistory (writer, "xe", "ackermann")
    started = time .monotonic ()
    history .session_started ("An")
    for i in range (1000):
        history .event (f"dòng {i}")
    history .session_ended ("nhả lái")
    assert time .monotonic () - started < 0.2
    assert writer .dropped >= 980
    writer .close ()
