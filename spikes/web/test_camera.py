import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from camera import Camera, camera_for
from server import _control_loop


def test_vehicle_id_survives_slot_reuse ():
    camera = Camera (0)
    slots = {0: SimpleNamespace (vehicle = 7, leaving = False), 1: None}
    assert camera_for (slots, {0: camera}, 7) is camera
    slots [0] .vehicle = 8
    assert camera_for (slots, {0: camera}, 7) is None
    slots [0] .leaving = True
    assert camera_for (slots, {0: camera}, 8) is None


def test_slow_viewer_and_stalled_camera ():
    async def run ():
        camera = Camera (0)
        replies = asyncio .Queue ()
        slow = SimpleNamespace (send_bytes = AsyncMock (), receive_str = replies .get)
        fast = SimpleNamespace (send_bytes = AsyncMock (), receive_str = AsyncMock (return_value = "ok"))
        model = Mock ()
        control = asyncio .create_task (_control_loop (model))
        viewers = [asyncio .create_task (camera .stream (ws)) for ws in (slow, fast)]
        camera .publish (b"a")
        await asyncio .sleep (0)
        camera .publish (b"b")
        camera .publish (b"c")
        await asyncio .sleep (0.12)
        assert model .tick .call_count >= 2
        slow .send_bytes .assert_awaited_once_with (b"a")
        fast .send_bytes .assert_awaited_with (b"c")
        await replies .put ("ok")
        await asyncio .sleep (0)
        slow .send_bytes .assert_awaited_with (b"c")
        await replies .put ("ok")
        await camera .close ()
        await asyncio .wait_for (asyncio .gather (*viewers), 1)
        control .cancel ()
        await asyncio .gather (control, return_exceptions = True)

    asyncio .run (run ())
