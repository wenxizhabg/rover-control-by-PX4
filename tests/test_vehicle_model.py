"""US-07a/T2 – quyền lái và an toàn của từng xe."""

import pytest

from fakes import FakeClock, FakeVehicleLink
from rover .core .model import ArmAck, GpsSpeed, Heartbeat, VehicleInfo
from rover .core .vehicle import PROFILES
from rover .core .vehicle_model import VehicleModel


INFO = VehicleInfo (1, 1, "PX4", "GROUND_ROVER")


@pytest.fixture
def car ():
    link = FakeVehicleLink ()
    model = VehicleModel ("Xe 1", link, PROFILES ["ackermann"])
    driver = object ()
    assert model .take (driver, "An", 0)
    return model, driver, link


@pytest.fixture
def running (car):
    model, driver, link = car
    link .push (Heartbeat (INFO, False))
    model .tick (0)
    model .request_arm (driver, True, 0)
    link .push (Heartbeat (INFO, True))
    model .tick (0)
    assert model .can_drive ()
    return car


def test_wait_for_heartbeat (car):
    """AC5 – ACK không thay thế xác nhận trạng thái của xe."""
    m, d, link = car
    m .request_arm (d, True, 0)
    assert not link .sent_arm
    link .push (Heartbeat (INFO, False))
    m .tick (0)
    old = m .epoch
    m .request_arm (d, True, 0)
    link .push (ArmAck (True))
    m .tick (0.1)
    assert not m .command (d, m .epoch, 1, 0, 0.1)
    link .push (Heartbeat (INFO, True))
    m .tick (0.2)
    assert not m .command (d, old, 1, 1, 0.2)
    assert link .sent_drive [-1] == (0, 0)


def test_viewer_cannot_control (running):
    """AC5–7 – trùng tên không cho phép can thiệp vào xe."""
    m, d, link = running
    v = object ()
    assert not m .take (v, "An", 0)
    assert m .command (d, m .epoch, 1, -1, 0)
    epoch = m .epoch
    assert not m .command (v, epoch, 0, 0, 0)
    assert not m .drive_keys (v, epoch, 0, 0, True, 0)
    m .request_arm (v, False, 0)
    m .emergency_stop (v, 0)
    m .zero (v, 0)
    m .away (v, "Ẩn trang", 0)
    m .leave (v, "Thoát", 0)
    m .tick (0.1)
    assert m .epoch == epoch and m .driver is d
    assert link .sent_drive [-1] == (1, -1)
    assert link .sent_arm == [True]


@pytest.mark.parametrize ("button", [False, True])
def test_brake_and_blur (running, button):
    """AC3, AC6–7 – phanh và blur ngắt lệnh cũ nhưng không khóa."""
    m, d, link = running
    epoch = m .epoch
    before = link .manual_mode_requests
    assert m .command (d, epoch, -1, 1, 0)
    m .tick (0.1)
    assert link .sent_drive [-1] == (-0.25, 1)
    assert link .manual_mode_requests == before + 1
    m .zero (d, 0.1, by_button = button)
    assert link .sent_drive [-1] == (0, 0)
    assert not m .command (d, epoch, 1, 1, 0.2)
    assert m .can_drive () and link .sent_arm == [True]
    assert m .command (d, m .epoch, 1, 0, 0.2)
    assert link .manual_mode_requests == before + 2


def test_keys (running):
    """AC4 – nhả ga giảm dần, phanh ngay, lùi tối đa 25%."""
    m, d, link = running
    clock = FakeClock ()
    for _ in range (5):
        assert m .drive_keys (d, m .epoch, 1, -1, False, clock .now ())
        clock .advance (0.05)
        m .tick (clock .now ())
    gas, steer = link .sent_drive [-1]
    assert gas > 0 and steer < 0
    m .drive_keys (d, m .epoch, 0, 0, False, clock .now ())
    clock .advance (0.05)
    m .tick (clock .now ())
    assert 0 < m .throttle < gas
    old = m .epoch
    m .drive_keys (d, old, 1, 1, True, clock .now ())
    assert link .sent_drive [-1] == (0, 0)
    assert not m .drive_keys (d, old, 1, 1, False, clock .now ())
    for _ in range (16):
        m .drive_keys (d, m .epoch, -1, 0, False, clock .now ())
        clock .advance (0.05)
        m .tick (clock .now ())
    assert m .throttle == -0.25
    m .drive_keys (d, m .epoch, 0, 0, False, clock .now ())
    m .tick (clock .now () + 0.05)
    assert -0.25 < m .throttle < 0


@pytest.mark.parametrize ("late", [True, False])
def test_timeout (running, late):
    """AC7 – lệnh đến trễ ngay trước tick cũng không được nối lại ga."""
    m, d, link = running
    m .command (d, m .epoch, 1, 1, 0)
    m .tick (0.4)
    assert m .can_drive ()
    if late:
        assert not m .command (d, m .epoch, 1, 1, 0.401)
    else:
        m .tick (0.401)
    assert not m .can_drive () and link .sent_arm [-1] is False
    assert link .sent_drive [-1] == (0, 0)


@pytest.mark.parametrize ("action", ["estop", "away", "disarm"])
def test_lock_requires_confirmation (running, action):
    """AC5–7 – khóa chậm không cho phép tự chạy lại."""
    m, d, link = running
    epoch = m .epoch
    m .command (d, epoch, 1, 1, 0)
    if action == "away":
        m .away (d, "Ẩn trang", 0)
    elif action == "estop":
        m .emergency_stop (d, 0)
    else:
        m .request_arm (d, False, 0)
    assert m .snapshot () ["emergency"] == (action == "estop")
    assert link .sent_drive [-1] == (0, 0) and m .epoch > epoch
    link .push (Heartbeat (INFO, True))
    m .tick (0.3)
    m .request_arm (d, True, 0.3)
    assert m .snapshot () ["armed"] and not m .can_drive ()
    assert link .sent_arm [-1] is False
    link .push (Heartbeat (INFO, False))
    m .tick (1)
    m .request_arm (d, True, 1)
    link .push (Heartbeat (INFO, True))
    m .tick (1.1)
    assert m .can_drive () and not m .command (d, epoch, 1, 0, 1.1)
    assert link .sent_drive [-1] == (0, 0)


def test_leave_waits_for_stop (running):
    """AC7 – chỉ nhả quyền khi có GPS mới và đã khóa."""
    m, d, link = running
    link .push (GpsSpeed (0))
    m .tick (0)
    m .leave (d, "Mất mạng", 0.1)
    link .push (Heartbeat (INFO, False))
    m .tick (0.2)
    for speed in (None, 0.2):
        link .push (GpsSpeed (speed))
        m .tick (0.3)
        assert m .driver is d and m .leaving
    link .push (GpsSpeed (0.1))
    m .tick (0.4)
    assert m .driver is None


def test_link_loss_and_late_arm (running):
    """AC7 – kết nối lại khi xe báo mở khóa vẫn phải khóa lại."""
    m, d, link = running
    m .command (d, m .epoch, 1, 1, 0)
    m .tick (3.1)
    assert m .snapshot () ["link"] == "LOST" and m .throttle == 0
    link .push (Heartbeat (INFO, True))
    m .tick (3.2)
    assert not m .can_drive () and link .sent_arm [-1] is False
    assert link .sent_drive [-1] == (0, 0)


def test_held_brake (running):
    """AC4, AC6 – giữ Space không tạo liên tục epoch và dòng nhật ký mới."""
    m, d, link = running
    m .drive_keys (d, m .epoch, 1, 1, True, 0)
    epoch = m .epoch
    for i in range (1, 15):
        assert m .drive_keys (d, epoch, 1, 1, True, i / 20)
        m .tick (i / 20)
    assert m .can_drive () and m .epoch == epoch
    assert link .sent_drive [-1] == (0, 0)


def test_invalid_commands_do_not_extend_timeout (running):
    """AC7 – dữ liệu sai không được kéo dài lệnh chạy."""
    m, d, link = running
    m .command (d, m .epoch, 1, 0, 0)
    assert not m .command (d, m .epoch, float ("nan"), 0, 0.3)
    assert not m .drive_keys (d, m .epoch, True, 0, False, 0.3)
    assert not m .command (d, m .epoch - 1, 1, 1, 0.3)
    m .tick (0.41)
    assert link .sent_arm [-1] is False and link .sent_drive [-1] == (0, 0)


def test_r1_input_switch ():
    """AC3–4 – đổi từ cần sang phím không nhân đôi giới hạn lái R1."""
    link = FakeVehicleLink ()
    m = VehicleModel ("Xe 2", link, PROFILES ["r1"])
    d = object ()
    m .take (d, "Bình", 0)
    link .push (Heartbeat (INFO, False))
    m .tick (0)
    m .request_arm (d, True, 0)
    link .push (Heartbeat (INFO, True))
    m .tick (0)
    m .command (d, m .epoch, 0.5, 1, 0)
    m .tick (0.05)
    m .drive_keys (d, m .epoch, 1, 1, False, 0.05)
    m .tick (0.05)
    assert link .sent_drive [-2:] == [(0.5, 0.15)] * 2
    m .zero (d, 0.1)
    count = len (link .sent_drive)
    for i in range (1, 4):
        m .tick (0.1 + i / 30)
    assert link .sent_drive [count:] == [(0, 0)] * 3


def test_attitude_and_gps_expire (running):
    """US-08/T1 – góc theo độ và dữ liệu hết hạn không giữ số cũ."""
    from math import radians
    from rover .core .model import Attitude

    model, _, link = running
    link .push (Attitude (radians (12), radians (-6), radians (-90), 0))
    link .push (GpsSpeed (1.5))
    model .tick (0.2)
    state = model .snapshot ()
    assert [state [key] for key in ("roll", "pitch", "heading", "speed")] == pytest .approx ([12, -6, 270, 1.5])
    model .tick (1.21)
    assert all (model .snapshot () [key] is None for key in ("roll", "pitch", "heading", "speed"))


def test_history_session_and_trajectory ():
    """US-09/T2 – chỉ lưu mẫu khi có phiên và kết thúc sau khi xe đứng."""
    from unittest.mock import Mock
    from rover .core .model import Attitude, LocalPosition

    history = Mock ()
    link = FakeVehicleLink ()
    model = VehicleModel ("Xe 1", link, PROFILES ["ackermann"], history = history)
    driver = object ()
    link .push (Heartbeat (INFO, False))
    model .tick (0)
    assert model .take (driver, "An", 0)
    history .session_started .assert_called_once_with ("An")
    link .push (Attitude (0, 0, 0, 0))
    link .push (LocalPosition (1, 2, 0, 0, 0, 0))
    model .tick (0.2)
    history .track .assert_called_once_with (1, 2, 0, None)
    model .leave (driver, "Rời xe", 0.3)
    history .session_ended .assert_not_called ()
    link .push (Heartbeat (INFO, False))
    link .push (GpsSpeed (0))
    model .tick (0.4)
    history .session_ended .assert_called_once_with ("Rời xe")


@pytest.mark.parametrize (("speed", "shown"), [(None, None), (0.09, 0.0), (0.1, 0.1), (0.11, 0.11)])
def test_gps_noise_for_view_and_history (speed, shown):
    from unittest.mock import Mock
    from rover .core .model import Attitude, LocalPosition
    from rover .drivers .mysql_history import VehicleHistory

    writer = Mock ()
    history = VehicleHistory (writer, "Xe 1", "ackermann")
    link = FakeVehicleLink ()
    model = VehicleModel ("Xe 1", link, PROFILES ["ackermann"], history = history)
    assert model .take (object (), "An", 0)
    link .push (Heartbeat (INFO, False))
    link .push (Attitude (0, 0, 0, 0))
    link .push (LocalPosition (1, 2, 0, 5, 0, 0))
    link .push (GpsSpeed (speed))
    model .tick (0.2)

    assert model .snapshot () ["speed"] == shown
    assert model ._speed == speed
    samples = [call .args [3] for call in writer .put .call_args_list if call .args [0] == "track"]
    assert samples == [(1, 2, 0, shown)]


def test_map_position_uses_each_rover_origin_and_expires (running):
    from rover .core .model import LocalPosition
    from rover .core .vehicle_model import MapFrame

    model, _, link = running
    model .map_frame = MapFrame ("yard", (-34, -34, 34, 34), east = 2, north = 4)
    link .push (LocalPosition (3, -1, 0, 0, 0, 0))
    model .tick (0.1)
    state = model .snapshot ()
    assert state ["map_world"] == "yard"
    assert state ["map_position"] == (1, 7)
    assert model .map_frame .local_position (*state ["map_position"]) == (3, -1)
    link .push (Heartbeat (INFO, True))
    model .tick (1.2)
    assert model .snapshot () ["map_position"] is None


def test_edit_map_route_without_driving (running):
    from rover .core .vehicle_model import MapFrame

    model, driver, _ = running
    model .map_frame = MapFrame ("yard", (-34, -34, 34, 34), 0, 4)
    epoch = model .epoch
    assert not model .edit_route (object (), epoch, "add", [1, 2])
    assert not model .edit_route (driver, epoch - 1, "add", [1, 2])
    assert not model .edit_route (driver, epoch, "add", [35, 2])
    assert not model .edit_route (driver, epoch, "add", [float ("nan"), 2])
    for point in ([1, 2], [3, 4], [5, 6]):
        assert model .edit_route (driver, epoch, "add", point)
    assert model .snapshot () ["route"] == [(1, 2), (3, 4), (5, 6)]
    assert model .edit_route (driver, epoch, "undo", None)
    assert model .snapshot () ["route"] == [(1, 2), (3, 4)]
    assert model .edit_route (driver, epoch, "clear", None)
    assert model .snapshot () ["route"] == []
    assert (model .throttle, model .steer, model .epoch) == (0, 0, epoch)
