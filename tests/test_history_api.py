"""Test đọc lịch sử qua HTTP (US-09/T2), không cần MySQL."""

import asyncio
import datetime

import pymysql
from aiohttp .test_utils import TestClient, TestServer

from rover .drivers .mysql_reader import HistoryReader
from rover .web .server import make_app

START = datetime .datetime (2026, 12, 29, 9, 15, 2, 500000)


def at (seconds):
    return START + datetime .timedelta (seconds = seconds)


class FakeConnection:
    """Trả sẵn kết quả theo bảng được hỏi."""

    def __init__ (self, sessions, points = (), events = ()):
        self ._tables = {"FROM sessions": sessions, "FROM track_points": points, "FROM events": events}
        self .closed = False

    def cursor (self): return self
    def __enter__ (self): return self
    def __exit__ (self, *_): return False
    def close (self): self .closed = True
    def execute (self, sql, args): self ._rows = next (rows for key, rows in self ._tables .items () if key in sql)
    def fetchall (self): return list (self ._rows)
    def fetchone (self): return next (iter (self ._rows), None)


def ask (reader, *paths):
    async def run ():
        async with TestClient (TestServer (make_app ([], reader = reader))) as client:
            answers = []
            for path in paths:
                response = await client .get (path)
                answers .append ((response .status, await response .json () if "json" in response .content_type else await response .text ()))
            return answers
    return asyncio .run (run ())


def reader_with (monkeypatch, connection):
    monkeypatch .setattr (pymysql, "connect", lambda **_: connection)
    return HistoryReader ({})


def test_list_and_details (monkeypatch):
    connection = FakeConnection (
        [("9f", "Hoàng", "Xe 1", START, at (84.2), "nhả lái"), ("7a", "An", "Xe 2", at (-60), None, None)],
        [(at (0), 1.2, -0.4, 1.57, 0.8), (at (0.2), 1.3, -0.4, 1.57, None)], [(at (0.4), "đã mở khóa, lái được")],
    )
    reader = reader_with (monkeypatch, connection)
    (status, listing), (one_status, one) = ask (reader, "/api/sessions", "/api/sessions/9f")
    first = {"id": "9f", "operator": "Hoàng", "vehicle": "Xe 1", "started_at": "2026-12-29T09:15:02", "duration_s": 84.2, "end_reason": "nhả lái"}
    assert status == one_status == 200
    assert listing ["sessions"] [0] == first and listing ["sessions"] [1] ["duration_s"] is None
    assert one == {"session": first, "points": [[0.0, 1.2, -0.4, 1.57, 0.8], [0.2, 1.3, -0.4, 1.57, None]], "events": [[0.4, "đã mở khóa, lái được"]]}
    assert connection .closed


def test_unknown_session_is_404 (monkeypatch):
    assert ask (reader_with (monkeypatch, FakeConnection ([])), "/api/sessions/khong-co") [0] [0] == 404


def test_mysql_error_or_no_db_is_503 ():
    class Broken:
        def list_sessions (self): raise pymysql .err .OperationalError (2003, "không kết nối được")
        def load_session (self, _id): raise pymysql .err .OperationalError (2003, "không kết nối được")

    expected = (503, {"error": "Không đọc được lịch sử, MySQL chưa chạy"})
    for reader in (Broken (), None):
        assert ask (reader, "/api/sessions", "/api/sessions/9f") == [expected, expected]


def test_history_page_opens ():
    status, text = ask (None, "/history") [0]
    assert status == 200 and "Lịch sử" in text
