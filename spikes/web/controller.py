"""Controller (MVC): nhận tin WebSocket từ trang web, chuyển vào đúng Model; gửi số liệu của Model về trang web. Không chứa quy tắc an toàn (nằm ở model.py)."""

import asyncio
import json
import statistics

from aiohttp import WSMsgType, web

from model import VehicleModel


class Client:
    """Một trang web đang mở."""

    def __init__ (self, ws: web .WebSocketResponse, address: str) -> None:
        self .ws = ws
        self .address = address
        self .rtt: list [float] = []  # độ trễ khứ hồi trang web đo được (ms)


class VehicleController:
    """Nối các trang web với một Model. Mỗi lúc một người lái: ai bấm "Lái" trước thì được, rời trang thì nhả."""

    def __init__ (self, model: VehicleModel, clock) -> None:
        self .model = model
        self ._clock = clock
        self .clients: set [Client] = set ()

    async def serve (self, request: web .Request) -> web .WebSocketResponse:
        """Phục vụ một kết nối WebSocket tới khi đóng."""
        # Chỉ nhận kết nối từ chính trang này, để một trang web lạ mở trên điện thoại không lái được xe.
        origin = request .headers .get ("Origin", "")
        if origin and origin .split ("://") [-1] != request .host:
            raise web .HTTPForbidden ()
        ws = web .WebSocketResponse (heartbeat = 2.0, max_msg_size = 4096, timeout = 0.5)
        await ws .prepare (request)
        client = Client (ws, request .remote or "?")
        self .clients .add (client)
        try:
            async for msg in ws:
                if msg .type == WSMsgType .TEXT:
                    await self ._handle (client, msg .data)
        finally:
            self .clients .discard (client)
            self ._release (client)
            self ._report (client)
        return ws

    async def _handle (self, client: Client, text: str) -> None:
        try:
            data = json .loads (text)
        except (ValueError, RecursionError):
            return
        if not isinstance (data, dict):
            return
        now = self ._clock ()
        kind = data .get ("type")

        self .model .handle (client, data, now)
        if kind in ("ping", "drive"):
            rtt = data .get ("rtt")
            if type (rtt) in (float, int) and 0 <= rtt < 60000 and client is self .model .driver:
                client .rtt .append (rtt)
            await client .ws .send_json ({"type": "echo", "t": data .get ("t")})

    async def broadcast (self) -> None:
        """Gửi số liệu mới nhất cho mọi trang cùng lúc. Trang nào nghẽn quá 0,2 s thì bỏ lượt đó."""
        state = self .model .snapshot ()
        await asyncio .gather (*(self ._push (client, state) for client in list (self .clients)))

    async def _push (self, client: Client, state: dict) -> None:
        role = "driver" if client is self .model .driver else ("free" if self .model .driver is None else "viewer")
        try:
            await asyncio .wait_for (client .ws .send_json ({"type": "state", "role": role, **state}), 0.2)
        except (ConnectionError, asyncio .TimeoutError, RuntimeError):
            pass

    async def shutdown (self) -> None:
        """Tắt máy chủ: ga về 0 ngay, rồi đóng mọi trang (trang không trả lời thì chỉ chờ 0,5 s)."""
        if self .model .driver is not None:
            self ._release (self .model .driver)
        await asyncio .gather (*(client .ws .close () for client in list (self .clients)), return_exceptions = True)

    def _release (self, client):
        self .model .handle (client, {"type": "release"}, self ._clock ())

    def _report (self, client: Client) -> None:
        if len (client .rtt) >= 20:
            values = sorted (client .rtt)
            print (
                f"[độ trễ] {client .address}: {len (values)} mẫu, trung vị {statistics .median (values):.0f} ms,"
                f" p95 {values [int (len (values) * 0.95)]:.0f} ms, lớn nhất {values [-1]:.0f} ms",
                flush = True,
            )
