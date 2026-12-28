"""Test quy tắc an toàn của Model (giả lập, không cần PX4). Chạy: pytest spikes/web"""

import pathlib
import sys

ROOT = pathlib .Path (__file__) .resolve () .parents [2]
sys .path [:0] = [str (ROOT), str (ROOT / "tests"), str (ROOT / "spikes" / "web")]

from fakes import FakeVehicleLink
from model import VehicleModel
from rover .core .model import Heartbeat, VehicleInfo
from rover .core .vehicle import PROFILES

INFO = VehicleInfo (1, 1, "PX4", "GROUND_ROVER")


def ready ():
    """Model đã kết nối và mở khóa ở t = 0."""
    link = FakeVehicleLink ()
    model = VehicleModel ("xe", link, PROFILES ["ackermann"])
    link .push (Heartbeat (INFO, armed = True))
    model .tick (0.0)
    return model, link


def test_throttle_stays_while_commands_keep_coming ():
    model, link = ready ()
    for i in range (30):
        assert model .command (model .epoch, 0.5, 0.0, i * 0.05)
        model .tick (i * 0.05)
    assert link .sent_drive [-1] == (0.5, 0.0)


def test_silence_zeroes_throttle_and_old_commands_stay_dead ():
    model, link = ready ()
    old = model .epoch
    model .command (old, 0.8, 0.3, 0.0)
    model .tick (0.39)
    assert model .throttle == 0.8
    model .tick (0.41)
    assert link .sent_drive [-1] == (0.0, 0.0)
    # Các lệnh kẹt trên mạng tới dồn, kể cả có lệnh ga 0 xen giữa: xe không được chạy lại.
    for throttle in (0.8, 0.0, 0.8):
        assert not model .command (old, throttle, 0.0, 0.5)
    assert model .throttle == 0.0
    assert model .command (model .epoch, 0.2, 0.0, 0.6)


def test_emergency_stop_latches_until_armed_again ():
    model, link = ready ()
    model .command (model .epoch, 1.0, 0.0, 0.0)
    model .emergency_stop (0.1)
    assert link .sent_arm == [False] and model .throttle == 0.0
    assert not model .command (model .epoch, 1.0, 0.0, 0.2)
    model .request_arm (True, 0.3)
    assert model .throttle == 0.0
    assert model .command (model .epoch, 0.5, 0.0, 0.4)


def test_vehicle_lost_or_disarmed_zeroes_throttle ():
    model, _ = ready ()
    model .command (model .epoch, 1.0, 0.0, 3.0)
    model .tick (3.1)
    assert model .throttle == 0.0 and not model .can_drive ()

    model, link = ready ()
    model .command (model .epoch, 1.0, 0.0, 0.0)
    link .push (Heartbeat (INFO, armed = False))
    model .tick (0.1)
    assert model .throttle == 0.0


def test_bad_values_from_browser_become_zero ():
    model, _ = ready ()
    for bad in (float ("nan"), float ("inf"), "1", None, True, [1]):
        model .command (model .epoch, bad, bad, 0.0)
        assert (model .throttle, model .steer) == (0.0, 0.0)
    model .command (model .epoch, 9, -9, 0.0)
    assert (model .throttle, model .steer) == (1.0, -1.0)
