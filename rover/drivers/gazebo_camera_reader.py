"""Dùng Python hệ thống vì venv không có Gazebo Transport."""

import io
from math import radians
import sys
import threading

from gz.msgs10.double_pb2 import Double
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
topic = sys .argv [1]
pan_pub = node .advertise (f"{topic}/pan", Double)
tilt_pub = node .advertise (f"{topic}/tilt", Double)


def read_look ():
    for line in sys .stdin:
        pan, tilt = map (float, line .split ())
        pan_pub .publish (Double (data = radians (pan)))
        tilt_pub .publish (Double (data = -radians (tilt)))


if not node .subscribe (Image, topic, on_image):
    sys .exit ("Không đăng ký được camera")
threading .Thread (target = read_look, daemon = True) .start ()
while True:
    with fresh:
        fresh .wait_for (lambda: latest is not None)
        frame, latest = latest, None
    buffer = io .BytesIO ()
    Picture .frombytes ("RGB", (frame .width, frame .height), frame .data) .save (buffer, "JPEG", quality = 88, subsampling = 0)
    sys .stdout .buffer .write (buffer .tell () .to_bytes (4, "little") + buffer .getvalue ())
    sys .stdout .buffer .flush ()
