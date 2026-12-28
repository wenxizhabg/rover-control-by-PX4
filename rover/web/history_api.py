"""Trang và dữ liệu lịch sử lái qua HTTP. Chỉ đọc, không gửi gì cho xe."""

import asyncio
import pathlib

from aiohttp import web

PAGE = pathlib .Path (__file__) .resolve () .parent / "static" / "history.html"


def add_history_routes (app: web .Application, reader) -> None:
    """reader là HistoryReader, hoặc None khi chạy không có MySQL."""

    async def answer (read) -> web .Response:
        try:
            if reader is None:
                raise RuntimeError ("đang chạy với --no-db")
            data = await asyncio .to_thread (read)  # chờ MySQL ở luồng khác, để vòng lặp lái không bị chặn
        except Exception as error:
            print (f"[lịch sử] không đọc được: {error}", flush = True)
            return web .json_response ({"error": "Không đọc được lịch sử, MySQL chưa chạy"}, status = 503)
        if data is None:
            return web .json_response ({"error": "Không có lần lái này"}, status = 404)
        return web .json_response (data)

    async def sessions (_request):
        return await answer (lambda: {"sessions": reader .list_sessions ()})

    async def session (request):
        return await answer (lambda: reader .load_session (request .match_info ["id"]))

    async def page (_request):
        return web .FileResponse (PAGE, headers = {"Cache-Control": "no-store"})

    app .router .add_get ("/history", page)
    app .router .add_get ("/api/sessions", sessions)
    app .router .add_get ("/api/sessions/{id}", session)
