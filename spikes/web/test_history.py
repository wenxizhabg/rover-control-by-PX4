"""SPIKE-3 – tách phiên và kiểm tra khi MySQL bị nghẽn."""

import threading
from types import SimpleNamespace
from unittest .mock import Mock

from history import HistoryWriter, VehicleHistory
from test_model import FakeVehicleLink, GpsSpeed, Heartbeat, INFO, PROFILES, VehicleModel, drive


def test_sessions_end_only_after_stop ():
    writer = Mock ()
    link = FakeVehicleLink ()
    model = VehicleModel ("Xe 1", link, PROFILES ["ackermann"])
    model .history = VehicleHistory (writer, model .name, "ackermann")
    for i, name in enumerate (["An", "Bình"]):
        driver = SimpleNamespace (name = name)
        model .handle (driver, {"type": "take"}, i)
        model .handle (driver, {"type": "release"}, i + 0.1)
        link .push (Heartbeat (INFO, False))
        model .tick (i + 0.2)
        assert writer .put .call_args .args [0] != "end"
        link .push (GpsSpeed (0))
        model .tick (i + 0.3)
    rows = [call .args for call in writer .put .call_args_list]
    starts = [row for row in rows if row [0] == "start"]
    assert [row [3] for row in starts] == ["An", "Bình"]
    assert starts [0][2] != starts [1][2]
    assert [row [2] for row in rows if row [0] == "end"] == [row [2] for row in starts]


def test_full_queue_never_stalls_driving (monkeypatch):
    entered = threading .Event ()
    resume = threading .Event ()

    def blocked (**kwargs):
        entered .set ()
        resume .wait (3)
        raise OSError ("MySQL ngắt kết nối")

    monkeypatch .setattr ("history.pymysql.connect", blocked)
    writer = HistoryWriter ({}, max_waiting = 2)
    try:
        link = FakeVehicleLink ()
        model = VehicleModel ("Xe 1", link, PROFILES ["ackermann"])
        model .history = VehicleHistory (writer, model .name, "ackermann")
        driver = SimpleNamespace (name = "An")
        model .handle (driver, {"type": "take"}, 0)
        assert entered .wait (1)
        link .push (Heartbeat (INFO, False))
        model .tick (0)
        model .handle (driver, {"type": "arm"}, 0)
        link .push (Heartbeat (INFO, True))
        model .tick (0.1)
        drive (model, driver, 0.2)
        model .tick (0.2)
        assert link .sent_drive [-1][0] > 0 and writer .dropped > 0
        assert "lịch sử" in model .snapshot () ["log"] [-1]
        model .handle (driver, {"type": "zero"}, 0.3)
        assert link .sent_drive [-1] == (0, 0)
    finally:
        resume .set ()
        writer .close ()
