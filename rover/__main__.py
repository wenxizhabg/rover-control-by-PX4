"""Điểm vào của "python -m rover": chạy máy chủ web, nhận cùng tham số như python -m rover.web.server."""

import sys

from rover .web .server import main

sys .exit (main ())
