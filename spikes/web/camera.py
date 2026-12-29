"""Camera cố định cho xe Ackermann của SPIKE-5."""

import asyncio
import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path


def camera_for (slots, cameras, vehicle):
    for slot, model in slots .items ():
        if model and model .vehicle == vehicle and not model .leaving:
            return cameras .get (slot)


class Camera:
    def __init__ (self, slot):
        self .topic = f"/camera/{slot}"
        self .latest = None
        self .fresh = asyncio .Event ()
        self .closed = False
        self .task = None

    async def spawn (self, name, x, y):
        path = Path (os .environ ["PX4_DIR"]) / "Tools/simulation/gz/models/rover_ackermann/model.sdf"
        tree = ET .parse (path)
        tree .find ("model") .set ("name", name)
        tree .find ("model/link[@name='base_link']") .append (ET .fromstring (f"""
            <sensor name="front" type="camera">
              <pose>0 0 0.55 0 0 0</pose>
              <topic>{self .topic}</topic><update_rate>30</update_rate><always_on>1</always_on>
              <camera><horizontal_fov>1.4</horizontal_fov>
                <image><width>640</width><height>480</height></image>
                <clip><near>0.05</near><far>300</far></clip>
              </camera>
            </sensor>"""))
        sdf = json .dumps (ET .tostring (tree .getroot (), encoding = "unicode"))
        proc = await asyncio .create_subprocess_exec (
            "gz", "service", "-s", f"/world/{os .environ ['PX4_GZ_WORLD']}/create",
            "--reqtype", "gz.msgs.EntityFactory", "--reptype", "gz.msgs.Boolean", "--timeout", "5000",
            "--req", f'sdf: {sdf}, pose: {{position: {{x: {x}, y: {y}, z: 0.2}}}}',
            stdout = asyncio .subprocess .PIPE)
        output, _ = await proc .communicate ()
        return proc .returncode == 0 and b"data: true" in output
    def publish (self, frame):
        self .latest = frame
        self .fresh .set ()
        self .fresh = asyncio .Event ()

    async def stream (self, ws):
        last = None
        while not self .closed:
            if last is self .latest:
                await asyncio .wait_for (self .fresh .wait (), 10)
                continue
            last = self .latest
            await ws .send_bytes (last)
            if await ws .receive_str () != "ok":
                return

    async def read (self):
        proc = None
        try:
            proc = await asyncio .create_subprocess_exec (
                "/usr/bin/python3", str (Path (__file__) .with_name ("camera_reader.py")),
                self .topic, stdout = asyncio .subprocess .PIPE)
            while True:
                size = int .from_bytes (await proc .stdout .readexactly (4), "little")
                self .publish (await proc .stdout .readexactly (size))
        except (OSError, asyncio .IncompleteReadError) as error:
            print (f"Mất hình {self .topic}: {error}", flush = True)
        finally:
            self .closed = True
            self .fresh .set ()
            if proc and proc .returncode is None:
                proc .terminate ()
                await proc .communicate ()

    async def close (self):
        self .closed = True
        self .fresh .set ()
        if self .task:
            self .task .cancel ()
            await asyncio .gather (self .task, return_exceptions = True)
