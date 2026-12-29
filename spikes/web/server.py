"""Spike 1 – máy chủ web: nơi duy nhất tạo driver thật, Model, Controller và chạy vòng lặp 30 lần / giây.

Chạy ở thư mục gốc repo:  python spikes/web/server.py [ackermann | r1]
"""

import asyncio
import os
import signal
import tempfile
import pathlib
import socket
import sys
import time
import traceback

HERE = pathlib .Path (__file__) .resolve () .parent
sys .path .insert (0, str (HERE .parent .parent))  # để import được package rover

from aiohttp import web

from camera import Camera, camera_for
from controller import FleetController, VehicleController
from history import HistoryWriter, VehicleHistory, settings
from model import VehicleModel, GpsSpeed
from rover .core .vehicle import DEFAULT_PROFILE, PROFILES
from rover .drivers .mavlink import MavlinkVehicleLink

PORT = 8000
TICK_S = 1 / 30


class WebVehicleLink (MavlinkVehicleLink):
    """Dùng tốc độ GPS vì vận tốc ước lượng sai khi phanh gấp."""

    _last_gps = None

    def poll (self):
        events = super () .poll ()
        gps = self .conn .messages .get ("GPS_RAW_INT")
        if gps is not None and gps is not self ._last_gps:
            self ._last_gps = gps
            speed = gps .vel / 100 if gps .fix_type >= 3 and gps .vel != 65535 else None
            events .append (GpsSpeed (speed))
        return events


class GazeboFleet:
    """Chỉ quản lý các tiến trình do phiên thử này tạo ra."""

    def __init__ (self):
        self .build = pathlib .Path (os .environ ["PX4_DIR"]) / "build/px4_sitl_default"
        self .processes = {}
        self .cameras = {}
        self .writer = HistoryWriter (settings ())

    async def spawn (self, slot):
        link = WebVehicleLink (f"udpin:127.0.0.1:{14540 + slot}")
        # Trên City, hai hàng sát tim đường tránh dãy cửa hàng phía bắc.
        x, y = (0, slot * 4)
        if os .environ ["PX4_GZ_WORLD"] == "city":
            x, y = -4 * (slot // 2), (slot % 2) * -2
        env = dict (os .environ, PX4_SIM_MODEL = "gz_rover_ackermann", PX4_SYS_AUTOSTART = "51000",
                    PX4_GZ_STANDALONE = "1", PX4_GZ_NO_FOLLOW = "1", PX4_GZ_MODEL_POSE = f"{x},{y},0.2")
        try:
            if slot < int (os .getenv ("CAMERAS", "2")):
                camera = Camera (slot)
                name = f"rover_ackermann_{slot}"
                if await camera .spawn (name, x, y):
                    env ["PX4_GZ_MODEL_NAME"] = name
                    self .cameras [slot] = camera
                    camera .task = asyncio .create_task (camera .read ())
            with tempfile .NamedTemporaryFile (prefix = f"rover-{slot}-", suffix = ".log", delete = False) as log:
                print (f"Xe {slot + 1}: {log .name}", flush = True)
                proc = await asyncio .create_subprocess_exec (
                    "./bin/px4", "-i", str (slot), "-d", cwd = self .build, env = env,
                    stdout = log, stderr = asyncio .subprocess .STDOUT, start_new_session = True)
            self .processes [slot] = proc
            model = VehicleModel (f"Xe {slot + 1}", link, PROFILES ["ackermann"])
            model .history = VehicleHistory (self .writer, model .name, "ackermann")
            for _ in range (300):
                if proc .returncode is not None:
                    raise RuntimeError ("PX4 đã thoát")
                model .tick (time .monotonic ())
                if model .snapshot () ["armed"] is not None:
                    return model
                await asyncio .sleep (0.1)
            raise TimeoutError ("Thiếu HEARTBEAT từ PX4")
        except Exception:
            link .close ()
            if slot in self .processes or slot in self .cameras:
                await self .remove (slot)
            raise

    async def remove (self, slot):
        camera = self .cameras .pop (slot, None)
        if camera:
            await camera .close ()
        proc = self .processes .get (slot)
        if proc and proc .returncode is None:
            os .killpg (proc .pid, signal .SIGTERM)
            try:
                await asyncio .wait_for (proc .wait (), 3)
            except asyncio .TimeoutError:
                os .killpg (proc .pid, signal .SIGKILL)
                await proc .wait ()
        result = await asyncio .create_subprocess_exec (
            "gz", "service", "-s", f"/world/{os .environ ['PX4_GZ_WORLD']}/remove", "--reqtype", "gz.msgs.Entity",
            "--reptype", "gz.msgs.Boolean", "--timeout", "3000", "--req",
            f'name: "rover_ackermann_{slot}", type: MODEL', stdout = asyncio .subprocess .PIPE)
        output, _ = await result .communicate ()
        if result .returncode or b"data: true" not in output:
            raise RuntimeError ("Gazebo chưa xác nhận xóa xe")
        self .processes .pop (slot, None)
        print (f"Đã hủy xe {slot + 1}", flush = True)


def lan_address () -> str:
    """Địa chỉ của máy trên mạng LAN (connect của UDP không gửi gói nào, chỉ để hệ điều hành chọn card mạng)."""
    with socket .socket (socket .AF_INET, socket .SOCK_DGRAM) as sock:
        try:
            sock .connect (("192.0.2.1", 9))
            return sock .getsockname () [0]
        except OSError:
            return "127.0.0.1"


async def _control_loop (model: VehicleModel) -> None:
    """Vòng điều khiển 30 lần / giây. Không chờ mạng ở đây, để trang web chậm không làm chậm việc gửi lệnh cho xe."""
    while True:
        started = time .monotonic ()
        model .tick (started)
        await asyncio .sleep (max (0.0, TICK_S - (time .monotonic () - started)))


async def _view_loop (controller: VehicleController) -> None:
    """Gửi số liệu cho các trang web 15 lần / giây."""
    while True:
        await controller .broadcast ()
        await asyncio .sleep (1 / 15)


def make_app (model = None, *, backend = None) -> web .Application:
    """Ghép Model, Controller, View thành ứng dụng web."""
    if backend is None:
        controller = VehicleController (model, time .monotonic)
    else:
        controller = FleetController (backend, time .monotonic)
        model = controller
    app = web .Application ()

    async def index (_request):
        return web .FileResponse (HERE / "static" / "index.html", headers = {"Cache-Control": "no-store"})

    async def lifespan (_app):
        tasks = [asyncio .create_task (_control_loop (model)), asyncio .create_task (_view_loop (controller))]
        # Vòng lặp chết thì dừng cả máy chủ: PX4 hết nhận lệnh lái sẽ tự dừng xe, thay vì chạy tiếp mà không ai giám sát.
        for task in tasks:
            task .add_done_callback (_stop_on_error)
        yield
        for task in tasks:
            task .cancel ()
        await asyncio .gather (*tasks, return_exceptions = True)
        if backend is None:
            model .close ()
        else:
            await controller .cleanup ()
            if isinstance (backend, GazeboFleet):
                await asyncio .to_thread (backend .writer .close)

    async def camera_feed (request):
        vehicle = request .query .get ("vehicle", "")
        if not vehicle .isdecimal ():
            raise web .HTTPBadRequest ()
        camera = camera_for (controller .slots, backend .cameras, int (vehicle))
        if not camera:
            raise web .HTTPNotFound ()
        ws = web .WebSocketResponse (receive_timeout = 5)
        await ws .prepare (request)
        try:
            await camera .stream (ws)
        except (TypeError, ConnectionError, asyncio .TimeoutError):
            pass
        return ws

    if isinstance (backend, GazeboFleet):
        app .router .add_get ("/camera", camera_feed)
    app .router .add_get ("/", index)
    app .router .add_get ("/ws", controller .serve)
    app .cleanup_ctx .append (lifespan)

    async def on_shutdown (_app):
        await controller .shutdown ()

    app .on_shutdown .append (on_shutdown)
    return app


def _stop_on_error (task: asyncio .Task) -> None:
    if not task .cancelled () and task .exception ():
        traceback .print_exception (task .exception ())
        os ._exit (1)


def main () -> int:
    name = sys .argv [1] if len (sys .argv) > 1 else DEFAULT_PROFILE
    if name == "--fleet":
        if not os .environ .get ("GZ_PARTITION", "") .endswith ("_spike2"):
            print ("Dùng spikes/web/sim.sh để tạo sân riêng.")
            return 2
        app = make_app (backend = GazeboFleet ())
    elif name not in PROFILES:
        print (f"Hồ sơ xe phải là một trong: {', '.join (PROFILES)}")
        return 2
    else:
        app = make_app (VehicleModel ("Xe 1", WebVehicleLink (), PROFILES [name]))
    print (f"Mở trên điện thoại (chung Wi-Fi): http://{lan_address ()}:{PORT}", flush = True)
    web .run_app (app, host = "0.0.0.0", port = PORT, print = None, shutdown_timeout = 1.0)
    return 0


if __name__ == "__main__":
    sys .exit (main ())
