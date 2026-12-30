"""Nguồn JPEG riêng của một xe Gazebo."""

import asyncio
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

    async def start (self):
        self ._task = asyncio .create_task (self ._read ())

    async def _read (self):
        proc = None
        try:
            proc = await asyncio .create_subprocess_exec (
                "/usr/bin/python3", str (Path (__file__) .with_name ("gazebo_camera_reader.py")),
                self .topic, env = self .env, stdout = asyncio .subprocess .PIPE)
            while True:
                size = int .from_bytes (await proc .stdout .readexactly (4), "little")
                frame = await proc .stdout .readexactly (size)
                self ._latest = (time .monotonic (), frame)
                self ._fresh .set ()
                self ._fresh = asyncio .Event ()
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
