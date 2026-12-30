"""Ghi lịch sử lái vào MySQL. Lái xe không bao giờ phải chờ MySQL: Model chỉ bỏ việc vào hàng đợi, một luồng riêng ghi dần.
MySQL lỗi thì hàng đợi giữ lại, cứ 5 giây thử kết nối lại rồi ghi bù. Hàng đợi đầy thì bỏ việc mới, xe vẫn lái bình thường."""

import asyncio
import datetime
import itertools
import os
import queue
import threading
import time
import uuid

import pymysql

RETRY_S = 5.0
MAX_WAITING = 10000
# Đường chạy có 5 điểm mỗi giây, nhiều hơn hẳn nhật ký: tới mức này thì bỏ điểm mới, chỗ còn lại dành cho nhật ký và lần lái.
MAX_WAITING_TRACK = 8000
BATCH = 100
# Lỗi do chính dữ liệu của dòng (hoặc thiếu bảng), khác với lỗi đứt kết nối.
BAD_ROW = (pymysql .err .DataError, pymysql .err .IntegrityError, pymysql .err .ProgrammingError)


def settings () -> dict:
    """Thông tin kết nối; đổi bằng biến môi trường ROVER_DB_*."""
    return {
        "unix_socket": os .environ .get ("ROVER_DB_SOCKET"),
        "host": os .environ .get ("ROVER_DB_HOST", "127.0.0.1"),
        "port": int (os .environ .get ("ROVER_DB_PORT", "3306")),
        "user": os .environ .get ("ROVER_DB_USER", "rover"),
        "password": os .environ .get ("ROVER_DB_PASSWORD", ""),
        "database": os .environ .get ("ROVER_DB_NAME", "rover"),
        "connect_timeout": 3, "read_timeout": 5, "write_timeout": 5,
    }


class VehicleHistory:
    """Lịch sử của một xe; Model gọi các hàm dưới đây. Không hàm nào chờ hay báo lỗi ra ngoài."""

    def __init__ (self, writer: "HistoryWriter", vehicle: str, profile: str) -> None:
        self ._writer = writer
        self ._vehicle = (vehicle, profile)
        self ._session: str | None = None

    def session_started (self, operator: str) -> None:
        self ._session = uuid .uuid4 () .hex
        self ._writer .put ("start", self ._vehicle, self ._session, operator)

    def session_ended (self, reason: str) -> None:
        self ._writer .put ("end", self ._vehicle, self ._session, reason [:100])
        self ._session = None

    def event (self, text: str) -> None:
        self ._writer .put ("event", self ._vehicle, self ._session, text [:255])

    def track (self, x: float, y: float, heading: float, speed: float | None) -> None:
        if self ._session is not None:
            self ._writer .put ("track", self ._vehicle, self ._session, (x, y, heading, speed))


class HistoryWriter:
    """Hàng đợi và luồng ghi MySQL. Mỗi lần ghi một lô rồi commit một lần; lô chưa commit xong thì còn giữ trong _batch."""

    def __init__ (self, connect_args: dict, retry_s: float = RETRY_S, max_waiting: int = MAX_WAITING) -> None:
        self ._args = connect_args
        self ._retry_s = retry_s
        self ._queue: queue .Queue = queue .Queue (max_waiting)
        self ._batch: list [tuple] = []
        self ._stopping = threading .Event ()
        self ._connection = None
        self ._last_message = ""
        self .dropped = 0
        self ._thread = threading .Thread (target = self ._run, name = "mysql", daemon = True)
        self ._thread .start ()

    def put (self, kind: str, vehicle: tuple, session: str | None, data: str | tuple) -> None:
        """Ghi giờ ngay lúc xảy ra, để ghi bù muộn vẫn đúng giờ."""
        if kind == "track" and self ._queue .qsize () > MAX_WAITING_TRACK:
            self .dropped += 1
            return
        try:
            self ._queue .put_nowait ((kind, vehicle, session, data, datetime .datetime .now ()))
        except queue .Full:
            self .dropped += 1

    def close (self, timeout: float = 2.0) -> None:
        """Ghi nốt phần còn lại, chờ tối đa timeout giây."""
        self ._stopping .set ()
        self ._thread .join (timeout)
        left = self ._queue .qsize () + len (self ._batch) + self .dropped
        if left or self ._thread .is_alive ():
            print (f"[MySQL] tắt khi còn khoảng {max (left, 1)} dòng chưa ghi được", flush = True)

    def _run (self) -> None:
        one_by_one = False  # lô có dòng hỏng thì ghi lại từng dòng, để chỉ bỏ đúng dòng đó
        while True:
            part = []
            try:
                self ._connect ()
                if not self ._batch:
                    one_by_one = False
                    self ._batch = self ._take ()
                part = self ._batch [:1] if one_by_one else self ._batch
                self ._write (part)
                self ._connection .commit ()
                self ._batch = self ._batch [len (part):]
            except queue .Empty:
                if self ._stopping .is_set ():
                    self ._connection .close ()
                    return
            except Exception as error:
                if len (part) > 1 and isinstance (error, BAD_ROW):
                    self ._rollback ()
                    one_by_one = True
                elif part and self ._is_hopeless (part [0], error):
                    self ._rollback ()
                    self ._batch = self ._batch [1:]
                    self ._say (f"bỏ một dòng ({part [0] [0]}): {error}")
                else:
                    self ._disconnect ()
                    self ._say (f"lỗi, vẫn lái được, sẽ thử lại: {error}")
                    if self ._stopping .wait (self ._retry_s):
                        return

    def _take (self) -> list [tuple]:
        """Lấy tối đa một lô theo đúng thứ tự; chưa có việc nào thì báo queue.Empty sau 0,2 giây."""
        batch = [self ._queue .get (timeout = 0.2)]
        while len (batch) < BATCH:
            try:
                batch .append (self ._queue .get_nowait ())
            except queue .Empty:
                break
        return batch

    @staticmethod
    def _is_hopeless (item: tuple, error: Exception) -> bool:
        """Dòng có thử lại cũng hỏng thì bỏ, để không chặn các dòng sau. Thiếu bảng thì chỉ bỏ điểm đường chạy, còn nhật ký
        được giữ lại chờ tạo bảng."""
        return isinstance (error, BAD_ROW) and (item [0] == "track" or not isinstance (error, pymysql .err .ProgrammingError))

    def _rollback (self) -> None:
        try:
            self ._connection .rollback ()
        except Exception:
            self ._disconnect ()

    def _connect (self) -> None:
        if self ._connection is None:
            self ._connection = pymysql .connect (charset = "utf8mb4", **self ._args)
            waiting = self ._queue .qsize () + len (self ._batch)
            self ._say ("đã kết nối" + (f", ghi bù {waiting} dòng" if waiting else ""))

    def _disconnect (self) -> None:
        try:
            if self ._connection is not None:
                self ._connection .close ()
        except Exception:
            pass
        self ._connection = None

    def _say (self, message: str) -> None:
        """Lỗi lặp lại mỗi lần thử thì chỉ in một lần."""
        if message != self ._last_message:
            self ._last_message = message
            print (f"[MySQL] {message}", flush = True)

    def _write (self, items: list [tuple]) -> None:
        """Ghi các việc theo thứ tự, chưa commit. Điểm đường chạy liền nhau được gom lại ghi một lần."""
        with self ._connection .cursor () as cursor:
            for is_track, group in itertools .groupby (items, key = lambda item: item [0] == "track"):
                if is_track:
                    cursor .executemany (
                        "INSERT INTO track_points (session_id, at, x, y, heading, speed) VALUES (%s, %s, %s, %s, %s, %s)",
                        [(session, at, *point) for _, _, session, point, at in group],
                    )
                else:
                    for item in group:
                        self ._write_one (cursor, *item)

    @staticmethod
    def _write_one (cursor, kind: str, vehicle: tuple, session: str | None, text: str, at: datetime .datetime) -> None:
        cursor .execute (
            "INSERT INTO vehicles (name, profile) VALUES (%s, %s) AS new ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(vehicles.id), profile = new.profile",
            vehicle,
        )
        vehicle_id = cursor .lastrowid
        if kind == "start":
            cursor .execute ("INSERT INTO operators (name) VALUES (%s) ON DUPLICATE KEY UPDATE id = LAST_INSERT_ID(id)", (text,))
            cursor .execute (
                "INSERT IGNORE INTO sessions (id, operator_id, vehicle_id, started_at) VALUES (%s, %s, %s, %s)",
                (session, cursor .lastrowid, vehicle_id, at),
            )
        elif kind == "end":
            cursor .execute ("UPDATE sessions SET ended_at = %s, end_reason = %s WHERE id = %s", (at, text, session))
        else:
            cursor .execute ("INSERT INTO events (vehicle_id, session_id, at, text) VALUES (%s, %s, %s, %s)", (vehicle_id, session, at, text))


class HistoryReader:
    """Đọc phiên đã kết thúc bằng kết nối riêng ngoài vòng điều khiển."""

    _select = """
        SELECT s.id, o.name AS operator, v.name AS vehicle, s.started_at, s.ended_at,
               s.end_reason, TIMESTAMPDIFF(SECOND, s.started_at, s.ended_at) AS duration_s
        FROM sessions s JOIN operators o ON o.id = s.operator_id
        JOIN vehicles v ON v.id = s.vehicle_id WHERE s.ended_at IS NOT NULL
    """

    def __init__ (self, connect_args: dict):
        self ._args = connect_args

    def _read (self, session_id: str | None):
        with pymysql .connect (**self ._args, cursorclass = pymysql .cursors .DictCursor) as db:
            with db .cursor () as cursor:
                if session_id is None:
                    cursor .execute (self ._select + " ORDER BY s.started_at DESC, s.id DESC")
                    return cursor .fetchall ()
                cursor .execute (self ._select + " AND s.id = %s", (session_id,))
                row = cursor .fetchone ()
                if row is None:
                    return None
                cursor .execute ("SELECT at, text FROM events WHERE session_id = %s ORDER BY at, id",
                                 (session_id,))
                row ["events"] = cursor .fetchall ()
                return row

    async def sessions (self) -> list [dict]:
        return await asyncio .to_thread (self ._read, None)

    async def session (self, session_id: str) -> dict | None:
        return await asyncio .to_thread (self ._read, session_id)
