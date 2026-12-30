"""S06/INTEGRATE – ghép driver, hai kết nối, luồng ảnh và lịch sử cùng một phiên."""

import asyncio
from unittest.mock import AsyncMock, Mock

from aiohttp .test_utils import TestClient, TestServer

from fakes import FakeVehicleLink
from rover .core .model import GpsSpeed, Heartbeat, VehicleInfo
from rover .web import server


async def receive (ws, kind):
    async def match ():
        async for message in ws:
            data = message .json ()
            if data ["type"] == kind:
                return data
            assert data ["type"] != "error", data
        raise AssertionError ("WebSocket đóng trước khi nhận " + kind)

    return await asyncio .wait_for (match (), 2)


def test_integrated_session (monkeypatch):
    info = VehicleInfo (1, 1, "PX4", "GROUND_ROVER")
    link = FakeVehicleLink ()
    link .push (Heartbeat (info, False))
    fleet = Mock (spawn = AsyncMock (), remove = AsyncMock ())
    fleet .camera .return_value .next_frame = AsyncMock (return_value = (1, b"jpeg"))
    writer = Mock (dropped = 0)
    reader = Mock (sessions = AsyncMock (return_value = []))
    monkeypatch .setattr (server, "MavlinkVehicleLink", lambda url: link)
    monkeypatch .setattr (server, "GazeboFleet", lambda profile: fleet)
    monkeypatch .setattr (server, "HistoryWriter", lambda config: writer)
    monkeypatch .setattr (server, "HistoryReader", lambda config: reader)

    async def run ():
        app = server .build_app ("ackermann", use_fleet = True, use_db = True)
        async with TestClient (TestServer (app)) as client:
            assert (await client .get ("/")) .status == 200
            driver = await client .ws_connect ("/ws")
            viewer = await client .ws_connect ("/ws")
            await driver .send_json (dict (type = "create", name = "A" * 32))
            state = await receive (driver, "state")
            assert state ["role"] == "driver"
            vehicle = state ["id"]
            await viewer .send_json (dict (type = "join", name = "A" * 32, vehicle = vehicle))
            assert (await receive (viewer, "state")) ["role"] == "viewer"
            camera = await client .ws_connect (f"/camera?vehicle={vehicle}")
            assert await camera .receive_bytes (timeout = 1) == b"jpeg"
            await camera .send_str ("ok")
            await camera .close ()
            await driver .send_json (dict (type = "exit"))
            await receive (viewer, "lobby")
            link .push (Heartbeat (info, False))
            link .push (GpsSpeed (0))
            for _ in range (20):
                if fleet .remove .await_count:
                    break
                await asyncio .sleep (0.03)
            fleet .remove .assert_awaited_once_with (0)
            sessions = [call .args for call in writer .put .call_args_list if call .args [0] in ("start", "end")]
            assert [item [0] for item in sessions] == ["start", "end"]
            assert sessions [0] [2] == sessions [1] [2]
            assert sessions [0] [3] == "A" * 32
            reader .sessions .return_value = [{"id": sessions [0] [2]}]
            response = await client .get ("/api/sessions")
            assert (await response .json ()) ["sessions"] == reader .sessions .return_value
        writer .close .assert_called_once ()

    asyncio .run (run ())
