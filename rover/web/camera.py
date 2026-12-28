"""Đưa hình camera của xe lên trang web. Tách hẳn khỏi đường lái: hình đi bằng WebSocket riêng, hỏng thì vẫn lái được.

Không để hình bị trễ dồn: mỗi trang chỉ nhận hình tiếp theo sau khi báo đã hiện xong hình trước. Mạng chậm thì trang nhận
ít hình hơn, nhưng hình nào cũng là hình mới nhất. Không ai xem thì tắt hẳn, Gazebo cũng không vẽ nữa.
"""

import asyncio
import pathlib
import statistics
import struct
import time

from aiohttp import WSMsgType, web

READER = pathlib .Path (__file__) .resolve () .parents [1] / "drivers" / "gazebo_camera_reader.py"
FPS_CHOICES = (5, 10, 15, 30)
HEADER = struct .Struct ("<Id")


class VehicleCamera:
    """Camera của một xe."""

    def __init__ (self, name: str, topic: str, fps: int = 15) -> None:
        self .name = name
        self .fps = fps
        self ._topic = topic
        self ._viewers = 0
        self ._process = None
        self ._task: asyncio .Task | None = None
        self ._frame: tuple [float, bytes] | None = None
        self ._fresh = asyncio .Condition ()

    def set_fps (self, fps) -> bool:
        """Đổi số hình / giây ngay trong Gazebo. Trả False nếu không phải mức cho phép."""
        if fps not in FPS_CHOICES:
            return False
        self .fps = fps
        if self ._process is not None and self ._process .returncode is None:
            self ._process .stdin .write (f"{fps}\n" .encode ())
        return True

    async def serve (self, request: web .Request) -> web .WebSocketResponse:
        """Phục vụ một trang đang xem, tới khi trang đóng."""
        ws = web .WebSocketResponse (heartbeat = 2.0, max_msg_size = 64, timeout = 0.5)
        await ws .prepare (request)
        delays: list [float] = []
        self ._viewers += 1
        if self ._task is None:
            self ._task = asyncio .create_task (self ._read ())
        try:
            shown = 0.0
            while not ws .closed:
                async with self ._fresh:
                    # Chờ từng quãng ngắn để biết trang đã đóng, kể cả khi camera không ra hình.
                    try:
                        await asyncio .wait_for (self ._fresh .wait_for (lambda: self ._frame is not None and self ._frame [0] > shown), 1.0)
                    except asyncio .TimeoutError:
                        continue
                    shown, jpeg = self ._frame
                await ws .send_bytes (jpeg)
                if (await ws .receive (timeout = 5.0)) .type != WSMsgType .TEXT:
                    break
                delays .append ((time .monotonic () - shown) * 1000)
        except (ConnectionError, asyncio .TimeoutError, RuntimeError):
            pass
        finally:
            self ._viewers -= 1
            if self ._viewers == 0:
                await self .stop ()
            if len (delays) >= 20:
                values = sorted (delays)
                print (
                    f"[camera] {self .name} -> {request .remote}: {len (values)} hình, từ lúc vẽ xong tới lúc trang báo đã hiện:"
                    f" trung vị {statistics .median (values):.0f} ms, p95 {values [int (len (values) * 0.95)]:.0f} ms", flush = True,
                )
        return ws

    async def stop (self) -> None:
        task, self ._task = self ._task, None
        if task is not None:
            task .cancel ()
            await asyncio .gather (task, return_exceptions = True)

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
                print (f"[camera] {self .name}: không đọc được hình, thử lại sau 2 giây", flush = True)
            finally:
                self ._process = self ._frame = None
                if process is not None and process .returncode is None:
                    process .kill ()
            await asyncio .sleep (2.0)
