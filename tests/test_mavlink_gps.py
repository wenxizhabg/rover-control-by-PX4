"""Test driver đổi GPS_RAW_INT ra mét (US-09/T1), không cần PX4."""

from types import SimpleNamespace

import pytest

from rover .core .model import GpsPosition, GpsSpeed
from rover .drivers .mavlink_gps import WebVehicleLink

LAT, LON = 473977420, 85455940  # vị trí mặc định của mô phỏng PX4 (độ x 1e7)


@pytest .fixture
def link ():
    link = WebVehicleLink ("udpin:127.0.0.1:0")
    yield link
    link .close ()


def receive (link, lat, lon, fix_type = 3, vel = 150) -> list:
    link .conn .messages ["GPS_RAW_INT"] = SimpleNamespace (lat = lat, lon = lon, fix_type = fix_type, vel = vel)
    return link .poll ()


def place (events):
    return next ((e .x, e .y) for e in events if isinstance (e, GpsPosition))


def test_position_is_in_metres_north_and_east_of_the_first_fix (link):
    events = receive (link, LAT, LON)
    assert place (events) == (0.0, 0.0) and GpsSpeed (1.5) in events
    # 1e-4 độ vĩ là 11,12 m; ở vĩ độ 47,4 thì 1e-4 độ kinh chỉ còn 7,53 m.
    assert place (receive (link, LAT + 1000, LON)) == pytest .approx ((11.12, 0.0), abs = 0.01)
    assert place (receive (link, LAT, LON + 1000)) == pytest .approx ((0.0, 7.53), abs = 0.01)
    assert place (receive (link, LAT - 1000, LON - 1000)) == pytest .approx ((-11.12, -7.53), abs = 0.01)


def test_origin_stays_the_same_after_gps_is_lost_and_back (link):
    assert receive (link, LAT + 5000, LON, fix_type = 1) == []  # chưa bắt được vệ tinh: không được lấy làm gốc
    receive (link, LAT, LON)
    assert receive (link, 0, 0, fix_type = 0) == []
    assert place (receive (link, LAT + 1000, LON)) == pytest .approx ((11.12, 0.0), abs = 0.01)


def test_same_packet_is_reported_once (link):
    assert len (receive (link, LAT, LON)) == 2
    assert link .poll () == []
