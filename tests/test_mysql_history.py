"""Test phần lưu lịch sử, không cần MySQL. Chạy: pytest"""

import threading
import time

import pymysql

from fakes import FakeVehicleLink
from rover .core .model import Heartbeat
from rover .core .vehicle import PROFILES
from rover .core .vehicle_model import VehicleModel
from rover .drivers .mysql_history import HistoryWriter, VehicleHistory
from test_vehicle_model import DRIVER, INFO, moving

NOWHERE = {"host": "127.0.0.1", "port": 1, "user": "x", "password": "x", "database": "x", "connect_timeout": 1}


class Recorder:
    def __init__ (self): self .calls = []
    def session_started (self, operator): self .calls .append (("start", operator))
    def session_ended (self, reason): self .calls .append (("end", reason))
    def event (self, text): self .calls .append (("event", text))


def test_one_session_from_take_until_vehicle_stopped ():
    link, history = FakeVehicleLink (), Recorder ()
    model = VehicleModel ("xe", link, PROFILES ["ackermann"], history)
    link .push (Heartbeat (INFO, armed = True))
    model .tick (0.0)
    model .take (DRIVER, "An", 0.0)
    model .leave (DRIVER, "nhả lái", 0.1)
    assert not any (kind == "end" for kind, _ in history .calls)
    link .push (Heartbeat (INFO, armed = False))
    link .push (moving (0.0))
    model .tick (0.2)
    model .tick (0.6)
    marks = [call for call in history .calls if call [0] != "event"]
    assert marks == [("start", "An"), ("end", "nhả lái")]


def test_mysql_down_never_blocks_or_raises ():
    writer = HistoryWriter (NOWHERE, retry_s = 0.05, max_waiting = 10)
    history = VehicleHistory (writer, "xe", "ackermann")
    started = time .monotonic ()
    history .session_started ("An")
    for i in range (1000):
        history .event (f"dòng {i}")
    history .session_ended ("nhả lái")
    assert time .monotonic () - started < 0.2
    assert writer .dropped >= 980
    writer .close ()


class FakeDatabase:
    """Kết nối MySQL giả: chỉ giữ những gì đã commit. broken là hàm nhận một dòng dữ liệu, trả lỗi cần báo hoặc None."""

    def __init__ (self, broken = lambda row: None):
        self .rows, self ._pending, self .broken, self .commits = [], [], broken, 0
        self .lastrowid = 1

    def connect (self, **_args): return self
    def cursor (self): return self
    def __enter__ (self): return self
    def __exit__ (self, *_): return False
    def close (self): self ._pending = []
    def rollback (self): self ._pending = []

    def commit (self):
        self .rows += self ._pending
        self ._pending = []
        self .commits += 1

    def execute (self, sql, row):
        error = self .broken (row)
        if error:
            raise error
        table = sql .split () [sql .split () .index ("INTO") + 1] if "INTO" in sql else "end"
        if table != "vehicles":
            self ._pending .append ((table, row))

    def executemany (self, sql, rows):
        for row in rows:
            self .execute (sql, row)


def written (monkeypatch, database, fill, max_waiting = 10000):
    """Xếp việc vào hàng đợi trước khi luồng ghi chạy, rồi đợi ghi xong."""
    monkeypatch .setattr (pymysql, "connect", database .connect)
    gate = threading .Event ()
    real = HistoryWriter ._connect
    monkeypatch .setattr (HistoryWriter, "_connect", lambda self: (gate .wait (), real (self)))
    writer = HistoryWriter (NOWHERE, retry_s = 0.02, max_waiting = max_waiting)
    fill (VehicleHistory (writer, "xe", "ackermann"))
    gate .set ()
    until = time .monotonic () + 2.0
    while (writer ._queue .qsize () or writer ._batch) and time .monotonic () < until:
        time .sleep (0.005)
    writer .close ()
    assert not writer ._thread .is_alive ()
    return writer


def points (database):
    return [row [2] for table, row in database .rows if table == "track_points"]


def test_batch_is_committed_once_in_order (monkeypatch):
    database = FakeDatabase ()

    def fill (history):
        history .track (9.0, 0.0, 0.0, None)  # chưa có lần lái: bỏ qua
        history .session_started ("An")
        for x in range (30):
            history .track (float (x), 0.0, 0.0, None if x == 0 else 1.0)
        history .event ("đã khóa")
        history .track (30.0, 0.0, 0.0, 1.0)
        history .session_ended ("nhả lái")

    written (monkeypatch, database, fill)
    assert points (database) == [float (x) for x in range (31)]
    assert [table for table, _ in database .rows if table != "track_points"] == ["operators", "sessions", "events", "end"]
    assert database .commits == 1


def test_one_bad_row_does_not_lose_the_rest_of_the_batch (monkeypatch):
    database = FakeDatabase (lambda row: pymysql .err .DataError (1264, "sai giá trị") if 5.0 in row else None)

    def fill (history):
        history .session_started ("An")
        for x in range (10):
            history .track (float (x), 0.0, 0.0, 1.0)
        history .event ("đã khóa")

    written (monkeypatch, database, fill)
    assert points (database) == [0.0, 1.0, 2.0, 3.0, 4.0, 6.0, 7.0, 8.0, 9.0]
    assert [row [3] for table, row in database .rows if table == "events"] == ["đã khóa"]


def test_connection_lost_in_the_middle_of_a_batch_writes_everything_once (monkeypatch):
    failures = [pymysql .err .OperationalError (2013, "đứt kết nối")]
    database = FakeDatabase (lambda row: failures .pop () if 5.0 in row and failures else None)

    def fill (history):
        history .session_started ("An")
        for x in range (10):
            history .track (float (x), 0.0, 0.0, 1.0)

    written (monkeypatch, database, fill)
    assert points (database) == [float (x) for x in range (10)]


def test_missing_track_table_keeps_the_log_working (monkeypatch):
    # Máy chưa chạy lại db/schema.sql: mất đường chạy nhưng nhật ký vẫn phải được ghi.
    database = FakeDatabase (lambda row: pymysql .err .ProgrammingError (1146, "không có bảng") if 1.5 in row else None)

    def fill (history):
        history .session_started ("An")
        history .track (1.5, 0.0, 0.0, 1.0)
        history .event ("đã khóa")

    written (monkeypatch, database, fill)
    assert points (database) == [] and any (table == "events" for table, _ in database .rows)


def test_full_queue_drops_points_before_log (monkeypatch):
    database = FakeDatabase ()

    def fill (history):
        history .session_started ("An")
        for x in range (9000):
            history .track (float (x), 0.0, 0.0, 1.0)
        for i in range (500):
            history .event (f"dòng {i}")

    writer = written (monkeypatch, database, fill)
    # Luồng ghi có thể đã lấy ra tối đa một lô trước khi bị chặn.
    assert 8000 <= len (points (database)) <= 8101 and writer .dropped >= 899
    assert sum (table == "events" for table, _ in database .rows) == 500
