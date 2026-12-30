"""Trang lịch sử chỉ đọc dữ liệu phiên lái."""

import datetime
import json
from pathlib import Path

from aiohttp import web


def _date (value):
    if isinstance (value, datetime .datetime):
        return value .isoformat (sep = " ")
    raise TypeError ()


def _json (value):
    return json .dumps (value, default = _date)


def add_history_routes (app, reader, writer):
    async def page (_request):
        return web .FileResponse (Path (__file__) .with_name ("static") / "history.html")

    async def sessions (_request):
        try:
            rows = await reader .sessions ()
        except Exception:
            return web .json_response ({"error": "Không đọc được lịch sử."}, status = 503)
        payload = {"sessions": rows}
        if writer is not None and writer .dropped:
            payload ["warning"] = "Có dữ liệu lịch sử chưa được lưu đầy đủ."
        return web .json_response (payload, dumps = _json)

    async def session (request):
        try:
            row = await reader .session (request .match_info ["id"])
        except Exception:
            return web .json_response ({"error": "Không đọc được lịch sử."}, status = 503)
        if row is None:
            return web .json_response ({"error": "Không tìm thấy phiên lái."}, status = 404)
        return web .json_response (row, dumps = _json)

    app .router .add_get ("/history", page)
    app .router .add_get ("/api/sessions", sessions)
    app .router .add_get ("/api/sessions/{id}", session)
