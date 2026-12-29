"""Ghi lịch sử lái vào MySQL. Lái xe không bao giờ phải chờ MySQL: Model chỉ bỏ việc vào hàng đợi, một luồng riêng ghi dần.
MySQL lỗi thì hàng đợi giữ lại, cứ 5 giây thử kết nối lại rồi ghi bù. Hàng đợi đầy thì bỏ việc mới, xe vẫn lái bình thường."""

import datetime
import os
import queue
import threading
import time
import uuid

import pymysql

RETRY_S = 5.0
MAX_WAITING = 10000


def settings () -> dict:
    """Thông tin kết nối; đổi bằng biến môi trường ROVER_DB_*."""
    return {
        "unix_socket": os .environ .get ("ROVER_DB_SOCKET"),
        "host": os .environ .get ("ROVER_DB_HOST", "127.0.0.1"),
        "port": int (os .environ .get ("ROVER_DB_PORT", "3306")),
        "user": os .environ .get ("ROVER_DB_USER", "rover"),
        "password": os .environ .get ("ROVER_DB_PASSWORD", ""),
        "database": os .environ .get ("ROVER_DB_NAME", "rover_spike3"),
        "connect_timeout": 3, "read_timeout": 5, "write_timeout": 5,
    }


class VehicleHistory:
    """Lịch sử của một xe; Model gọi ba hàm dưới đây. Không hàm nào chờ hay báo lỗi ra ngoài."""

    def __init__ (self, writer: "HistoryWriter", vehicle: str, profile: str) -> None:
        self ._writer = writer
        self ._vehicle = (vehicle, profile)
        self ._session: str | None = None

    def session_started (self, operator: str) -> None:
        self ._session = uuid .uuid4 () .hex
        self ._writer .put ("start", self ._vehicle, self ._session, operator)

    @property
    def dropped (self):
        return self ._writer .dropped

    def session_ended (self, reason: str) -> None:
        self ._writer .put ("end", self ._vehicle, self ._session, reason [:100])
        self ._session = None

    def event (self, text: str) -> None:
        if self ._session is None:
            return
        self ._writer .put ("event", self ._vehicle, self ._session, text [:255])


class HistoryWriter:
    """Hàng đợi và luồng ghi MySQL."""

    def __init__ (self, connect_args: dict, retry_s: float = RETRY_S, max_waiting: int = MAX_WAITING) -> None:
        self ._args = connect_args
        self ._retry_s = retry_s
        self ._queue: queue .Queue = queue .Queue (max_waiting)
        self ._stopping = threading .Event ()
        self ._connection = None
        self ._last_message = ""
        self .dropped = 0
        self ._thread = threading .Thread (target = self ._run, name = "mysql", daemon = True)
        self ._thread .start ()

    def put (self, kind: str, vehicle: tuple, session: str | None, text: str) -> None:
        """Ghi giờ ngay lúc xảy ra, để ghi bù muộn vẫn đúng giờ."""
        try:
            self ._queue .put_nowait ((kind, vehicle, session, text, datetime .datetime .now (), uuid .uuid4 () .hex))
        except queue .Full:
            self .dropped += 1

    def close (self, timeout: float = 2.0) -> None:
        """Ghi nốt phần còn lại, chờ tối đa timeout giây."""
        self ._stopping .set ()
        self ._thread .join (timeout)
        left = self ._queue .qsize () + self .dropped
        if left or self ._thread .is_alive ():
            print (f"[MySQL] tắt khi còn khoảng {max (left, 1)} dòng chưa ghi được", flush = True)

    def _run (self) -> None:
        item = None
        while True:
            try:
                if item is None:
                    item = self ._queue .get (timeout = 0.2)
                self ._connect ()
                self ._write (*item)
                self ._connection .commit ()
                item = None
            except queue .Empty:
                if self ._stopping .is_set ():
                    self ._disconnect ()
                    return
            except (pymysql .err .DataError, pymysql .err .IntegrityError) as error:
                # Dòng này có thử lại cũng hỏng: bỏ nó, để không chặn các dòng sau.
                self .dropped += 1
                self ._disconnect ()
                print (f"[MySQL] bỏ một dòng: {error}", flush = True)
                item = None
            except Exception as error:
                self ._disconnect ()
                self ._say (f"lỗi, vẫn lái được, sẽ thử lại: {error}")
                if self ._stopping .wait (self ._retry_s):
                    if item is not None:
                        self .dropped += 1
                    return

    def _connect (self) -> None:
        if self ._connection is None:
            self ._connection = pymysql .connect (charset = "utf8mb4", **self ._args)
            waiting = self ._queue .qsize ()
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

    def _write (self, kind: str, vehicle: tuple, session: str | None, text: str, at: datetime .datetime, key: str) -> None:
        with self ._connection .cursor () as cursor:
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
                cursor .execute ("INSERT INTO events (vehicle_id, session_id, at, text, event_key) VALUES (%s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE id = id", (vehicle_id, session, at, text, key))
