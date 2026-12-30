"""US-07b/T1 – kiểm tra cấp vị trí và thu hồi riêng từng xe."""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from rover .drivers .gazebo_fleet import GazeboFleet, world_name


@pytest.fixture
def fleet (monkeypatch):
    monkeypatch .setenv ("PX4_DIR", "/tmp/px4-test")
    monkeypatch .setenv ("PX4_GZ_WORLD", "yard")
    monkeypatch .setenv ("GZ_PARTITION", "rover_test")
    return GazeboFleet ()


def test_world (tmp_path):
    """AC2 – chỉ dùng một sân xác định cho mọi xe."""
    worlds = Path (__file__) .parents [1] / "sim/worlds"
    for name in ("yard", "city"):
        assert world_name (worlds / (name + ".sdf")) == name
    path = tmp_path / "custom.sdf"
    path .write_text ('<sdf><world name="custom"/></sdf>')
    assert world_name (path) == "custom"
    for xml in ('<sdf><world name="a/b"/></sdf>', '<sdf><world name="a"/><world name="b"/></sdf>'):
        path .write_text (xml)
        with pytest .raises (ValueError):
            world_name (path)


def test_slots (fleet, monkeypatch):
    """AC2, AC6 – hai yêu cầu cùng vị trí không được mở hai PX4."""
    start = AsyncMock (side_effect = [Mock (returncode = None) for _ in range (5)])
    monkeypatch .setattr (fleet, "_start", start)
    monkeypatch .setattr (fleet, "_present", AsyncMock (side_effect = [False, True] * 5))

    async def run ():
        for index in (-1, 4, True, 1.5):
            with pytest .raises (ValueError):
                await fleet .spawn (index)
        await asyncio .gather (*(fleet .spawn (i) for i in range (4)))
        with pytest .raises (RuntimeError):
            await fleet .spawn (0)
        assert start .await_count == 4

    asyncio .run (run ())


def test_camera_resolution (fleet, monkeypatch, tmp_path):
    import json
    import xml.etree.ElementTree as ET

    directory = tmp_path / "Tools/simulation/gz/models/rover_ackermann"
    directory .mkdir (parents = True)
    (directory / "model.sdf") .write_text ('<sdf><model><link name="base_link"/></model></sdf>')
    fleet ._env ["PX4_DIR"] = str (tmp_path)
    create = AsyncMock (return_value = "data: true")
    monkeypatch .setattr (fleet, "_gz", create)
    monkeypatch .setattr ("rover.drivers.gazebo_fleet.GazeboCamera", Mock (return_value = Mock (start = AsyncMock ())))

    asyncio .run (fleet ._create_model (0, 0, 0, camera_enabled = True))

    request = create .await_args .args [-1]
    sdf, _ = json .JSONDecoder () .raw_decode (request .removeprefix ("sdf: "))
    model = ET .fromstring (sdf) .find ("model")
    mount = model .find ("link[@name='camera_pan_link']/pose")
    sensor = model .find ("link[@name='camera_link']/sensor")
    assert mount .get ("relative_to") == "base_link" and mount .text == "-0.22 0 0.39 0 0 0"
    assert sensor .find ("pose") is None
    assert sensor .findtext ("camera/image/width") == "1600"
    assert sensor .findtext ("camera/image/height") == "900"


def test_start_failure (fleet, monkeypatch):
    """AC6 – lỗi mở PX4 không làm mất vị trí còn trống."""
    start = AsyncMock (side_effect = [OSError (), Mock (returncode = None)])
    monkeypatch .setattr (fleet, "_start", start)
    monkeypatch .setattr (fleet, "_present", AsyncMock (side_effect = [False, False, True]))

    async def run ():
        with pytest .raises (OSError):
            await fleet .spawn (1)
        await fleet .spawn (1)
        assert start .await_count == 2

    asyncio .run (run ())


def test_remove_one (fleet, monkeypatch):
    """AC5–6 – chỉ giải phóng vị trí sau khi Gazebo xác nhận xe không còn trên sân."""
    a, b = Mock (returncode = None), Mock (returncode = None)
    stop = AsyncMock ()
    monkeypatch .setattr (fleet, "_start", AsyncMock (side_effect = [a, b, Mock (returncode = None)]))
    monkeypatch .setattr (fleet, "_stop", stop)
    monkeypatch .setattr (fleet, "_present", AsyncMock (side_effect = [False, True, False, True, True, True, False, False, True]))
    remove = AsyncMock (side_effect = [RuntimeError (), None])
    monkeypatch .setattr (fleet, "_delete", remove)

    async def run ():
        await fleet .spawn (0)
        await fleet .spawn (1)
        with pytest .raises (RuntimeError):
            await fleet .remove (0)
        with pytest .raises (RuntimeError):
            await fleet .spawn (0)
        await fleet .remove (0)
        await fleet .spawn (0)
        assert all (call .args == (a,) for call in stop .await_args_list)
        remove .assert_awaited_with (0)

    asyncio .run (run ())


def test_existing_model (fleet, monkeypatch):
    """AC2 – không chiếm hoặc xóa xe có sẵn trên sân."""
    monkeypatch .setattr (fleet, "_present", AsyncMock (return_value = True))
    start = AsyncMock ()
    monkeypatch .setattr (fleet, "_start", start)
    with pytest .raises (RuntimeError):
        asyncio .run (fleet .spawn (0))
    start .assert_not_awaited ()


def test_px4_exits_during_start (fleet, monkeypatch):
    """AC5–6 – thu hồi cả mô hình tạo dở trước khi cho phép thử lại."""
    start = AsyncMock (side_effect = [Mock (returncode = 1), Mock (returncode = None)])
    remove = AsyncMock ()
    monkeypatch .setattr (fleet, "_start", start)
    monkeypatch .setattr (fleet, "_delete", remove)
    monkeypatch .setattr (fleet, "_present", AsyncMock (side_effect = [False, True, True, False, False, True]))

    async def run ():
        with pytest .raises (RuntimeError, match = "PX4"):
            await fleet .spawn (2)
        remove .assert_awaited_once_with (2)
        await fleet .spawn (2)

    asyncio .run (run ())


def test_concurrent_requests (fleet, monkeypatch):
    """AC2, AC6 – chỉ một yêu cầu được giữ vị trí trong lúc chờ PX4."""
    async def run ():
        started = asyncio .Event ()
        ready = asyncio .Event ()

        async def start (slot):
            started .set ()
            await ready .wait ()
            return Mock (returncode = None)

        monkeypatch .setattr (fleet, "_start", start)
        monkeypatch .setattr (fleet, "_present", AsyncMock (side_effect = [False, True]))
        first = asyncio .create_task (fleet .spawn (0))
        await asyncio .wait_for (started .wait (), 1)
        second = asyncio .create_task (fleet .spawn (0))
        await asyncio .sleep (0)
        ready .set ()
        await first
        with pytest .raises (RuntimeError, match = "đã được sử dụng"):
            await second

    asyncio .run (run ())


def test_capture_map_once_per_world (fleet, monkeypatch):
    create = AsyncMock (return_value = "data: true")
    camera = Mock (start = AsyncMock (), stop = AsyncMock (),
                   next_frame = AsyncMock (return_value = (1, b"jpeg")))
    monkeypatch .setattr (fleet, "_gz", create)
    monkeypatch .setattr ("rover.drivers.gazebo_fleet.GazeboCamera", Mock (return_value = camera))

    async def run ():
        first, second = await asyncio .gather (fleet .overview (), fleet .overview ())
        assert first is second
        assert first .world == "yard"
        assert first .bounds == (-34, -34, 34, 34)
        assert first .jpeg == b"jpeg"
        assert create .await_count == 2
        assert "/world/yard/create" in create .await_args_list [0] .args
        assert "/world/yard/remove" in create .await_args_list [1] .args
        camera .next_frame .assert_awaited_once_with (0)

    asyncio .run (run ())


def test_custom_map_bounds (fleet):
    fleet ._world = "custom"
    with pytest .raises (ValueError, match = "ROVER_MAP_BOUNDS"):
        fleet ._overview_bounds ()
    fleet ._env ["ROVER_MAP_BOUNDS"] = "-20,-10,40,10"
    assert fleet ._overview_bounds () == (-20, -30, 40, 30)


@pytest.mark.parametrize ("yaw, expected", [(0, 90), (90, 0), (91, 359), (180, 270), (-90, 180)])
def test_heading_uses_gazebo_enu (yaw, expected):
    from math import cos, radians, sin
    from rover .drivers .gazebo_heading import compass_heading

    half = radians (yaw) / 2
    assert compass_heading (0, 0, sin (half), cos (half)) == pytest .approx (expected, abs = 1e-9)


def test_respawn_uses_a_new_gazebo_model_and_camera_topic (fleet, monkeypatch):
    names = []
    heading = Mock (return_value = 90)

    async def start (slot):
        names .append ((fleet ._model_name (slot), fleet ._camera_topic (slot)))
        return Mock (returncode = None)

    monkeypatch .setattr (fleet, "_start", start)
    monkeypatch .setattr (fleet, "_stop", AsyncMock ())
    monkeypatch .setattr (fleet, "_present", AsyncMock (side_effect = [False, True, False, False, True]))
    monkeypatch .setattr (fleet ._headings, "heading", heading)

    async def run ():
        await fleet .spawn (0)
        await fleet .remove (0)
        await fleet .spawn (0)

    asyncio .run (run ())
    assert names [0] [0] != names [1] [0]
    assert names [0] [1] != names [1] [1]
    assert fleet .heading (0, 1) == 90
    heading .assert_called_once_with (names [1] [0], 1)
