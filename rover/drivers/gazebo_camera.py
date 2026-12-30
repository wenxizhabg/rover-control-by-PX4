"""Nguồn JPEG riêng của một xe Gazebo."""

import asyncio
from math import remainder
import time
from pathlib import Path


class GazeboCamera:
    def __init__ (self, topic, env):
        self .topic = topic
        self .env = env
        self ._task = None
        self ._latest = (0.0, b"")
        self ._fresh = asyncio .Event ()
        self ._closed = False
        self .look = (0.0, 0.0)
        self ._target = self .look

    def set_look (self, pan: float, tilt: float) -> None:
        # Qua biên ±180° vẫn đi tiếp theo cung ngắn.
        self ._target = (self ._target [0] + remainder (pan - self .look [0], 360), tilt)
        self .look = (pan, tilt)

    async def start (self):
        self ._task = asyncio .create_task (self ._read ())

    async def _read (self):
        proc = None
        try:
            proc = await asyncio .create_subprocess_exec (
                "/usr/bin/python3", str (Path (__file__) .with_name ("gazebo_camera_reader.py")),
                self .topic, env = self .env, stdin = asyncio .subprocess .PIPE, stdout = asyncio .subprocess .PIPE)
            sent = (0.0, 0.0)
            while True:
                size = int .from_bytes (await proc .stdout .readexactly (4), "little")
                frame = await proc .stdout .readexactly (size)
                self ._latest = (time .monotonic (), frame)
                self ._fresh .set ()
                self ._fresh = asyncio .Event ()
                if self ._target != sent:
                    sent = self ._target
                    proc .stdin .write (f"{sent [0]} {sent [1]}\n" .encode ())
                    await proc .stdin .drain ()
        except (OSError, asyncio .IncompleteReadError):
            pass
        finally:
            self ._closed = True
            self ._fresh .set ()
            if proc is not None and proc .returncode is None:
                try:
                    proc .terminate ()
                except ProcessLookupError:
                    pass
                await proc .communicate ()

    async def next_frame (self, after):
        while not self ._closed:
            if self ._latest [0] > after:
                return self ._latest
            await self ._fresh .wait ()
        raise EOFError ()

    async def stop (self):
        self ._closed = True
        self ._fresh .set ()
        if self ._task is not None:
            self ._task .cancel ()
            await asyncio .gather (self ._task, return_exceptions = True)
