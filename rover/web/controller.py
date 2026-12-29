"""Controller (MVC): nhận tin WebSocket từ trang web và chuyển vào đúng Model; gửi số liệu của Model về trang web. Không chứa quy tắc an toàn hay quyền lái (nằm ở rover/core/vehicle_model.py)."""

import asyncio
import json
import statistics

from aiohttp import WSMsgType, web

from rover .core .vehicle_model import VehicleModel
from rover .web .camera import VehicleCamera

NAME_LENGTH = 20


def check_origin (request: web .Request) -> None:
    """Chỉ nhận kết nối từ chính trang này, để một trang web lạ mở trên điện thoại không lái hay xem trộm được xe."""
    origin = request .headers .get ("Origin", "")
    if origin and origin .split ("://") [-1] != request .host:
        raise web .HTTPForbidden ()


class Client:
    """Một trang web đang mở."""

    def __init__ (self, ws: web .WebSocketResponse, address: str) -> None:
        self .ws = ws
        self .address = address
        self .name = ""                          # rỗng là chưa nhập tên
        self .model: VehicleModel | None = None  # xe đang chọn
        self .rtt: list [float] = []             # độ trễ khứ hồi trang web đo được (ms)


class FleetController:
    """Nối các trang web với các Model, mỗi xe một Model."""

    def __init__ (self, models: list [VehicleModel], clock, cameras: list [VehicleCamera] | None = None) -> None:
        self .models = models
        self .cameras = cameras or []  # cùng thứ tự với models; rỗng là không có camera
        self ._clock = clock
        self .clients: set [Client] = set ()

    async def serve (self, request: web .Request) -> web .WebSocketResponse:
        """Phục vụ một kết nối WebSocket tới khi đóng."""
        check_origin (request)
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
            self ._leave (client, "thoát hoặc rớt mạng")
            self ._report (client)
        return ws

    async def serve_camera (self, request: web .Request) -> web .WebSocketResponse:
        """Hình camera của một xe: /camera?vehicle=<số thứ tự>."""
        check_origin (request)
        index = request .query .get ("vehicle", "")
        if not index .isdecimal () or int (index) >= len (self .cameras):
            raise web .HTTPNotFound ()
        return await self .cameras [int (index)] .serve (request)

    async def _handle (self, client: Client, text: str) -> None:
        try:
            data = json .loads (text)
        except ValueError:
            return
        if not isinstance (data, dict):
            return
        now = self ._clock ()
        kind = data .get ("type")
        model = client .model

        if kind == "ping":
            # Đo độ trễ: trang nào cũng đo được, kể cả trang chỉ xem.
            await self ._echo (client, data)
        elif kind == "join":
            await self ._join (client, data)
        elif model is None:
            return
        elif kind == "exit":
            self ._leave (client, "rời xe")
            client .model = None
        elif kind == "take":
            model .take (client, client .name, now)
        elif kind == "release":
            model .leave (client, "nhả lái", now)
        elif kind in ("drive", "keys"):
            if kind == "drive":
                model .command (client, data .get ("epoch"), data .get ("throttle"), data .get ("steer"), now)
            else:
                model .drive_keys (client, data .get ("epoch"), data .get ("throttle"), data .get ("steer"), data .get ("brake"), now)
            if isinstance (data .get ("rtt"), (int, float)):
                client .rtt .append (float (data ["rtt"]))
            await self ._echo (client, data)
        elif kind == "route":
            model.route_action(client, data.get("epoch"), data.get("action"), data.get("point"), now)
        elif kind == "zero":
            model .zero (client, now, by_button = data .get ("by") != "blur")
        elif kind == "away":
            model .away (client, str (data .get ("reason", "rời trang")) [:60], now)
        elif kind in ("arm", "disarm"):
            model .request_arm (client, kind == "arm", now)
        elif kind == "camera_fps":
            if model .driver is client and not model .leaving and self .cameras:
                self .cameras [self .models .index (model)] .set_fps (data .get ("fps"))
        elif kind == "camera_look":
            if model .driver is client and not model .leaving and self .cameras:
                self .cameras [self .models .index (model)] .set_look (data .get ("pan"), data .get ("tilt"))
        elif kind == "estop":
            model .emergency_stop (client, now)

    async def _join (self, client: Client, data: dict) -> None:
        """Nhập tên và chọn xe. Tên đang có người dùng thì từ chối, để nhật ký biết ai là ai."""
        name = " " .join (str (data .get ("name", "")) .split ()) [:NAME_LENGTH]
        index = data .get ("vehicle")
        error = None
        if not name:
            error = "Hãy nhập tên"
        elif not isinstance (index, int) or isinstance (index, bool) or not 0 <= index < len (self .models):
            error = "Xe không tồn tại"
        elif any (other is not client and other .name .casefold () == name .casefold () for other in self .clients):
            error = f"Tên \"{name}\" đang có người dùng"
        if error:
            await client .ws .send_json ({"type": "error", "text": error})
            return
        if client .model is not self .models [index]:
            self ._leave (client, "đổi xe")
        client .name, client .model = name, self .models [index]

    async def _echo (self, client: Client, data: dict) -> None:
        await client .ws .send_json ({"type": "echo", "t": data .get ("t")})

    async def broadcast (self) -> None:
        """Gửi số liệu mới nhất cho mọi trang cùng lúc: chưa chọn xe thì nhận danh sách xe, đã chọn thì nhận số liệu xe đó."""
        states = {model: model .snapshot () for model in self .models}
        lobby = {"type": "lobby", "vehicles": [
            {"id": i, "viewers": sum (c .model is model for c in self .clients), **{k: states [model] [k] for k in ("vehicle", "link", "armed", "driver", "stopping")}}
            for i, model in enumerate (self .models)
        ]}
        await asyncio .gather (*(self ._push (c, lobby if c .model is None else self ._state (c, states)) for c in list (self .clients)))

    def _state (self, client: Client, states: dict) -> dict:
        model = client .model
        if model .driver is client and not model .leaving:
            role = "driver"
        else:
            role = "free" if model .driver is None else "viewer"
        index = self .models .index (model)
        if self .cameras:
            fps = self .cameras [index] .fps
            pan, tilt = self .cameras [index] .look
        else:
            fps = pan = tilt = None
        return {"type": "state", "id": index, "role": role, "camera_fps": fps, "camera_pan": pan, "camera_tilt": tilt, **states [model]}

    async def _push (self, client: Client, data: dict) -> None:
        """Trang nào nghẽn quá 0,2 s thì bỏ lượt đó."""
        try:
            await asyncio .wait_for (client .ws .send_json (data), 0.2)
        except (ConnectionError, asyncio .TimeoutError, RuntimeError):
            pass

    async def shutdown (self) -> None:
        """Tắt máy chủ: khóa các xe ngay, rồi đóng mọi trang (trang không trả lời thì chỉ chờ 0,5 s)."""
        for model in self .models:
            if model .driver is None:
                model .lock ("tắt máy chủ", self ._clock ())
            else:
                model .leave (model .driver, "tắt máy chủ", self ._clock ())  # để lịch sử ghi đúng lý do kết thúc
        for camera in self .cameras:
            await camera .stop ()
        await asyncio .gather (*(client .ws .close () for client in list (self .clients)), return_exceptions = True)

    def _leave (self, client: Client, reason: str) -> None:
        if client .model is not None:
            client .model .leave (client, reason, self ._clock ())

    def _report (self, client: Client) -> None:
        if len (client .rtt) >= 20:
            values = sorted (client .rtt)
            print (
                f"[độ trễ] {client .name} ({client .address}): {len (values)} mẫu, trung vị {statistics .median (values):.0f} ms,"
                f" p95 {values [int (len (values) * 0.95)]:.0f} ms, lớn nhất {values [-1]:.0f} ms",
                flush = True,
            )
