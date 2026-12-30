"""US-07a/T3 – kiểm tra WebSocket với Model thật và xe giả."""

import asyncio

import pytest
from aiohttp import WSServerHandshakeError
from aiohttp .test_utils import TestClient, TestServer

from fakes import FakeVehicleLink
from rover .core .model import Heartbeat, VehicleInfo
from rover .core .vehicle import PROFILES
from rover .core .vehicle_model import VehicleModel
from rover .web .controller import VehicleController
from rover .web .server import make_app


INFO = VehicleInfo (1, 1, "PX4", "GROUND_ROVER")


async def receive (ws, kind, **fields):
    async def match ():
        while True:
            data = await ws .receive_json ()
            if data ["type"] == kind and all (data .get (k) == v for k, v in fields .items ()):
                return data

    return await asyncio .wait_for (match (), 2)


def test_drive_and_disconnect ():
    """AC1, AC4–8 – chỉ người lái được điều khiển, mất WebSocket phải khóa xe."""
    async def run ():
        link = FakeVehicleLink ()
        link .push (Heartbeat (INFO, False))
        model = VehicleModel ("Xe 1", link, PROFILES ["ackermann"])
        async with TestClient (TestServer (make_app (model))) as client:
            ws = await client .ws_connect ("/ws")
            await receive (ws, "lobby")
            await ws .send_json (dict (type = "create", name = "An"))
            state = await receive (ws, "state", role = "driver", link = "CONNECTED")
            assert state ["driver"] == "An" and not state ["can_drive"]
            await ws .send_json (dict (type = "arm"))
            await ws .send_json (dict (type = "ping", t = 7))
            await receive (ws, "echo", t = 7)
            assert link .sent_arm == [True]
            link .push (Heartbeat (INFO, True))
            state = await receive (ws, "state", can_drive = True)
            epoch = state ["epoch"]
            await ws .send_json (dict (type = "drive", throttle = 0.6, steer = -0.2, epoch = epoch, t = 8))
            await receive (ws, "echo", t = 8)
            await receive (ws, "state", throttle = 0.6, steer = -0.2)
            viewer = await client .ws_connect ("/ws")
            await viewer .send_json (dict (type = "join", name = "An", vehicle = state ["id"]))
            await receive (viewer, "state", role = "viewer")
            await viewer .send_json (dict (type = "estop"))
            await viewer .send_json (dict (type = "ping", t = 9))
            await receive (viewer, "echo", t = 9)
            assert link .sent_arm == [True]
            await ws .send_json (dict (type = "zero", by = "blur"))
            state = await receive (ws, "state", throttle = 0, steer = 0, can_drive = True)
            assert state ["epoch"] != epoch
            await ws .send_json (dict (type = "keys", epoch = state ["epoch"], throttle = 1,
                                      steer = 1, brake = False, t = 10))
            await receive (ws, "echo", t = 10)
            await asyncio .sleep (0.09)
            assert link .sent_drive [-1] [0] > 0
            await ws .close ()
            await receive (viewer, "lobby")
            assert link .sent_arm [-1] is False and link .sent_drive [-1] == (0, 0)
        assert link .closed

    asyncio .run (run ())


def test_bad_input_and_exit ():
    """AC1, AC5–8 – từ chối nguồn khác, dữ liệu sai không làm hỏng kết nối."""
    async def run ():
        link = FakeVehicleLink ()
        link .push (Heartbeat (INFO, False))
        model = VehicleModel ("Xe 1", link, PROFILES ["ackermann"])
        async with TestClient (TestServer (make_app (model))) as client:
            with pytest .raises (WSServerHandshakeError) as exc:
                await client .ws_connect ("/ws", origin = "https://example.org")
            assert exc .value .status == 403
            ws = await client .ws_connect ("/ws")
            for text in ("{", "[]", '{"type": []}'):
                await ws .send_str (text)
            await ws .send_json (dict (type = "create", name = " "))
            await receive (ws, "error")
            await ws .send_json (dict (type = "create", name = "Bình"))
            await receive (ws, "state", link = "CONNECTED")
            await ws .send_json (dict (type = "exit"))
            await receive (ws, "lobby")
            assert model .leaving and link .sent_arm == [False]

    asyncio .run (run ())


def test_slow_view (monkeypatch):
    """AC7–8 – một View bị nghẽn không chặn vòng lái hoặc View khác."""
    async def run ():
        link = FakeVehicleLink ()
        link .push (Heartbeat (INFO, False))
        model = VehicleModel ("Xe 1", link, PROFILES ["ackermann"])
        blocked = asyncio .Event ()
        original = VehicleController .view_loop

        async def slow_first (controller, client):
            if not blocked .is_set ():
                blocked .set ()
                await asyncio .Event () .wait ()
            await original (controller, client)

        monkeypatch .setattr (VehicleController, "view_loop", slow_first)
        async with TestClient (TestServer (make_app (model))) as client:
            slow = await client .ws_connect ("/ws")
            await asyncio .wait_for (blocked .wait (), 1)
            ws = await client .ws_connect ("/ws")
            await receive (ws, "lobby")
            before = len (link .sent_drive)
            await asyncio .sleep (0.18)
            assert len (link .sent_drive) - before >= 3
            await slow .close ()

    asyncio .run (run ())


def test_failed_control_loop ():
    """AC7 – khi vòng lái dừng, đóng kết nối và ngừng nhận người lái mới."""
    async def run ():
        class BrokenLink (FakeVehicleLink):
            failed = False

            def poll (self):
                if self .failed:
                    raise OSError ("Mất kênh xe")
                return super () .poll ()

        link = BrokenLink ()
        model = VehicleModel ("Xe 1", link, PROFILES ["ackermann"])
        async with TestClient (TestServer (make_app (model))) as client:
            ws = await client .ws_connect ("/ws")
            await receive (ws, "lobby")
            link .failed = True
            await asyncio .sleep (0.15)
            with pytest .raises (WSServerHandshakeError) as exc:
                await client .ws_connect ("/ws")
            assert exc .value .status == 503
            await asyncio .wait_for (ws .receive (), 1)
            assert ws .closed

    asyncio .run (run ())


def test_fleet_lifecycle ():
    """US-07b/T2 – giữ vị trí tới khi khóa và có GPS mới."""
    from rover .core .model import GpsSpeed

    async def run ():
        links = []
        removed = []

        class Fleet:
            async def spawn (self, slot):
                links [slot] .push (Heartbeat (INFO, False))

            async def remove (self, slot):
                removed .append (slot)

        def factory (slot):
            link = FakeVehicleLink ()
            links .append (link)
            return VehicleModel (f"Xe {slot + 1}", link, PROFILES ["ackermann"])

        async with TestClient (TestServer (make_app (fleet = Fleet (), factory = factory))) as client:
            first = await client .ws_connect ("/ws")
            second = await client .ws_connect ("/ws")
            for ws in (first, second):
                await ws .send_json (dict (type = "create", name = "An"))
            a = await receive (first, "state", role = "driver")
            b = await receive (second, "state", role = "driver")
            assert a ["id"] != b ["id"]
            await first .close ()
            await asyncio .sleep (0.1)
            assert not removed
            links [0] .push (Heartbeat (INFO, False))
            links [0] .push (GpsSpeed (0))
            await asyncio .sleep (0.15)
            assert removed == [0]
            await receive (second, "state", id = b ["id"])

    asyncio .run (run ())


def test_disconnect_during_spawn ():
    """US-07b/T2 – rời khi đang tạo không giữ xe hoặc dùng lại id."""
    async def run ():
        started = asyncio .Event ()
        ready = asyncio .Event ()
        removed = asyncio .Event ()
        links = []

        class Fleet:
            async def spawn (self, slot):
                started .set ()
                await ready .wait ()
                links [-1] .push (Heartbeat (INFO, False))

            async def remove (self, slot):
                removed .set ()

        def factory (slot):
            link = FakeVehicleLink ()
            links .append (link)
            return VehicleModel ("Xe 1", link, PROFILES ["ackermann"])

        async with TestClient (TestServer (make_app (fleet = Fleet (), factory = factory))) as client:
            ws = await client .ws_connect ("/ws")
            await ws .send_json (dict (type = "create", name = "An"))
            await asyncio .wait_for (started .wait (), 1)
            await ws .close ()
            ready .set ()
            await asyncio .wait_for (removed .wait (), 1)
            assert links [0] .closed
            next_ws = await client .ws_connect ("/ws")
            await next_ws .send_json (dict (type = "create", name = "An"))
            assert (await receive (next_ws, "state")) ["id"] == 2

    asyncio .run (run ())


def test_history_routes ():
    """US-09/T3 – phân biệt phiên không tồn tại và lỗi kho dữ liệu."""
    async def run ():
        class Reader:
            async def sessions (self):
                return [{"id": "a"}]

            async def session (self, session_id):
                if session_id == "offline":
                    raise OSError ()
                return {"id": "a", "events": []} if session_id == "a" else None

        model = VehicleModel ("Xe 1", FakeVehicleLink (), PROFILES ["ackermann"])
        async with TestClient (TestServer (make_app (model, reader = Reader ()))) as client:
            assert await (await client .get ("/api/sessions")) .json () == {"sessions": [{"id": "a"}]}
            assert (await client .get ("/api/sessions/a")) .status == 200
            assert (await client .get ("/api/sessions/missing")) .status == 404
            assert (await client .get ("/api/sessions/offline")) .status == 503
            assert (await client .get ("/history")) .status == 200

    asyncio .run (run ())


def test_camera_look_is_scoped_to_driver_and_vehicle ():
    from rover .drivers .gazebo_camera import GazeboCamera
    from rover .web .controller import Client

    async def run ():
        models = [VehicleModel (name, FakeVehicleLink (), PROFILES ["ackermann"]) for name in ("A", "B")]
        first, second = models
        first .camera = GazeboCamera ("/camera/0", {})
        second .camera = GazeboCamera ("/camera/1", {})
        driver = Client (None)
        viewer = Client (None)
        first .take (driver, "An", 0)
        initial_controls = (first .throttle, first .steer, first .epoch)
        driver .model = viewer .model = first
        controller = VehicleController (first)

        async def look (client, pan, tilt):
            await controller .dispatch (client, dict (type = "camera_look", pan = pan, tilt = tilt))

        await look (viewer, 90, 15)
        assert first .snapshot () ["camera_pan"] == 0
        await look (driver, 179, 45)
        await look (driver, -179, -45)
        assert first .camera .look == (-179, -30)
        assert first .camera ._target == (181, -30)
        assert second .camera .look == (0, 0)
        assert (first .throttle, first .steer, first .epoch) == initial_controls
        for invalid in (True, "90", float ("nan"), 10 ** 400):
            await look (driver, invalid, 0)
            assert first .camera .look == (-179, -30)
        await look (driver, 0, 0)
        await look (driver, 0, 0)
        assert first .camera ._target == (360, 0)
        first .leave (driver, "Rời xe", 1)
        await look (driver, 90, 0)
        assert first .camera .look == (0, 0)

    asyncio .run (run ())


def test_world_overview_response ():
    from unittest.mock import AsyncMock, Mock
    from rover .drivers .gazebo_fleet import WorldOverview
    from rover .drivers .gazebo_fleet import WorldOverview

    async def run ():
        overview = AsyncMock (side_effect = [WorldOverview ("yard", (-34, -34, 34, 34), b"jpeg"), EOFError ()])
        fleet = Mock (overview = overview)
        async with TestClient (TestServer (make_app (fleet = fleet, factory = Mock ()))) as client:
            response = await client .get ("/api/map")
            assert await response .json () == {
                "world": "yard", "bounds": [-34, -34, 34, 34], "image": "data:image/jpeg;base64,anBlZw==",
            }
            assert response .headers ["Cache-Control"] == "no-store"
            unavailable = await client .get ("/api/map")
            assert unavailable .status == 503
            assert "error" in await unavailable .json ()

    asyncio .run (run ())
