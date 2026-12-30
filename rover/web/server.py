"""Chạy sim/sim.sh python -m rover.web.server để tạo xe theo yêu cầu trong Gazebo."""

import argparse
import asyncio
from base64 import b64encode
import logging
import os
from pathlib import Path
import time

from aiohttp import web

from rover .drivers .gazebo_fleet import GazeboFleet
from rover .core .vehicle import DEFAULT_PROFILE, PROFILES
from rover .core .vehicle_model import MapFrame, VehicleModel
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


def make_app (model: VehicleModel | None = None, *, fleet = None, factory = None, reader = None, writer = None,
              on_session = None) -> web .Application:
    app = web .Application ()
    controller = VehicleController (model) if fleet is None else FleetController (fleet, factory, on_session)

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
        start_headings = getattr (type (fleet), "start_headings", None)
        if start_headings is not None:
            start_headings (fleet)
        control = asyncio .create_task (control_vehicle ())
        try:
            yield
        finally:
            control .cancel ()
            await asyncio .gather (control, return_exceptions = True)
            if fleet is None:
                model .close ()
            else:
                try:
                    await controller .cleanup ()
                finally:
                    if start_headings is not None:
                        await fleet .stop_headings ()
            if writer is not None:
                await asyncio .to_thread (writer .close)

    async def shutdown (_app):
        await controller .shutdown ()

    async def overview (_request):
        headers = {"Cache-Control": "no-store"}
        if fleet is None or not hasattr (fleet, "overview"):
            return web .json_response ({"error": "Sân hiện tại không có ảnh toàn cảnh."}, status = 503, headers = headers)
        try:
            captured = await fleet .overview ()
        except ValueError as error:
            return web .json_response ({"error": str (error)}, status = 503, headers = headers)
        except (RuntimeError, OSError, EOFError, TimeoutError):
            return web .json_response ({"error": "Không chụp được ảnh sân Gazebo."}, status = 503, headers = headers)
        return web .json_response (
            {"world": captured .world, "bounds": captured .bounds,
             "image": "data:image/jpeg;base64," + b64encode (captured .jpeg) .decode ("ascii")}, headers = headers)

    app .router .add_get ("/", index)
    if STATIC .is_dir ():
        app .router .add_static ("/static/", STATIC)
    app .router .add_get ("/ws", controller .serve)
    app .router .add_get ("/api/map", overview)
    add_history_routes (app, reader, writer)
    if fleet is not None and hasattr (fleet, "camera"):
        add_camera_route (app, controller, fleet)
    app .cleanup_ctx .append (lifespan)
    app .on_shutdown .append (shutdown)
    return app


def build_app (profile_name: str, *, use_fleet: bool, use_db: bool) -> web .Application:
    """Ghép driver theo cấu hình khi khởi động để mọi kết nối dùng chung hàng đợi lịch sử."""
    config = settings () if use_db else None
    writer = HistoryWriter (config) if config is not None else None
    reader = HistoryReader (config) if config is not None else None
    profile = PROFILES [profile_name]
    if use_fleet:
        fleet = GazeboFleet (profile_name)

        def factory (slot):
            link = MavlinkVehicleLink (f"udpin:127.0.0.1:{14540 + slot}")
            name = f"Xe {slot + 1}"
            history = VehicleHistory (writer, name, profile_name) if writer is not None else None
            model = VehicleModel (name, link, profile, history = history)
            reference = getattr (type (fleet), "map_reference", None)
            if reference is not None and (mapping := reference (fleet, slot)) is not None:
                model .map_frame = MapFrame (*mapping)
            return model

        def on_session (model):
            history, frame = model .history, model .map_frame
            session_id = history .session_id

            async def save_map ():
                if frame is None or session_id is None:
                    return
                try:
                    captured = await fleet .overview ()
                    if captured .world == frame .world and captured .bounds == frame .bounds:
                        history .attach_map (session_id, captured, (frame .east, frame .north))
                except (ValueError, RuntimeError, OSError, EOFError, TimeoutError):
                    logging .warning ("Không lưu được ảnh sân cho phiên %s", session_id)

            return save_map ()

        app = make_app (fleet = fleet, factory = factory, reader = reader, writer = writer,
                        on_session = on_session if writer is not None else None)
    else:
        history = VehicleHistory (writer, "Xe 1", profile_name) if writer is not None else None
        app = make_app (VehicleModel ("Xe 1", MavlinkVehicleLink (), profile, history = history),
                        reader = reader, writer = writer)
    return app


def main () -> None:
    parser = argparse .ArgumentParser (description = "Điều khiển rover PX4 qua mạng nội bộ")
    parser .add_argument ("profile", nargs = "?", choices = PROFILES, default = DEFAULT_PROFILE)
    parser .add_argument ("--no-db", action = "store_true", help = "Tắt ghi lịch sử")
    args = parser .parse_args ()
    use_fleet = bool (os .environ .get ("GZ_PARTITION") and os .environ .get ("PX4_GZ_WORLD"))
    app = build_app (args .profile, use_fleet = use_fleet, use_db = not args .no_db)
    web .run_app (app, host = "0.0.0.0", port = 8000, shutdown_timeout = 1.0)


if __name__ == "__main__":
    main ()
