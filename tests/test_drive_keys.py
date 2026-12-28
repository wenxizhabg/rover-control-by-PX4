"""Test lái bằng phím và cách hiện vận tốc trong Model (US-07/T5, US-08/T2). Chạy: pytest"""

import asyncio
import json

from fakes import FakeVehicleLink
from rover .core .model import GpsSpeed, Heartbeat
from rover .core .vehicle import PROFILES
from rover .core .vehicle_model import VehicleModel
from rover .web .controller import Client, FleetController
from test_vehicle_model import DRIVER, INFO, OTHER, moving, ready


def hold (model, start: float, seconds: float, throttle = 0, steer = 0, brake = False) -> float:
    """Giữ phím như trang web và máy chủ thật: mỗi 1/30 giây một tin và một tick. Trả thời điểm kết thúc."""
    now = start
    for _ in range (round (seconds * 30)):
        now += 1 / 30
        model .drive_keys (DRIVER, model .epoch, throttle, steer, brake, now)
        model .tick (now)
    return now


def test_holding_w_ramps_up_and_releasing_coasts_to_zero ():
    model, link = ready ()
    now = hold (model, 0.0, 0.5, throttle = 1)
    half = model .throttle
    now = hold (model, now, 0.5, throttle = 1)
    assert 0.3 < half < 0.5 and model .throttle > half + 0.3
    assert link .manual_mode_requests == 1
    now = hold (model, now, 0.2)
    assert 0.0 < model .throttle < 0.8
    hold (model, now, 1.0)
    assert link .sent_drive [-1] == (0.0, 0.0)


def test_space_brakes_at_once ():
    model, link = ready ()
    now = hold (model, 0.0, 1.0, throttle = 1, steer = 1)
    model .drive_keys (DRIVER, model .epoch, 1, 1, True, now)
    assert link .sent_drive [-1] == (0.0, 0.0)
    requests = link .manual_mode_requests
    hold (model, now, 0.5, throttle = 1, brake = True)
    assert link .sent_drive [-1] == (0.0, 0.0) and link .manual_mode_requests == requests


def test_only_the_driver_can_use_keys ():
    model, link = ready ()
    assert not model .drive_keys (OTHER, model .epoch, 1, 0, False, 0.0)
    model .tick (0.1)
    assert model .throttle == 0.0


def test_silence_while_holding_a_key_locks_the_vehicle ():
    model, link = ready ()
    now = hold (model, 0.0, 0.5, throttle = 1)
    model .tick (now + 0.41)
    model .tick (now + 0.5)
    assert link .sent_drive [-1] == (0.0, 0.0) and link .sent_arm == [False]


def test_old_keys_do_nothing_after_emergency_stop ():
    model, link = ready ()
    now = hold (model, 0.0, 0.5, throttle = 1)
    old = model .epoch
    model .emergency_stop (DRIVER, now)
    model .request_arm (DRIVER, True, now)
    assert not model .drive_keys (DRIVER, old, 1, 0, False, now)
    model .tick (now + 0.1)
    assert link .sent_drive [-1] == (0.0, 0.0)


def test_steering_limit_of_the_profile_is_applied_once ():
    link = FakeVehicleLink ()
    model = VehicleModel ("xe", link, PROFILES ["r1"])
    link .push (Heartbeat (INFO, armed = True))
    model .tick (0.0)
    model .take (DRIVER, "An", 0.0)
    hold (model, 0.0, 1.0, steer = 1)
    assert link .sent_drive [-1] == (0.0, 0.15)


def test_switching_between_levers_and_keys_does_not_jump ():
    model, link = ready ()
    model .command (DRIVER, model .epoch, 0.6, -0.4, 0.1)
    model .drive_keys (DRIVER, model .epoch, 1, -1, False, 0.1)
    model .tick (0.1 + 1 / 30)
    assert 0.6 <= model .throttle < 0.65 and -0.5 < model .steer <= -0.4
    # Có tin từ cần gạt thì mức của cần được dùng ngay, các tick sau không kéo ga theo phím nữa.
    assert model .command (DRIVER, model .epoch, 0.2, 0.0, 0.2)
    model .tick (0.25)
    assert (model .throttle, model .steer) == (0.2, 0.0)


def test_key_held_while_locked_does_not_start_the_vehicle_after_unlock ():
    model, link = ready ()
    link .push (Heartbeat (INFO, armed = False))
    model .tick (0.1)
    old = model .epoch
    assert not model .drive_keys (DRIVER, old, 1, 0, False, 0.2)
    link .push (Heartbeat (INFO, armed = True))
    model .tick (0.3)
    assert not model .drive_keys (DRIVER, old, 1, 0, False, 0.35) and model .throttle == 0.0


def test_strange_key_values_count_as_not_pressed ():
    model, link = ready ()
    for bad in (True, 5, "1", None, [1], float ("nan")):
        model .drive_keys (DRIVER, model .epoch, bad, bad, "x", 0.1)
        model .tick (0.1)
        model .tick (0.2)
        assert (model .throttle, model .steer) == (0.0, 0.0)


def test_controller_passes_keys_to_the_model_and_echoes ():
    model, link = ready ()
    sent = []

    class Page:
        async def send_json (self, data):
            sent .append (data)

    client = Client (Page (), "a")
    client .model, model .driver = model, client
    controller = FleetController ([model], lambda: 0.1)
    message = {"type": "keys", "epoch": model .epoch, "throttle": 1, "steer": -1, "brake": False, "t": 7, "rtt": 5}
    asyncio .run (controller ._handle (client, json .dumps (message)))
    model .tick (0.2)
    assert model .throttle > 0.0 and model .steer < 0.0
    assert sent == [{"type": "echo", "t": 7}] and client .rtt == [5.0]


def test_speed_is_unknown_when_the_vehicle_is_lost_or_data_is_old ():
    model, link = ready ()
    link .push (moving (3.0))
    link .push (GpsSpeed (1.5))
    model .tick (0.5)
    assert model .snapshot () ["speed"] == 1.5
    model .tick (1.6)  # cả hai số đều cũ quá 1 giây
    assert model .snapshot () ["speed"] is None
    link .push (GpsSpeed (1.5))
    model .tick (3.5)  # vẫn còn số mới nhưng HEARTBEAT cuối đã quá 3 giây
    assert model .snapshot () ["link"] == "LOST" and model .snapshot () ["speed"] is None


def test_losing_the_vehicle_is_not_logged_as_stopped ():
    model, link = ready ()
    for i in range (1, 11):
        link .push (GpsSpeed (2.0))
        model .command (DRIVER, model .epoch, 0.6, 0.0, i / 10)
        model .tick (i / 10)
    for i in range (11, 50):
        model .tick (i / 10)
    lines = [text for _, text in model .events]
    assert "mất tín hiệu xe" in lines and "đã dừng, đứng yên" not in lines


def test_reverse_is_limited_to_a_quarter_for_lever_and_keys ():
    model, link = ready ()
    model .command (DRIVER, model .epoch, -1.0, 0.0, 0.0)
    assert link .sent_drive [-1] == (-0.25, 0.0)
    model .command (DRIVER, model .epoch, 1.0, 0.0, 0.1)
    assert model .throttle == 1.0
    model .command (DRIVER, model .epoch, 0.0, 0.0, 0.2)
    for i in range (30):
        now = 0.2 + i * 0.05
        model .drive_keys (DRIVER, model .epoch, -1, 0, False, now)
        model .tick (now)
    assert model .throttle == -0.25
    # Nhả S là giảm ga ngay, không phải chờ mức ga ẩn đi từ -1 về.
    for i in range (5):
        now += 0.05
        model .drive_keys (DRIVER, model .epoch, 0, 0, False, now)
        model .tick (now)
    assert model .throttle == 0.0
