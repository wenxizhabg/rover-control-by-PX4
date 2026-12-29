"""Lấy hình camera của xe từ Gazebo (CameraSource trong rover/hal.py). Hình do gazebo_camera_reader.py đọc và nén ở một chương trình riêng."""

import asyncio
import math
import os
import pathlib
import struct

READER = pathlib .Path (__file__) .resolve () .parent / "gazebo_camera_reader.py"
FPS_CHOICES = (5, 10, 15, 30)
MAX_TILT_DEG = 30.0
HEADER = struct .Struct ("<Id")


class GazeboCamera:
    """Camera của một xe trong Gazebo. Chưa start thì Gazebo không phải vẽ."""

    def __init__ (self, name: str, topic: str, fps: int = 15) -> None:
        self .fps = fps
        self .pan = 0.0
        self ._joint_pan = 0.0
        self .tilt = 0.0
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

    def set_look (self, pan: float, tilt: float) -> bool:
        """Xoay camera ngang (đủ vòng) và ngẩng / cúi (±30 độ). Trả False nếu sai kiểu hoặc không hữu hạn."""
        if isinstance (pan, bool) or isinstance (tilt, bool) or not isinstance (pan, (int, float)) or not isinstance (tilt, (int, float)):
            return False
        if not math .isfinite (pan) or not math .isfinite (tilt):
            return False
        wrapped = ((float (pan) + 180.0) % 360.0) - 180.0
        # Trang thấy góc trong một vòng. Khớp cần góc liên tục để từ 179° tới -179° chỉ quay thêm 2°.
        self ._joint_pan += math .remainder (wrapped - self .pan, 360.0)
        self .pan = 180.0 if wrapped == -180.0 else wrapped
        self .tilt = max (-MAX_TILT_DEG, min (MAX_TILT_DEG, float (tilt)))
        if self ._process is not None and self ._process .returncode is None:
            self ._write_look ()
        return True

    def _write_look (self) -> None:
        """Gửi góc đích của hai khớp cho tiến trình đọc camera."""
        self ._process .stdin .write (f"look {self ._joint_pan:.2f} {self .tilt:.2f}\n" .encode ())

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
                    os .environ .get ("ROVER_CAMERA_PYTHON", "/usr/bin/python3"), str (READER), self ._topic, str (self .fps),
                    stdin = asyncio .subprocess .PIPE, stdout = asyncio .subprocess .PIPE
                )
                self ._process = process
                if self ._joint_pan != 0.0 or self .tilt != 0.0:
                    self ._write_look ()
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
