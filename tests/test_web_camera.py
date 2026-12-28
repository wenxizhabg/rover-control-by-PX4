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

    def __init__ (self): self .fps, self .calls, self .at = 15, [], 0.0
    def set_fps (self, fps): return True
    async def start (self): self .calls .append ("start")
    async def stop (self): self .calls .append ("stop")

    async def next_frame (self, after):
        await asyncio .sleep (0.01)
        self .at += 1.0
        return self .at, b"jpeg %d" % self .at


class BrokenSource:
    """Nguồn hình lúc nào cũng báo lỗi."""

    fps = 15
    def __init__ (self, error): self ._error = error
    def set_fps (self, fps): raise self ._error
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
            await page .send_json ({"type": "drive", "epoch": model .epoch, "throttle": 0.5, "steer": 0.0})
            assert await until (lambda: link .sent_drive [-1] == (0.5, 0.0))

    asyncio .run (asyncio .wait_for (run (), 10))
