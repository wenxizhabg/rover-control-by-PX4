"""Controller chuyển thao tác WebSocket đến Model của xe đang chọn."""

import asyncio
import json
import logging
import time

from aiohttp import WSMsgType, web

from rover .core .vehicle_model import VehicleModel
from rover .hal import CameraAim


class Client:
    """Dùng chính kết nối để phân biệt hai người trùng tên."""

    def __init__ (self, ws: web .WebSocketResponse):
        self .ws = ws
        self .model: VehicleModel | None = None


class VehicleController:
    def __init__ (self, model: VehicleModel):
        self .model = model
        self .clients: set [Client] = set ()
        self .vehicle_id = 0
        self .closing = False

    async def serve (self, request: web .Request) -> web .WebSocketResponse:
        if self .closing:
            raise web .HTTPServiceUnavailable ()
        origin = request .headers .get ("Origin")
        if origin and origin != f"{request .scheme}://{request .host}":
            raise web .HTTPForbidden ()
        ws = web .WebSocketResponse (heartbeat = 2, max_msg_size = 4096, timeout = 0.5)
        await ws .prepare (request)
        if self .closing:
            await ws .close ()
            return ws
        client = Client (ws)
        self .clients .add (client)
        view = asyncio .create_task (self .view_loop (client))
        try:
            async for msg in ws:
                if self .closing:
                    break
                if msg .type != WSMsgType .TEXT:
                    continue
                try:
                    data = json .loads (msg .data)
                except (ValueError, RecursionError):
                    continue
                if isinstance (data, dict) and isinstance (data .get ("type"), str):
                    await self .dispatch (client, data)
        finally:
            self .release (client, "Mất kết nối")
            self .clients .discard (client)
            view .cancel ()
            await asyncio .gather (view, return_exceptions = True)
        return ws

    def release (self, client: Client, reason: str) -> None:
        if client .model is not None:
            model = client .model
            model .leave (client, reason, time .monotonic ())
            client .model = None
            if model .leaving:
                for other in self .clients:
                    if other .model is model:
                        other .model = None

    async def dispatch (self, client: Client, data: dict) -> None:
        kind = data ["type"]
        now = time .monotonic ()
        model = client .model
        if kind == "exit":
            self .release (client, "Rời xe")
        elif model is None and kind in ("create", "join"):
            name = data .get ("name")
            if not isinstance (name, str) or not name .strip ():
                await client .ws .send_json (dict (type = "error", text = "Nhập tên của bạn."))
                return
            # Chế độ một xe dùng liên kết PX4 đã mở sẵn.
            if kind == "create" and self .model .take (client, name .strip () [:32], now):
                self .vehicle_id += 1
                client .model = self .model
            elif (kind == "join" and type (data .get ("vehicle")) is int
                  and data ["vehicle"] == self .vehicle_id and self .model .driver is not None
                  and not self .model .leaving):
                client .model = self .model
            else:
                await client .ws .send_json (dict (type = "error", text = "Xe không sẵn sàng."))
        elif model is not None:
            if kind in ("arm", "disarm"):
                model .request_arm (client, kind == "arm", now)
            elif kind == "drive":
                model .command (client, data .get ("epoch"), data .get ("throttle"), data .get ("steer"), now)
            elif kind == "keys":
                model .drive_keys (client, data .get ("epoch"), data .get ("throttle"),
                                   data .get ("steer"), data .get ("brake"), now)
            elif kind == "zero":
                model .zero (client, now, by_button = data .get ("by") != "blur")
            elif kind == "away":
                model .away (client, "Trang bị ẩn", now)
            elif kind == "estop":
                model .emergency_stop (client, now)
            elif kind == "camera_look":
                model .camera_look (client, data .get ("pan"), data .get ("tilt"))
            elif kind == "route_edit":
                if not model .edit_route (client, data .get ("epoch"), data .get ("action"), data .get ("point")):
                    await client .ws .send_json (dict (type = "error", text = "Không cập nhật được lộ trình."))
            elif kind == "route_start":
                model .start_route (client, data .get ("epoch"), now, map_ready = self .map_ready ())
            elif kind == "route_cancel":
                model .cancel_route (client, data .get ("epoch"))
        if kind in ("ping", "drive", "keys"):
            await client .ws .send_json (dict (type = "echo", t = data .get ("t")))

    def map_ready (self) -> bool:
        return False

    def message (self, client: Client) -> dict:
        model = client .model
        if model is None:
            vehicles = []
            if self .model .driver is not None and not self .model .leaving:
                vehicles .append (dict (id = self .vehicle_id, name = self .model .name,
                                       driver = self .model .driver_name))
            return dict (type = "lobby", vehicles = vehicles, pending = False)
        role = "driver" if model .driver is client else "viewer"
        return dict (type = "state", id = self .vehicle_id, role = role, **model .snapshot ())

    async def view_loop (self, client: Client) -> None:
        """Mỗi trang tự nhận trạng thái mới nhất để trang chậm không giữ các trang khác."""
        try:
            while not self .closing:
                await client .ws .send_json (self .message (client))
                await asyncio .sleep (1 / 15)
        except ConnectionError:
            await client .ws .close ()

    async def shutdown (self) -> None:
        self .closing = True
        for client in self .clients:
            self .release (client, "Máy chủ dừng")
        await asyncio .gather (*(c .ws .close () for c in self .clients), return_exceptions = True)


class FleetController (VehicleController):
    """Cấp vị trí riêng cho từng xe và giữ vị trí tới khi hủy xong."""

    def map_ready (self) -> bool:
        ready = getattr (self .fleet, "overview_ready", None)
        return ready is not None and ready () is True

    def __init__ (self, fleet, factory, on_session = None):
        super () .__init__ (None)
        self .fleet = fleet
        self ._heading = getattr (type (fleet), "heading", None)
        self .factory = factory
        self .on_session = on_session
        self .slots = {}
        self .pending = {}
        self .jobs = set ()

    def _start (self, work):
        job = asyncio .create_task (work)
        self .jobs .add (job)
        job .add_done_callback (self .jobs .discard)

    def release (self, client, reason):
        self .pending .pop (client, None)
        super () .release (client, reason)

    async def dispatch (self, client, data):
        kind = data ["type"]
        if client .model is not None or kind not in ("create", "join"):
            await super () .dispatch (client, data)
            return
        if client in self .pending:
            return
        name = data .get ("name")
        if not isinstance (name, str) or not name .strip ():
            await client .ws .send_json (dict (type = "error", text = "Nhập tên của bạn."))
            return
        if kind == "join":
            for vehicle, model in self .slots .values ():
                if (model is not None and not model .leaving and model .driver is not None
                        and type (data .get ("vehicle")) is int and data ["vehicle"] == vehicle):
                    client .model = model
                    return
        else:
            slot = next ((i for i in range (4) if i not in self .slots), None)
            if slot is not None:
                self .vehicle_id += 1
                vehicle = self .vehicle_id
                self .slots [slot] = (vehicle, None)
                self .pending [client] = vehicle
                self ._start (self ._create (slot, vehicle, client, name .strip () [:32]))
                return
        await client .ws .send_json (dict (type = "error", text = "Xe không sẵn sàng hoặc sân đã đầy."))

    async def _create (self, slot, vehicle, client, name):
        model = None
        spawned = False
        try:
            model = self .factory (slot)
            await self .fleet .spawn (slot)
            spawned = True
            if hasattr (self .fleet, "camera"):
                source = self .fleet .camera (slot)
                if isinstance (source, CameraAim):
                    model .camera = source
            deadline = time .monotonic () + 30
            while time .monotonic () < deadline:
                if self .closing or self .pending .get (client) != vehicle:
                    break
                now = time .monotonic ()
                model .tick (now)
                if model .snapshot () ["armed"] is False:
                    model .take (client, name, now)
                    self .slots [slot] = (vehicle, model)
                    client .model = model
                    if self .on_session is not None:
                        self ._start (self .on_session (model))
                    return
                await asyncio .sleep (0.1)
            else:
                raise TimeoutError ("Chưa nhận HEARTBEAT xác nhận xe đã khóa")
        except Exception:
            if self .pending .get (client) == vehicle and not client .ws .closed:
                try:
                    await asyncio .wait_for (client .ws .send_json (
                        dict (type = "error", text = "Không tạo được xe.")), 0.2)
                except (ConnectionError, asyncio .TimeoutError):
                    pass
        finally:
            if self .pending .get (client) == vehicle:
                del self .pending [client]
            if self .slots [slot] [1] is None:
                if model is not None:
                    model .close ()
                if spawned:
                    await self ._remove (slot)
                else:
                    del self .slots [slot]

    async def _remove (self, slot):
        try:
            await self .fleet .remove (slot)
        except Exception:
            # Giữ chỗ nếu Gazebo chưa xác nhận hủy.
            logging .exception ("Không hủy được xe ở vị trí %s", slot)
        else:
            del self .slots [slot]

    def tick (self, now):
        for slot, (vehicle, model) in list (self .slots .items ()):
            if model is None:
                continue
            if self ._heading is not None:
                model .sim_heading = self ._heading (self .fleet, slot, now)
            model .tick (now)
            if model .driver is None:
                model .close ()
                self .slots [slot] = (vehicle, None)
                self ._start (self ._remove (slot))

    def message (self, client):
        vehicles = []
        for vehicle, model in self .slots .values ():
            if model is None or model .leaving:
                continue
            if model is client .model:
                role = "driver" if model .driver is client else "viewer"
                return dict (type = "state", id = vehicle, role = role, **model .snapshot ())
            vehicles .append (dict (id = vehicle, name = model .name, driver = model .driver_name))
        return dict (type = "lobby", vehicles = vehicles, pending = client in self .pending)

    async def cleanup (self):
        await asyncio .gather (*self .jobs)
        for slot, (_, model) in list (self .slots .items ()):
            if model is not None:
                model .close ()
            await self ._remove (slot)
