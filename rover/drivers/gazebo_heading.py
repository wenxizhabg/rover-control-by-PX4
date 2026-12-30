"""Đọc hướng thân xe từ SceneBroadcaster, riêng với luồng MAVLink và camera."""

import asyncio
from math import atan2, degrees, isfinite
from pathlib import Path
import sys
import time


def compass_heading (x, y, z, w):
    yaw = atan2 (2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return (90 - degrees (yaw)) % 360


class GazeboHeadings:
    def __init__ (self, world, model_name, env):
        self ._topic = f"/world/{world}/pose/info"
        self ._prefix = model_name + "_"
        self ._env = env
        self ._latest = {}
        self ._task = None

    def start (self):
        if self ._task is None or self ._task .done ():
            self ._task = asyncio .create_task (self ._read ())

    async def stop (self):
        if self ._task is not None:
            self ._task .cancel ()
            await asyncio .gather (self ._task, return_exceptions = True)

    def heading (self, name, now):
        sample = self ._latest .get (name)
        return sample [1] if sample is not None and now - sample [0] <= 0.5 else None

    def forget (self, name):
        self ._latest .pop (name, None)

    async def _read (self):
        proc = None
        try:
            proc = await asyncio .create_subprocess_exec (
                "/usr/bin/python3", str (Path (__file__)), self ._topic, self ._prefix,
                env = self ._env, stdout = asyncio .subprocess .PIPE)
            async for line in proc .stdout:
                name, angle = line .decode ("ascii") .split ()
                self ._latest [name] = (time .monotonic (), float (angle))
        except (OSError, ValueError):
            pass
        finally:
            self ._latest .clear ()
            if proc is not None:
                if proc .returncode is None:
                    try:
                        proc .terminate ()
                    except ProcessLookupError:
                        pass
                await proc .communicate ()


def read_gazebo (topic, prefix):
    # Chỉ Python hệ thống có thư viện Gazebo Transport.
    from gz .msgs10 .pose_v_pb2 import Pose_V
    from gz .transport13 import Node

    last = 0.0

    def on_pose (message):
        nonlocal last
        now = time .monotonic ()
        if now - last < 1 / 20:
            return
        last = now
        for pose in message .pose:
            slot, _, generation = pose .name .removeprefix (prefix) .partition ("_")
            if (not pose .name .startswith (prefix) or slot not in ("0", "1", "2", "3")
                    or generation and not generation .isdigit ()):
                continue
            q = pose .orientation
            if all (map (isfinite, (q .x, q .y, q .z, q .w))):
                print (pose .name, compass_heading (q .x, q .y, q .z, q .w), flush = True)

    node = Node ()
    if not node .subscribe (Pose_V, topic, on_pose):
        sys .exit ("Không đăng ký được hướng xe Gazebo")
    while True:
        time .sleep (1)


if __name__ == "__main__":
    read_gazebo (*sys .argv [1:])
