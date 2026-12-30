"""WebSocket JPEG với xác nhận riêng mỗi trình duyệt."""

import asyncio

from aiohttp import web


async def stream_frames (source, ws):
    after = 0.0
    try:
        while True:
            after, jpeg = await asyncio .wait_for (source .next_frame (after), 5)
            await asyncio .wait_for (ws .send_bytes (jpeg), 5)
            if await asyncio .wait_for (ws .receive_str (), 5) != "ok":
                return
    except (EOFError, ConnectionError, TypeError, asyncio .TimeoutError):
        return


def add_camera_route (app, controller, fleet):
    async def camera (request):
        origin = request .headers .get ("Origin")
        if origin and origin != f"{request .scheme}://{request .host}":
            raise web .HTTPForbidden ()
        vehicle = request .query .get ("vehicle", "")
        for slot, (identity, model) in controller .slots .items ():
            if str (identity) == vehicle and model is not None and not model .leaving:
                source = fleet .camera (slot)
                if source is not None:
                    ws = web .WebSocketResponse (max_msg_size = 32)
                    await ws .prepare (request)
                    await stream_frames (source, ws)
                    return ws
                break
        raise web .HTTPNotFound ()

    app .router .add_get ("/camera", camera)
