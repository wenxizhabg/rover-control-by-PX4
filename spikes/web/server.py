"""Spike 1 – máy chủ web: nơi duy nhất tạo driver thật, Model, Controller và chạy vòng lặp 30 lần / giây.

Chạy ở thư mục gốc repo:  python spikes/web/server.py [ackermann | r1]
"""

import asyncio
import os
import pathlib
import socket
import sys
import time
import traceback

HERE = pathlib .Path (__file__) .resolve () .parent
sys .path .insert (0, str (HERE .parent .parent))  # để import được package rover

from aiohttp import web

from controller import VehicleController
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


def make_app (model: VehicleModel) -> web .Application:
    """Ghép Model, Controller, View thành ứng dụng web."""
    controller = VehicleController (model, time .monotonic)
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
        model .close ()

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
    if name not in PROFILES:
        print (f"Hồ sơ xe phải là một trong: {', '.join (PROFILES)}")
        return 2
    model = VehicleModel ("Xe 1", WebVehicleLink (), PROFILES [name])
    print (f"Mở trên điện thoại (chung Wi-Fi): http://{lan_address ()}:{PORT}", flush = True)
    web .run_app (make_app (model), host = "0.0.0.0", port = PORT, print = None, shutdown_timeout = 1.0)
    return 0


if __name__ == "__main__":
    sys .exit (main ())
