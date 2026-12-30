"""Dùng Python hệ thống vì venv không có Gazebo Transport."""

import io
import sys
import threading

from gz.msgs10.image_pb2 import Image
from gz.transport13 import Node
from PIL import Image as Picture

fresh = threading .Condition ()
latest = None


def on_image (message):
    global latest
    with fresh:
        latest = message
        fresh .notify ()


node = Node ()
if not node .subscribe (Image, sys .argv [1], on_image):
    sys .exit ("Không đăng ký được camera")
while True:
    with fresh:
        fresh .wait_for (lambda: latest is not None)
        frame, latest = latest, None
    buffer = io .BytesIO ()
    Picture .frombytes ("RGB", (frame .width, frame .height), frame .data) .save (buffer, "JPEG", quality = 88, subsampling = 0)
    sys .stdout .buffer .write (buffer .tell () .to_bytes (4, "little") + buffer .getvalue ())
    sys .stdout .buffer .flush ()
