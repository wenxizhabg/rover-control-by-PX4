"""Máy chủ điều khiển một xe PX4 đã khởi động, chạy bằng python -m rover.web.server."""

import argparse
import asyncio
import logging
from pathlib import Path
import time

from aiohttp import web

from rover .core .vehicle import DEFAULT_PROFILE, PROFILES
from rover .core .vehicle_model import VehicleModel
from rover .drivers .mavlink import MavlinkVehicleLink
from rover .web .controller import VehicleController

STATIC = Path (__file__) .with_name ("static")
TICK_S = 1 / 30


async def _control_loop (model: VehicleModel) -> None:
    """Vòng lái không chờ gửi dữ liệu tới trình duyệt."""
    while True:
        start = time .monotonic ()
        model .tick (start)
        await asyncio .sleep (max (0.0, TICK_S - (time .monotonic () - start)))


def make_app (model: VehicleModel) -> web .Application:
    app = web .Application ()
    controller = VehicleController (model)

    async def index (_request):
        page = STATIC / "index.html"
        if not page .is_file ():
            raise web .HTTPNotFound (text = "Chưa có giao diện điều khiển.")
        return web .FileResponse (page, headers = {"Cache-Control": "no-store"})

    async def control_vehicle ():
        try:
            await _control_loop (model)
        except Exception:
            logging .exception ("Vòng điều khiển đã dừng, đóng các kết nối lái")
            await controller .shutdown ()

    async def lifespan (_app):
        control = asyncio .create_task (control_vehicle ())
        try:
            yield
        finally:
            control .cancel ()
            await asyncio .gather (control, return_exceptions = True)
            model .close ()

    async def shutdown (_app):
        await controller .shutdown ()

    app .router .add_get ("/", index)
    if STATIC .is_dir ():
        app .router .add_static ("/static/", STATIC)
    app .router .add_get ("/ws", controller .serve)
    app .cleanup_ctx .append (lifespan)
    app .on_shutdown .append (shutdown)
    return app


def main () -> None:
    parser = argparse .ArgumentParser (description = "Điều khiển rover PX4 qua mạng nội bộ")
    parser .add_argument ("profile", nargs = "?", choices = PROFILES, default = DEFAULT_PROFILE)
    args = parser .parse_args ()
    model = VehicleModel ("Xe 1", MavlinkVehicleLink (), PROFILES [args .profile])
    web .run_app (make_app (model), host = "0.0.0.0", port = 8000, shutdown_timeout = 1.0)


if __name__ == "__main__":
    main ()
