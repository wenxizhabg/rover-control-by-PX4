"""Lấy hình camera của xe từ Gazebo (CameraSource trong rover/hal.py). Hình do gazebo_camera_reader.py đọc và nén ở một chương trình riêng."""

import asyncio
import pathlib
import struct

READER = pathlib .Path (__file__) .resolve () .parent / "gazebo_camera_reader.py"
FPS_CHOICES = (5, 10, 15, 30)
HEADER = struct .Struct ("<Id")


class GazeboCamera:
    """Camera của một xe trong Gazebo. Chưa start thì Gazebo không phải vẽ."""

    def __init__ (self, name: str, topic: str, fps: int = 15) -> None:
        self .fps = fps
        self ._name = name
        self ._topic = topic
        self ._process = None
        self ._task: asyncio .Task | None = None
        self ._frame: tuple [float, bytes] | None = None
        self ._fresh = asyncio .Condition ()

    def set_fps (self, fps: int) -> bool:
        """Đổi số hình / giây ngay trong Gazebo. Trả False nếu không phải mức cho phép."""
        if fps not in FPS_CHOICES:
            return False
        self .fps = fps
        if self ._process is not None and self ._process .returncode is None:
            self ._process .stdin .write (f"{fps}\n" .encode ())
        return True

    async def start (self) -> None:
        if self ._task is None:
            self ._task = asyncio .create_task (self ._read ())

    async def stop (self) -> None:
        task, self ._task = self ._task, None
        if task is not None:
            task .cancel ()
            await asyncio .gather (task, return_exceptions = True)

    async def next_frame (self, after: float) -> tuple [float, bytes]:
        async with self ._fresh:
            await self ._fresh .wait_for (lambda: self ._frame is not None and self ._frame [0] > after)
            return self ._frame

    async def _read (self) -> None:
        """Chạy gazebo_camera_reader.py và giữ hình mới nhất. Chương trình đó chết thì 2 giây sau bật lại."""
        while True:
            process = None
            try:
                process = await asyncio .create_subprocess_exec (
                    "/usr/bin/python3", str (READER), self ._topic, str (self .fps), stdin = asyncio .subprocess .PIPE, stdout = asyncio .subprocess .PIPE
                )
                self ._process = process
                while True:
                    size, at = HEADER .unpack (await process .stdout .readexactly (HEADER .size))
                    frame = (at, await process .stdout .readexactly (size))
                    async with self ._fresh:
                        self ._frame = frame
                        self ._fresh .notify_all ()
            except (OSError, asyncio .IncompleteReadError):
                print (f"[camera] {self ._name}: không đọc được hình, thử lại sau 2 giây", flush = True)
            finally:
                self ._process = self ._frame = None
                if process is not None and process .returncode is None:
                    process .kill ()
            await asyncio .sleep (2.0)
