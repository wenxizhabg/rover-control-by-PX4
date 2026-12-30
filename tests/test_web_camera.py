"""US-08/T2 – luồng JPEG độc lập và chờ xác nhận riêng từng View."""

import asyncio
from unittest.mock import AsyncMock, Mock

from rover .web .camera import stream_frames


def test_stream_waits_for_ack ():
    async def run ():
        ack = asyncio .Event ()
        sent = asyncio .Event ()

        async def receive ():
            await ack .wait ()
            return "ok"

        async def send (frame):
            sent .set ()

        source = Mock (next_frame = AsyncMock (side_effect = [(1, b"a"), (2, b"b"), EOFError ()]))
        ws = Mock (receive_str = receive, send_bytes = AsyncMock (side_effect = send))
        task = asyncio .create_task (stream_frames (source, ws))
        await asyncio .wait_for (sent .wait (), 1)
        assert source .next_frame .await_count == 1
        ack .set ()
        await asyncio .wait_for (task, 1)
        assert ws .send_bytes .await_count == 2

    asyncio .run (run ())
