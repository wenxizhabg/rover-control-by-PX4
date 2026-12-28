"""Test xe giả của chế độ --demo (US-07/T1): thời gian giả lập, không cần PX4."""

from fakes import FakeClock
from rover .core .model import ArmAck, Attitude, GpsPosition, GpsSpeed, Heartbeat, LocalPosition
from rover .drivers .demo_link import DemoVehicleLink


def run (link, clock, seconds: float) -> list:
    """Chạy như vòng lặp máy chủ, 30 lần / giây; trả mọi gói nhận được."""
    events = []
    for _ in range (round (seconds * 30)):
        clock .advance (1 / 30)
        events += link .poll ()
    return events


def last (events: list, kind: type):
    return [e for e in events if isinstance (e, kind)] [-1]


def armed_link ():
    clock = FakeClock ()
    link = DemoVehicleLink (clock .now)
    link .send_arm (True)
    return link, clock


def test_armed_vehicle_moves_and_turns ():
    link, clock = armed_link ()
    link .send_drive (0.5, 0.0)
    events = run (link, clock, 3.0)
    assert last (events, LocalPosition) .x > 2.0 and last (events, GpsPosition) .x > 2.0
    assert abs (last (events, GpsSpeed) .speed - 1.5) < 0.01
    # Lái dương là quay phải, tức hướng tăng.
    link .send_drive (0.5, 0.5)
    events = run (link, clock, 1.0)
    assert last (events, Attitude) .yaw > 0.1 and last (events, LocalPosition) .y > 0.0


def test_locking_stops_the_vehicle_within_half_a_second ():
    link, clock = armed_link ()
    link .send_drive (1.0, 0.0)
    assert last (run (link, clock, 3.0), GpsSpeed) .speed > 2.9
    link .send_arm (False)
    events = run (link, clock, 0.5)
    assert last (events, GpsSpeed) .speed < 0.01


def test_locked_vehicle_ignores_throttle ():
    clock = FakeClock ()
    link = DemoVehicleLink (clock .now)
    link .send_drive (1.0, 1.0)
    events = run (link, clock, 2.0)
    position = last (events, LocalPosition)
    assert (position .x, position .y) == (0.0, 0.0) and last (events, GpsSpeed) .speed == 0.0


def test_arm_is_acknowledged_and_heartbeat_comes_every_second ():
    clock = FakeClock ()
    link = DemoVehicleLink (clock .now)
    first = link .poll ()
    assert last (first, Heartbeat) .armed is False
    link .send_arm (True)
    assert ArmAck (accepted = True) in link .poll ()
    beats = [e for e in run (link, clock, 5.0) if isinstance (e, Heartbeat)]
    assert 4 <= len (beats) <= 5 and all (b .armed for b in beats)


def test_vehicle_is_level_at_rest_and_tilts_only_while_moving ():
    link, clock = armed_link ()

    def largest_roll () -> float:
        return max (abs (e .roll) for e in run (link, clock, 10.0) if isinstance (e, Attitude))

    assert largest_roll () == 0.0
    link .send_drive (1.0, 0.0)
    assert 0.03 < largest_roll () < 0.09  # từ 2 đến 5 độ
