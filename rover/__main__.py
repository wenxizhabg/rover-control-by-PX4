"""Điểm vào của "python -m rover": Python chạy file này khi gặp "-m rover"; file chuyển tham số dòng lệnh (tên hồ sơ xe) cho app và trả mã thoát của app cho hệ điều hành."""

import sys

from rover .app import run_app

sys .exit (run_app (sys .argv [1:]))
