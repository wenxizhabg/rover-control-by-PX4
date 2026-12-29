"""Test phần camera, không cần Gazebo. Chạy: pytest"""

import asyncio
import json

import pytest
from aiohttp .test_utils import TestClient, TestServer

from rover .core .model import Heartbeat
from rover .drivers .gazebo_camera import GazeboCamera
from rover .web .camera import VehicleCamera
from rover .web .controller import Client, FleetController
from rover .web .server import make_app
from test_vehicle_model import INFO, ready


def test_only_the_driver_changes_camera_fps ():
    model, _ = ready ()
    camera = VehicleCamera ("xe", GazeboCamera ("xe", "/camera/0"))
    controller = FleetController ([model], lambda: 0.0, [camera])
    driver, viewer = Client (None, "a"), Client (None, "b")
    driver .model = viewer .model = model
    model .driver = driver

    def ask (client, fps):
        asyncio .run (controller ._handle (client, json .dumps ({"type": "camera_fps", "fps": fps})))
        return camera .fps

    assert ask (viewer, 30) == 15
    assert ask (driver, 999) == 15
    assert ask (driver, "30") == 15
    assert ask (driver, [30]) == 15
    assert ask (driver, 30) == 30


class FakeSource:
    """Nguồn hình giả: có sẵn một hình mới mỗi lần được hỏi."""

    def __init__ (self): self .fps, self .pan, self .tilt, self .calls, self .at = 15, 0.0, 0.0, [], 0.0
    def set_fps (self, fps): return True
    def set_look (self, pan, tilt): self .pan, self .tilt = pan, tilt; return True
    async def start (self): self .calls .append ("start")
    async def stop (self): self .calls .append ("stop")

    async def next_frame (self, after):
        await asyncio .sleep (0.01)
        self .at += 1.0
        return self .at, b"jpeg %d" % self .at


class BrokenSource:
    """Nguồn hình lúc nào cũng báo lỗi."""

    fps = 15
    pan = 0.0
    tilt = 0.0
    def __init__ (self, error): self ._error = error
    def set_fps (self, fps): raise self ._error
    def set_look (self, pan, tilt): raise self ._error
    async def start (self): pass
    async def stop (self): raise self ._error
    async def next_frame (self, after): raise self ._error


async def until (condition, seconds = 2.0):
    for _ in range (round (seconds / 0.01)):
        if condition ():
            return True
        await asyncio .sleep (0.01)
    return False


def test_source_runs_only_while_someone_is_watching ():
    source = FakeSource ()

    async def run ():
        model, _ = ready ()
        async with TestClient (TestServer (make_app ([model], [VehicleCamera ("xe", source)]))) as client:
            first, second = await client .ws_connect ("/camera?vehicle=0"), await client .ws_connect ("/camera?vehicle=0")
            assert (await first .receive_bytes ()) .startswith (b"jpeg")
            assert (await second .receive_bytes ()) .startswith (b"jpeg")
            assert source .calls == ["start"]
            await first .close ()
            await second .send_str ("ok")
            await second .receive_bytes ()
            assert source .calls == ["start"]
            await second .close ()
            assert await until (lambda: "stop" in source .calls)
            assert source .calls == ["start", "stop"]

    asyncio .run (run ())


def test_next_frame_is_sent_only_after_the_page_says_ok ():
    source = FakeSource ()

    async def run ():
        model, _ = ready ()
        async with TestClient (TestServer (make_app ([model], [VehicleCamera ("xe", source)]))) as client:
            page = await client .ws_connect ("/camera?vehicle=0")
            await page .receive_bytes ()
            await asyncio .sleep (0.1)
            assert source .at == 1.0
            await page .send_str ("ok")
            assert await page .receive_bytes () == b"jpeg 2"

    asyncio .run (run ())


@pytest .mark .parametrize ("error", [RuntimeError ("hỏng"), OSError ("hỏng"), TimeoutError ()])
def test_broken_camera_does_not_stop_driving (error):
    async def run ():
        model, link = ready ()
        model .driver = None  # để trang web dưới đây xin lái
        async with TestClient (TestServer (make_app ([model], [VehicleCamera ("xe", BrokenSource (error))]))) as client:
            link .push (Heartbeat (INFO, armed = True))
            assert await until (model .can_drive)
            await client .ws_connect ("/camera?vehicle=0")
            page = await client .ws_connect ("/ws")
            await page .send_json ({"type": "join", "name": "An", "vehicle": 0})
            await page .send_json ({"type": "take"})
            assert await until (lambda: model .driver is not None)
            await page .send_json ({"type": "camera_fps", "fps": 30})
            await page .send_json ({"type": "camera_look", "pan": 45, "tilt": 10})
            await page .send_json ({"type": "drive", "epoch": model .epoch, "throttle": 0.5, "steer": 0.0})
            assert await until (lambda: link .sent_drive [-1] == (0.5, 0.0))

    asyncio .run (asyncio .wait_for (run (), 10))


def test_only_the_driver_turns_camera ():
    model, _ = ready ()
    camera = VehicleCamera ("xe", GazeboCamera ("xe", "/camera/0"))
    controller = FleetController ([model], lambda: 0.0, [camera])
    driver, viewer = Client (None, "a"), Client (None, "b")
    driver .model = viewer .model = model
    model .driver = driver

    def ask (client, pan, tilt):
        asyncio .run (controller ._handle (client, json .dumps ({"type": "camera_look", "pan": pan, "tilt": tilt})))
        return camera .look

    assert ask (viewer, 90, 15) == (0.0, 0.0)
    assert ask (driver, 90, 15) == (90.0, 15.0)
    # Đang rời xe thì không cho xoay nữa.
    model .leaving = True
    assert ask (driver, 0, 0) == (90.0, 15.0)


@pytest .mark .parametrize ("pan, tilt", [
    ("90", 0), (0, "10"), (None, 0), (0, None), (True, 0), (0, False),
    ([10], 0), (float ("nan"), 0), (0, float ("inf")), (float ("-inf"), 0),
])
def test_camera_look_rejects_bad_values (pan, tilt):
    camera = VehicleCamera ("xe", GazeboCamera ("xe", "/camera/0"))
    assert camera .set_look (45, 10) is True
    assert camera .set_look (pan, tilt) is False
    assert camera .look == (45.0, 10.0)


def test_camera_look_clamps_tilt_and_wraps_pan ():
    camera = GazeboCamera ("xe", "/camera/0")
    assert camera .set_look (270, 60) is True
    assert camera .pan == -90.0
    assert camera .tilt == 30.0
    assert camera .set_look (-270, -55) is True
    assert camera .pan == 90.0
    assert camera .tilt == -30.0
    assert camera .set_look (180, 0) is True
    assert camera .pan == 180.0
    assert camera .set_look (-180, 0) is True
    assert camera .pan == 180.0


def test_state_includes_camera_look ():
    model, _ = ready ()
    viewer = Client (None, "a")
    viewer .model = model
    without_cam = FleetController ([model], lambda: 0.0)
    s0 = without_cam ._state (viewer, {model: model .snapshot ()})
    assert s0 ["camera_pan"] is None and s0 ["camera_tilt"] is None

    source = GazeboCamera ("xe", "/camera/0")
    source .set_look (-45, 12)
    with_cam = FleetController ([model], lambda: 0.0, [VehicleCamera ("xe", source)])
    s1 = with_cam ._state (viewer, {model: model .snapshot ()})
    assert s1 ["camera_pan"] == -45.0 and s1 ["camera_tilt"] == 12.0


def test_gazebo_camera_writes_look_command ():
    class FakeStdin:
        def __init__ (self): self .lines = []
        def write (self, data): self .lines .append (data)

    class FakeProcess:
        returncode = None
        def __init__ (self): self .stdin = FakeStdin ()

    source = GazeboCamera ("xe", "/camera/0")
    source ._process = FakeProcess ()
    assert source .set_look (45, -15) is True
    assert source ._process .stdin .lines == [b"look 45.00 -15.00\n"]

    # US-11 AC2, AC3: đi qua phía sau xe rồi về nhìn thẳng theo đường ngắn.
    for angle in (179, -179, -90, 0):
        source .set_look (angle, 0)
    assert source ._process .stdin .lines [1:] == [
        b"look 179.00 0.00\n", b"look 181.00 0.00\n",
        b"look 270.00 0.00\n", b"look 360.00 0.00\n",
    ]
    assert source .pan == 0
