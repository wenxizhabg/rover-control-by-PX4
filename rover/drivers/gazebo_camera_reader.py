"""Đọc hình camera từ Gazebo, nén JPEG rồi ghi ra stdout. Do rover/web/camera.py bật, chạy bằng Python của hệ thống vì thư viện
gz.transport được cài theo Gazebo, không có trong venv.

    /usr/bin/python3 rover/drivers/gazebo_camera_reader.py <chủ đề> <fps>

Mỗi hình: 4 byte độ dài, 8 byte thời điểm nhận từ Gazebo (time.monotonic), rồi tới JPEG.
Đọc stdin: mỗi dòng là một mức fps mới; stdin đóng (máy chủ web tắt) thì tự thoát.
"""

import io
import os
import struct
import sys
import threading
import time

from gz.msgs10.double_pb2 import Double
from gz.msgs10.empty_pb2 import Empty
from gz.msgs10.image_pb2 import Image
from gz.transport13 import Node
from PIL import Image as Picture

JPEG_QUALITY = 70

topic = sys .argv [1]
node = Node ()
fresh = threading .Condition ()
latest = None


def on_image (message) -> None:
    """Chỉ giữ hình mới nhất: nén không kịp thì bỏ hình cũ, không để dồn lại thành trễ."""
    global latest
    with fresh:
        latest = (time .monotonic (), message)
        fresh .notify ()


def set_fps (fps: float) -> None:
    node .request (f"{topic}/set_rate", Double (data = fps), Double, Empty, 200)  # Gazebo không trả lời lệnh này, không phải lỗi


def read_commands () -> None:
    for line in sys .stdin:
        set_fps (float (line))
    os ._exit (0)


set_fps (float (sys .argv [2]))
threading .Thread (target = read_commands, daemon = True) .start ()
if not node .subscribe (Image, topic, on_image):
    sys .exit (1)

while True:
    with fresh:
        while latest is None:
            fresh .wait ()
        (at, message), latest = latest, None
    buffer = io .BytesIO ()
    Picture .frombytes ("RGB", (message .width, message .height), message .data) .save (buffer, "JPEG", quality = JPEG_QUALITY)
    try:
        sys .stdout .buffer .write (struct .pack ("<Id", buffer .tell (), at) + buffer .getvalue ())
        sys .stdout .buffer .flush ()
    except BrokenPipeError:
        os ._exit (0)
