"""US-07a/T1 – kiểm tra hợp đồng giữa Model và driver bằng dữ liệu giả."""

import asyncio
from typing import get_args, get_type_hints
from unittest.mock import create_autospec

from fakes import FakeVehicleLink
from rover .core .model import ArmAck, GpsSpeed, VehicleEvent
from rover .hal import CameraSource, DriveHistory, Fleet, HistoryReader, VehicleLink


def test_link_events ():
    """AC5, AC8 – phân biệt xe đứng yên với thiếu dữ liệu GPS khi nhận xác nhận lệnh."""
    fake = FakeVehicleLink ()
    link: VehicleLink = fake
    events = [ArmAck (True), GpsSpeed (0.0), GpsSpeed (None)]
    for event in events:
        assert isinstance (event, VehicleEvent)
        fake .push (event)
    assert link .poll () == events
    assert link .poll () == []
    assert get_type_hints (GpsSpeed) ["speed"] == float | None
    assert VehicleEvent in get_args (get_type_hints (VehicleLink .poll) ["return"])


def test_replace_vehicle_link ():
    """AC5–7 – kênh thay thế nhận lệnh dừng và khóa độc lập với kênh cũ."""
    first, second = FakeVehicleLink (), FakeVehicleLink ()
    link: VehicleLink = first
    link .close ()
    link = second
    link .send_drive (0.0, 0.0)
    link .send_arm (False)
    assert first .closed and not first .sent_drive and not first .sent_arm
    assert second .sent_drive == [(0.0, 0.0)]
    assert second .sent_arm == [False]


def test_history_contract ():
    """AC8 – ghi được sự kiện khi mẫu hành trình chưa có vận tốc."""
    history = create_autospec (DriveHistory, instance = True, spec_set = True)
    history .session_started ("An")
    history .event ("Đã mở khóa")
    history .track (1.0, 2.0, 90.0, None)
    history .session_ended ("Rời xe")
    assert get_type_hints (DriveHistory .track) ["speed"] == float | None


def test_async_drivers ():
    """AC7–8 – các thao tác chờ tài nguyên được gọi ngoài vòng điều khiển."""
    async def run ():
        fleet = create_autospec (Fleet, instance = True, spec_set = True)
        camera = create_autospec (CameraSource, instance = True, spec_set = True)
        reader = create_autospec (HistoryReader, instance = True, spec_set = True)
        await fleet .spawn (0)
        await camera .start ()
        camera .next_frame .return_value = (1.5, b"jpeg")
        at, frame = await camera .next_frame (0.0)
        assert at == 1.5 and frame == b"jpeg"
        await camera .stop ()
        await fleet .remove (0)
        await reader .sessions ()
        await reader .session (1)

    asyncio .run (run ())
