"""Đọc hình camera từ Gazebo, nén JPEG rồi ghi ra stdout. Do gazebo_camera.py bật, chạy bằng Python của hệ thống vì thư viện
gz.transport được cài theo Gazebo, không có trong venv.

    /usr/bin/python3 rover/drivers/gazebo_camera_reader.py <chủ đề> <fps>

Mỗi hình: 4 byte độ dài, 8 byte thời điểm nhận từ Gazebo (time.monotonic), rồi tới JPEG.
Đọc stdin: số nguyên/thực là mức fps mới; "look <pan> <tilt>" là góc xoay (độ); stdin đóng (máy chủ web tắt) thì tự thoát.
"""

import io
import math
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
pan_pub = node .advertise (f"{topic}/pan", Double)
tilt_pub = node .advertise (f"{topic}/tilt", Double)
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


def set_look (pan_deg: float, tilt_deg: float) -> None:
    """Đổi độ sang rad và đảo dấu tilt vì trục Y của Gazebo hướng trái (góc dương cúi xuống)."""
    pan_pub .publish (Double (data = math .radians (pan_deg)))
    tilt_pub .publish (Double (data = -math .radians (tilt_deg)))


def read_commands () -> None:
    for line in sys .stdin:
        parts = line .split ()
        if not parts:
            continue
        if parts [0] == "look" and len (parts) == 3:
            set_look (float (parts [1]), float (parts [2]))
        else:
            set_fps (float (parts [0]))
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
