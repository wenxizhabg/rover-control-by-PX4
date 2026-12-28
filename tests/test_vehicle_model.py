"""Test quy tắc an toàn của Model (giả lập, không cần PX4). Chạy: pytest"""

import math

from fakes import FakeVehicleLink
from rover .core .activity import Activity
from rover .core .model import Attitude, GpsSpeed, Heartbeat, LocalPosition, VehicleInfo
from rover .core .vehicle import PROFILES
from rover .core .vehicle_model import VehicleModel

DRIVER, OTHER = object (), object ()
INFO = VehicleInfo (1, 1, "PX4", "GROUND_ROVER")


def ready ():
    """Model đã kết nối và mở khóa ở t = 0."""
    link = FakeVehicleLink ()
    model = VehicleModel ("xe", link, PROFILES ["ackermann"])
    link .push (Heartbeat (INFO, armed = True))
    model .tick (0.0)
    assert model .take (DRIVER, "An", 0.0)
    return model, link


def test_throttle_stays_while_commands_keep_coming ():
    model, link = ready ()
    for i in range (30):
        assert model .command (DRIVER, model .epoch, 0.5, 0.0, i * 0.05)
        model .tick (i * 0.05)
    assert link .sent_drive [-1] == (0.5, 0.0)


def test_silence_zeroes_throttle_and_old_commands_stay_dead ():
    model, link = ready ()
    old = model .epoch
    model .command (DRIVER, old, 0.8, 0.3, 0.0)
    model .tick (0.39)
    assert model .throttle == 0.8
    model .tick (0.41)
    assert link .sent_drive [-1] == (0.0, 0.0)
    # Các lệnh kẹt trên mạng tới dồn, kể cả có lệnh ga 0 xen giữa: xe không được chạy lại.
    for throttle in (0.8, 0.0, 0.8):
        assert not model .command (DRIVER, old, throttle, 0.0, 0.5)
    assert model .throttle == 0.0
    assert model .command (DRIVER, model .epoch, 0.2, 0.0, 0.6)


def test_emergency_stop_latches_until_armed_again ():
    model, link = ready ()
    model .command (DRIVER, model .epoch, 1.0, 0.0, 0.0)
    model .emergency_stop (DRIVER, 0.1)
    assert link .sent_arm == [False] and model .throttle == 0.0
    assert not model .command (DRIVER, model .epoch, 1.0, 0.0, 0.2)
    model .request_arm (DRIVER, True, 0.3)
    assert model .throttle == 0.0
    assert model .command (DRIVER, model .epoch, 0.5, 0.0, 0.4)


def test_vehicle_lost_or_disarmed_zeroes_throttle ():
    model, _ = ready ()
    model .command (DRIVER, model .epoch, 1.0, 0.0, 3.0)
    model .tick (3.1)
    assert model .throttle == 0.0 and not model .can_drive ()

    model, link = ready ()
    model .command (DRIVER, model .epoch, 1.0, 0.0, 0.0)
    link .push (Heartbeat (INFO, armed = False))
    model .tick (0.1)
    assert model .throttle == 0.0


def test_bad_values_from_browser_become_zero ():
    model, _ = ready ()
    for bad in (float ("nan"), float ("inf"), "1", None, True, [1]):
        model .command (DRIVER, model .epoch, bad, bad, 0.0)
        assert (model .throttle, model .steer) == (0.0, 0.0)
    model .command (DRIVER, model .epoch, 9, -9, 0.0)
    assert (model .throttle, model .steer) == (1.0, -1.0)


def moving (speed):
    return LocalPosition (0, 0, 0, speed, 0, 0)


def test_only_the_driver_controls_the_vehicle ():
    model, link = ready ()
    assert not model .take (OTHER, "Bình", 0.0)
    assert not model .command (OTHER, model .epoch, 1.0, 0.0, 0.1)
    model .request_arm (OTHER, False, 0.1)
    model .emergency_stop (OTHER, 0.1)
    model .leave (OTHER, "", 0.1)
    assert link .sent_arm == [] and model .driver is DRIVER and not model .emergency


def test_silent_driver_locks_the_vehicle ():
    model, link = ready ()
    model .command (DRIVER, model .epoch, 0.8, 0.0, 0.0)
    model .tick (0.41)
    assert link .sent_drive [-1] == (0.0, 0.0) and link .sent_arm == [False]


def test_seat_is_released_only_after_vehicle_stopped ():
    model, link = ready ()
    model .command (DRIVER, model .epoch, 0.8, 0.0, 0.0)
    link .push (moving (2.0))
    model .tick (0.1)
    model .leave (DRIVER, "mất kết nối", 0.2)
    assert link .sent_drive [-1] == (0.0, 0.0) and link .sent_arm == [False]
    # Xe đã khóa nhưng còn trôi: chưa nhả.
    link .push (Heartbeat (INFO, armed = False))
    link .push (moving (1.0))
    for t in (0.3, 0.7, 1.1):
        model .tick (t)
        assert not model .take (OTHER, "Bình", t)
    # Đứng yên đủ lâu mới nhả.
    link .push (moving (0.05))
    model .tick (1.2)
    assert not model .take (OTHER, "Bình", 1.3)
    model .tick (1.6)
    assert model .take (OTHER, "Bình", 1.6)
    assert not model .command (DRIVER, model .epoch, 1.0, 0.0, 1.7)


def test_lock_command_is_repeated_until_vehicle_reports_disarmed ():
    model, link = ready ()
    model .leave (DRIVER, "mất kết nối", 0.0)
    model .tick (0.5)
    assert link .sent_arm == [False]
    model .tick (1.1)
    assert link .sent_arm == [False, False]
    link .push (Heartbeat (INFO, armed = False))
    model .tick (1.2)
    model .tick (2.5)
    assert link .sent_arm == [False, False]


def test_driver_who_goes_silent_too_long_loses_the_seat ():
    model, link = ready ()
    link .push (moving (0.0))
    link .push (Heartbeat (INFO, armed = False))
    for t in (2.0, 4.0):
        link .push (Heartbeat (INFO, armed = False))
        model .tick (t)
    assert model .driver is DRIVER
    for t in (5.1, 5.5):
        link .push (Heartbeat (INFO, armed = False))
        model .tick (t)
    assert model .driver is None


def test_wrong_speed_estimate_does_not_hold_the_seat_forever ():
    # PX4 còn báo 0,6 m/s vài giây sau khi xe đã khóa và đứng yên thật (đo bằng vị trí trong Gazebo).
    model, link = ready ()
    model .leave (DRIVER, "mất kết nối", 0.0)
    link .push (Heartbeat (INFO, armed = False))
    link .push (moving (0.6))
    model .tick (0.1)
    model .tick (2.0)
    assert model .driver is DRIVER
    model .tick (2.2)
    assert model .driver is None


def test_silence_right_after_zero_still_locks_the_vehicle ():
    model, link = ready ()
    model .command (DRIVER, model .epoch, 0.8, 0.0, 0.1)
    model .zero (DRIVER, 0.2)
    model .tick (0.6)
    assert link .sent_arm == [False]


def test_leaving_right_after_unlock_request_still_locks ():
    model, link = ready ()
    link .push (Heartbeat (INFO, armed = False))
    model .tick (0.1)
    model .request_arm (DRIVER, True, 0.2)
    model .leave (DRIVER, "mất kết nối", 0.25)
    assert link .sent_arm == [True, False]


def test_gps_speed_is_used_and_noise_is_shown_as_zero ():
    model, link = ready ()
    link .push (moving (3.0))  # PX4 ước lượng sai: xe đã dừng mà còn báo 3 m/s
    link .push (GpsSpeed (0.02))
    model .tick (0.1)
    assert model .snapshot () ["speed"] == 0.0
    link .push (GpsSpeed (1.5))
    model .tick (0.2)
    assert model .snapshot () ["speed"] == 1.5
    link .push (moving (3.0))
    model .tick (1.3)  # mất GPS quá 1 s: quay về số ước lượng
    assert model .snapshot () ["speed"] == 3.0


def test_attitude_is_shown_in_degrees_and_hidden_when_the_vehicle_is_lost ():
    model, link = ready ()
    link .push (Attitude (math .radians (5), math .radians (-3), math .radians (-90), 0.0))
    model .tick (0.1)
    shown = model .snapshot ()
    assert (shown ["roll"], shown ["pitch"], shown ["heading"]) == (5.0, -3.0, 270)
    link .push (Attitude (0.0, 0.0, math .radians (-0.2), 0.0))
    model .tick (0.2)
    assert model .snapshot () ["heading"] == 0  # không hiện 360
    model .tick (3.5)
    shown = model .snapshot ()
    assert shown ["link"] == "LOST" and shown ["roll"] is shown ["pitch"] is shown ["heading"] is None


def test_activity_says_what_the_vehicle_is_doing_once ():
    activity, lines = Activity (), []
    def hold (throttle, steer, speed, start, end):
        for i in range (int (start * 10), int (end * 10)):
            text = activity .update (throttle, steer, speed, i / 10)
            if text:
                lines .append (text)
    hold (0.6, 0.0, 1.8, 0, 2)
    hold (0.62, 0.0, 1.9, 2, 3)     # chỉnh ga chút ít: không ghi
    hold (0.6, -1.0, 1.7, 3, 3.3)   # rẽ thoáng qua: không ghi
    hold (0.6, 1.0, 1.7, 3.3, 5)
    hold (0.0, 0.0, 0.5, 5, 6)
    hold (0.0, 0.0, 0.0, 6, 8)
    hold (-0.4, 0.0, 1.0, 8, 9)
    assert lines == ["chạy tới, ga 60%, 1.8 m/s", "chạy tới, ga 60%, rẽ phải, 1.7 m/s", "đã dừng, đứng yên", "chạy lùi, ga 40%, 1.0 m/s"]
