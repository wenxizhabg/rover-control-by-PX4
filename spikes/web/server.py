"""Máy chủ web: nơi duy nhất tạo driver thật, Model, Controller và chạy vòng lặp 30 lần / giây.

Chạy ở thư mục gốc repo, liệt kê hồ sơ của từng xe theo thứ tự (xe N nghe cổng UDP 14540 + N):
    python spikes/web/server.py                        1 xe ackermann
    python spikes/web/server.py ackermann ackermann    2 xe
Lịch sử lái ghi vào MySQL (tạo database một lần: sudo mysql < spikes/web/schema.sql). Không có MySQL vẫn lái được.
"""

import argparse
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

from camera import VehicleCamera
from controller import FleetController
from history import HistoryWriter, VehicleHistory, settings
from link import WebVehicleLink
from model import VehicleModel
from rover .core .vehicle import DEFAULT_PROFILE, PROFILES

PORT = 8000
FIRST_UDP_PORT = 14540
TICK_S = 1 / 30


def lan_address () -> str:
    """Địa chỉ của máy trên mạng LAN (connect của UDP không gửi gói nào, chỉ để hệ điều hành chọn card mạng)."""
    with socket .socket (socket .AF_INET, socket .SOCK_DGRAM) as sock:
        try:
            sock .connect (("192.0.2.1", 9))
            return sock .getsockname () [0]
        except OSError:
            return "127.0.0.1"


async def _control_loop (models: list [VehicleModel]) -> None:
    """Vòng điều khiển 30 lần / giây. Không chờ mạng ở đây, để trang web chậm không làm chậm việc gửi lệnh cho xe."""
    while True:
        started = time .monotonic ()
        for model in models:
            model .tick (started)
        await asyncio .sleep (max (0.0, TICK_S - (time .monotonic () - started)))


async def _view_loop (controller: FleetController) -> None:
    """Gửi số liệu cho các trang web 15 lần / giây."""
    while True:
        await controller .broadcast ()
        await asyncio .sleep (1 / 15)


def make_app (models: list [VehicleModel], cameras: list [VehicleCamera] | None = None) -> web .Application:
    """Ghép Model, Controller, View thành ứng dụng web."""
    controller = FleetController (models, time .monotonic, cameras)
    app = web .Application ()

    async def index (_request):
        return web .FileResponse (HERE / "static" / "index.html", headers = {"Cache-Control": "no-store"})

    async def lifespan (_app):
        tasks = [asyncio .create_task (_control_loop (models)), asyncio .create_task (_view_loop (controller))]
        # Vòng lặp chết thì dừng cả máy chủ: PX4 hết nhận lệnh lái sẽ tự dừng xe, thay vì chạy tiếp mà không ai giám sát.
        for task in tasks:
            task .add_done_callback (_stop_on_error)
        yield
        for task in tasks:
            task .cancel ()
        for model in models:
            model .close ()

    app .router .add_get ("/", index)
    app .router .add_get ("/ws", controller .serve)
    app .router .add_get ("/camera", controller .serve_camera)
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
    parser = argparse .ArgumentParser (description = "Máy chủ web lái xe rover")
    parser .add_argument ("profiles", nargs = "*", metavar = "hồ_sơ", help = f"hồ sơ từng xe: {', ' .join (PROFILES)}")
    parser .add_argument ("--port", type = int, default = PORT, help = "cổng web")
    parser .add_argument ("--first", type = int, default = 0, help = "số instance PX4 của xe đầu tiên")
    parser .add_argument ("--no-db", action = "store_true", help = "không lưu lịch sử")
    args = parser .parse_args ()
    names = args .profiles or [DEFAULT_PROFILE]
    if any (name not in PROFILES for name in names):
        parser .error (f"hồ sơ xe phải là một trong: {', ' .join (PROFILES)}")

    os .environ .setdefault ("GZ_IP", "127.0.0.1")  # như sim.sh, để tìm thấy hình camera của Gazebo trên máy này
    writer = None if args .no_db else HistoryWriter (settings ())
    models, cameras = [], []
    for i, name in enumerate (names):
        udp = FIRST_UDP_PORT + args .first + i
        title = f"Xe {i + 1}"
        history = VehicleHistory (writer, title, name) if writer else None
        models .append (VehicleModel (title, WebVehicleLink (f"udpin:127.0.0.1:{udp}"), PROFILES [name], history))
        cameras .append (VehicleCamera (title, f"/camera/{args .first + i}"))
        print (f"Xe {i + 1}: {name}, UDP {udp}", flush = True)
    print (f"Mở trên điện thoại (chung Wi-Fi): http://{lan_address ()}:{args .port}", flush = True)
    web .run_app (make_app (models, cameras), host = "0.0.0.0", port = args .port, print = None, shutdown_timeout = 1.0)
    if writer:
        writer .close ()
    return 0


if __name__ == "__main__":
    sys .exit (main ())
