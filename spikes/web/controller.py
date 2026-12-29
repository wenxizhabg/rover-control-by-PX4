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
        self .name = ""
        self .model = None
        self .vehicle = None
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
        await self .dispatch (client, data)

    async def dispatch (self, client, data):
        await self .forward (client, data, self .model)

    async def forward (self, client, data, model):
        kind = data .get ("type")
        model .handle (client, data, self ._clock ())
        if kind in ("ping", "drive"):
            rtt = data .get ("rtt")
            if type (rtt) in (float, int) and 0 <= rtt < 60000 and client is model .driver:
                client .rtt .append (rtt)
            await client .ws .send_json ({"type": "echo", "t": data .get ("t")})

    async def broadcast (self) -> None:
        """Gửi số liệu mới nhất cho mọi trang cùng lúc. Trang nào nghẽn quá 0,2 s thì bỏ lượt đó."""
        state = self .model .snapshot ()
        await asyncio .gather (*(self ._push (client, state) for client in list (self .clients)))

    async def _push (self, client: Client, state: dict) -> None:
        role = "driver" if client is self .model .driver else ("free" if self .model .driver is None else "viewer")
        await self .send (client, {"type": "state", "role": role, **state})

    async def send (self, client, message):
        try:
            await asyncio .wait_for (client .ws .send_json (message), 0.2)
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


class FleetController (VehicleController):
    """Giữ chỗ ngay khi nhận yêu cầu để hai người không khởi tạo cùng một PX4."""

    def __init__ (self, backend, clock):
        super () .__init__ (None, clock)
        self .backend = backend
        self .slots = {}
        self .jobs = set ()
        self .serial = 0
        self .closing = False

    def _start (self, coro):
        task = asyncio .create_task (coro)
        self .jobs .add (task)
        task .add_done_callback (self .jobs .discard)

    async def dispatch (self, client, data):
        kind = data .get ("type")
        if self .closing:
            return
        if kind in ("exit", "release"):
            self ._release (client)
            return
        if client .model is not None:
            if kind in ("drive", "zero", "away", "arm", "disarm", "estop", "ping"):
                await self .forward (client, data, client .model)
            return
        if client .vehicle is not None or kind not in ("join", "create"):
            return
        name = data .get ("name")
        if not isinstance (name, str) or not name .strip ():
            return await self .send (client, dict (type = "error", text = "Nhập tên của bạn."))
        client .name = name .strip () [:32]
        if kind == "join":
            for model in self .slots .values ():
                if model and not model .leaving and model .vehicle == data .get ("vehicle"):
                    client .model = model
                    client .vehicle = model .vehicle
                    return
            return await self .send (client, dict (type = "error", text = "Xe đã rời sân."))
        slot = next ((i for i in range (4) if i not in self .slots), None)
        if slot is None:
            return await self .send (client, dict (type = "error", text = "Đã hết chỗ trên sân."))
        self .serial += 1
        client .vehicle = self .serial
        self .slots [slot] = None
        self ._start (self ._create (slot, client, self .serial))

    async def _create (self, slot, client, vehicle):
        try:
            model = await self .backend .spawn (slot)
        except Exception as exc:
            print (f"Không tạo được xe: {exc}", flush = True)
            del self .slots [slot]
            if client .vehicle == vehicle:
                client .vehicle = None
                await self .send (client, dict (type = "error", text = "Không tạo được xe. Kiểm tra Terminal."))
            return
        model .vehicle = vehicle
        model .owner = client .name
        self .slots [slot] = model
        model .handle (client, {"type": "take"}, self ._clock ())
        if self .closing or client not in self .clients or client .vehicle != vehicle:
            model .handle (client, {"type": "release"}, self ._clock ())
        else:
            client .model = model

    def _release (self, client):
        if client .model is not None:
            client .model .handle (client, {"type": "release"}, self ._clock ())
        client .model = client .vehicle = None

    def tick (self, now):
        for slot, model in list (self .slots .items ()):
            if model is None:
                continue
            model .tick (now)
            if model .driver is None:
                for client in self .clients:
                    if client .model is model:
                        self ._release (client)
                self .slots [slot] = None
                model .close ()
                self ._start (self ._remove (slot))

    async def _remove (self, slot):
        try:
            await self .backend .remove (slot)
        except Exception as exc:
            print (f"Giữ chỗ xe {slot + 1} vì chưa xóa được: {exc}", flush = True)
        else:
            del self .slots [slot]

    async def broadcast (self):
        vehicles = [dict (id = m .vehicle, name = m .name, driver = m .owner)
                    for m in self .slots .values () if m and not m .leaving]

        def message (c):
            m = c .model
            if m is None:
                return dict (type = "lobby", vehicles = vehicles, pending = c .vehicle is not None)
            role = "driver" if m .driver is c else "viewer"
            return dict (type = "state", role = role, driver = m .owner, id = m .vehicle, **m .snapshot ())

        await asyncio .gather (*(self .send (c, message (c)) for c in self .clients))

    async def shutdown (self):
        self .closing = True
        for c in self .clients:
            self ._release (c)
        await asyncio .gather (*(c .ws .close () for c in self .clients), return_exceptions = True)
        for _ in range (50):
            if not self .slots:
                break
            await asyncio .sleep (0.1)

    async def cleanup (self):
        await asyncio .gather (*self .jobs, return_exceptions = True)
        for slot, model in list (self .slots .items ()):
            if model:
                model .close ()
                await self ._remove (slot)
