"""Test Model gửi điểm đường chạy cho nơi lưu lịch sử (US-09/T1): thời gian giả lập."""

from fakes import FakeVehicleLink
from rover .core .model import Attitude, GpsSpeed, Heartbeat, LocalPosition
from rover .core .vehicle import PROFILES
from rover .core .vehicle_model import NoHistory, VehicleModel
from test_vehicle_model import DRIVER, INFO


class Points (NoHistory):
    def __init__ (self): self .points = []
    def track (self, x, y, heading, speed): self .points .append ((x, y, heading, speed))


def start (driven = True):
    link, history = FakeVehicleLink (), Points ()
    model = VehicleModel ("xe", link, PROFILES ["ackermann"], history)
    link .push (Heartbeat (INFO, armed = True))
    model .tick (0.0)
    if driven:
        model .take (DRIVER, "An", 0.0)
    return model, link, history .points


def run (model, link, start_at: float, seconds: float, armed = True, telemetry = True) -> float:
    """Chạy 30 tick mỗi giây như máy chủ; xe gửi số liệu đều đặn."""
    now = start_at
    for i in range (round (seconds * 30)):
        now += 1 / 30
        if telemetry:
            link .push (Heartbeat (INFO, armed = armed))
            link .push (LocalPosition (2.0, -1.0, 0, 0, 0, 0))
            link .push (Attitude (0, 0, 1.57, 0))
            link .push (GpsSpeed (1.5))
        model .command (DRIVER, model .epoch, 0.5, 0.0, now)
        model .tick (now)
    return now


def test_five_points_per_second_while_driven ():
    model, link, points = start ()
    now = run (model, link, 0.0, 2.0)
    assert 9 <= len (points) <= 11 and points [0] == (2.0, -1.0, 1.57, 1.5)
    run (model, link, now, 8.0)
    assert 49 <= len (points) <= 51


def test_no_driver_means_no_points ():
    model, link, points = start (driven = False)
    run (model, link, 0.0, 2.0)
    assert points == []


def test_points_continue_until_the_leaving_driver_loses_the_seat ():
    model, link, points = start ()
    now = run (model, link, 0.0, 1.0)
    model .leave (DRIVER, "nhả lái", now)
    before = len (points)
    now = run (model, link, now, 1.0)  # xe chưa báo khóa: vẫn chưa nhả quyền lái
    assert model .driver is DRIVER and len (points) >= before + 4
    now = run (model, link, now, 3.0, armed = False)
    assert model .driver is None
    after = len (points)
    run (model, link, now, 1.0, armed = False)
    assert len (points) == after


def test_no_points_without_position_or_when_vehicle_is_lost ():
    model, link, points = start ()
    now = run (model, link, 0.0, 0.5, telemetry = False)
    assert points == []
    now = run (model, link, now, 1.0)
    now = run (model, link, now, 3.5, telemetry = False)
    lost_at = len (points)
    run (model, link, now, 1.0, telemetry = False)
    assert model .snapshot () ["link"] == "LOST" and len (points) == lost_at
