"""Test phần camera, không cần Gazebo. Chạy: pytest spikes/web"""

import asyncio
import json

from test_model import ready
from camera import VehicleCamera
from controller import Client, FleetController


def test_only_the_driver_changes_camera_fps ():
    model, _ = ready ()
    camera = VehicleCamera ("xe", "/camera/0")
    controller = FleetController ([model], lambda: 0.0, [camera])
    driver, viewer = Client (None, "a"), Client (None, "b")
    driver .model = viewer .model = model
    model .driver = driver

    def ask (client, fps):
        asyncio .run (controller ._handle (client, json .dumps ({"type": "camera_fps", "fps": fps})))
        return camera .fps

    assert ask (viewer, 30) == 15
    assert ask (driver, 999) == 15
    assert ask (driver, "30") == 15
    assert ask (driver, [30]) == 15
    assert ask (driver, 30) == 30
