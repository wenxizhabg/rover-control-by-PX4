"""Máy chủ điều khiển một xe PX4 đã khởi động, chạy bằng python -m rover.web.server."""

import argparse
import asyncio
import logging
import os
from pathlib import Path
import time

from aiohttp import web

from rover .drivers .gazebo_fleet import GazeboFleet
from rover .core .vehicle import DEFAULT_PROFILE, PROFILES
from rover .core .vehicle_model import VehicleModel
from rover .drivers .mavlink import MavlinkVehicleLink
from rover .drivers .mysql_history import HistoryReader, HistoryWriter, VehicleHistory, settings
from rover .web .camera import add_camera_route
from rover .web .history import add_history_routes
from rover .web .controller import FleetController, VehicleController

STATIC = Path (__file__) .with_name ("static")
TICK_S = 1 / 30


async def _control_loop (model: VehicleModel) -> None:
    """Vòng lái không chờ gửi dữ liệu tới trình duyệt."""
    while True:
        start = time .monotonic ()
        model .tick (start)
        await asyncio .sleep (max (0.0, TICK_S - (time .monotonic () - start)))


def make_app (model: VehicleModel | None = None, *, fleet = None, factory = None, reader = None, writer = None) -> web .Application:
    app = web .Application ()
    controller = VehicleController (model) if fleet is None else FleetController (fleet, factory)

    async def index (_request):
        page = STATIC / "index.html"
        if not page .is_file ():
            raise web .HTTPNotFound (text = "Chưa có giao diện điều khiển.")
        return web .FileResponse (page, headers = {"Cache-Control": "no-store"})

    async def control_vehicle ():
        try:
            await _control_loop (model if fleet is None else controller)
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
            if fleet is None:
                model .close ()
            else:
                await controller .cleanup ()
            if writer is not None:
                await asyncio .to_thread (writer .close)

    async def shutdown (_app):
        await controller .shutdown ()

    app .router .add_get ("/", index)
    if STATIC .is_dir ():
        app .router .add_static ("/static/", STATIC)
    app .router .add_get ("/ws", controller .serve)
    add_history_routes (app, reader, writer)
    if fleet is not None and hasattr (fleet, "camera"):
        add_camera_route (app, controller, fleet)
    app .cleanup_ctx .append (lifespan)
    app .on_shutdown .append (shutdown)
    return app


def main () -> None:
    parser = argparse .ArgumentParser (description = "Điều khiển rover PX4 qua mạng nội bộ")
    parser .add_argument ("profile", nargs = "?", choices = PROFILES, default = DEFAULT_PROFILE)
    parser .add_argument ("--no-db", action = "store_true", help = "Tắt ghi lịch sử")
    args = parser .parse_args ()
    config = settings () if not args .no_db else None
    writer = HistoryWriter (config) if config is not None else None
    reader = HistoryReader (config) if config is not None else None
    profile = PROFILES [args .profile]
    if os .environ .get ("GZ_PARTITION") and os .environ .get ("PX4_GZ_WORLD"):
        def factory (slot):
            link = MavlinkVehicleLink (f"udpin:127.0.0.1:{14540 + slot}")
            name = f"Xe {slot + 1}"
            history = VehicleHistory (writer, name, args .profile) if writer is not None else None
            return VehicleModel (name, link, profile, history = history)

        app = make_app (fleet = GazeboFleet (args .profile), factory = factory, reader = reader, writer = writer)
    else:
        history = VehicleHistory (writer, "Xe 1", args .profile) if writer is not None else None
        app = make_app (VehicleModel ("Xe 1", MavlinkVehicleLink (), profile, history = history),
                        reader = reader, writer = writer)
    web .run_app (app, host = "0.0.0.0", port = 8000, shutdown_timeout = 1.0)


if __name__ == "__main__":
    main ()
