"""Máy chủ điều khiển một xe PX4 đã khởi động, chạy bằng python -m rover.web.server."""

import argparse
import asyncio
import logging
import os
from pathlib import Path
import time

from aiohttp import web

from rover .core .model import GpsSpeed
from rover .drivers .gazebo_fleet import GazeboFleet
from rover .core .vehicle import DEFAULT_PROFILE, PROFILES
from rover .core .vehicle_model import VehicleModel
from rover .drivers .mavlink import MavlinkVehicleLink
from rover .web .controller import FleetController, VehicleController

STATIC = Path (__file__) .with_name ("static")
TICK_S = 1 / 30


async def _control_loop (model: VehicleModel) -> None:
    """Vòng lái không chờ gửi dữ liệu tới trình duyệt."""
    while True:
        start = time .monotonic ()
        model .tick (start)
        await asyncio .sleep (max (0.0, TICK_S - (time .monotonic () - start)))


def make_app (model: VehicleModel | None = None, *, fleet = None, factory = None) -> web .Application:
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

    async def shutdown (_app):
        await controller .shutdown ()

    app .router .add_get ("/", index)
    if STATIC .is_dir ():
        app .router .add_static ("/static/", STATIC)
    app .router .add_get ("/ws", controller .serve)
    app .cleanup_ctx .append (lifespan)
    app .on_shutdown .append (shutdown)
    return app


class FleetVehicleLink (MavlinkVehicleLink):
    """GPS cung cấp xác nhận xe đứng yên cho luồng hủy xe."""

    _last_gps = None

    def poll (self):
        events = super () .poll ()
        gps = self .conn .messages .get ("GPS_RAW_INT")
        if gps is not None and gps is not self ._last_gps:
            self ._last_gps = gps
            events .append (GpsSpeed (gps .vel / 100 if gps .fix_type >= 3 and gps .vel != 65535 else None))
        return events


def main () -> None:
    parser = argparse .ArgumentParser (description = "Điều khiển rover PX4 qua mạng nội bộ")
    parser .add_argument ("profile", nargs = "?", choices = PROFILES, default = DEFAULT_PROFILE)
    args = parser .parse_args ()
    profile = PROFILES [args .profile]
    if os .environ .get ("GZ_PARTITION") and os .environ .get ("PX4_GZ_WORLD"):
        def factory (slot):
            link = FleetVehicleLink (f"udpin:127.0.0.1:{14540 + slot}")
            return VehicleModel (f"Xe {slot + 1}", link, profile)

        app = make_app (fleet = GazeboFleet (args .profile), factory = factory)
    else:
        app = make_app (VehicleModel ("Xe 1", MavlinkVehicleLink (), profile))
    web .run_app (app, host = "0.0.0.0", port = 8000, shutdown_timeout = 1.0)


if __name__ == "__main__":
    main ()
