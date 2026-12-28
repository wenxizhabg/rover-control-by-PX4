"""Đọc lịch sử lái từ MySQL. Mỗi lần đọc mở một kết nối riêng, không dùng chung với luồng ghi; hàm ở đây phải chờ MySQL nên không gọi trong vòng lặp lái."""

import contextlib
import datetime

import pymysql

SESSION_SQL = """SELECT s.id, o.name, v.name, s.started_at, s.ended_at, s.end_reason
FROM sessions s JOIN operators o ON o.id = s.operator_id JOIN vehicles v ON v.id = s.vehicle_id"""


def _session (row: tuple) -> dict:
    id, operator, vehicle, started, ended, reason = row
    return {
        "id": id, "operator": operator, "vehicle": vehicle, "started_at": started .isoformat (timespec = "seconds"),
        "duration_s": None if ended is None else _seconds (started, ended), "end_reason": reason,
    }


def _seconds (started: datetime .datetime, at: datetime .datetime) -> float:
    return round ((at - started) .total_seconds (), 3)


class HistoryReader:
    """Danh sách lần lái và dữ liệu của một lần lái. MySQL lỗi thì báo lỗi của pymysql ra ngoài."""

    def __init__ (self, connect_args: dict) -> None:
        self ._args = connect_args

    def list_sessions (self, limit: int = 50) -> list [dict]:
        """Các lần lái gần nhất, lần mới nhất trước."""
        with self ._cursor () as cursor:
            cursor .execute (f"{SESSION_SQL} ORDER BY s.started_at DESC LIMIT %s", (limit,))
            return [_session (row) for row in cursor .fetchall ()]

    def load_session (self, id: str) -> dict | None:
        """Một lần lái kèm đường chạy và nhật ký, thời gian tính bằng giây từ lúc bắt đầu; không có thì trả None."""
        with self ._cursor () as cursor:
            cursor .execute (f"{SESSION_SQL} WHERE s.id = %s", (id,))
            row = cursor .fetchone ()
            if row is None:
                return None
            started = row [3]
            cursor .execute ("SELECT at, x, y, heading, speed FROM track_points WHERE session_id = %s ORDER BY at, id", (id,))
            points = [[_seconds (started, at), x, y, heading, speed] for at, x, y, heading, speed in cursor .fetchall ()]
            cursor .execute ("SELECT at, text FROM events WHERE session_id = %s ORDER BY at, id", (id,))
            events = [[_seconds (started, at), text] for at, text in cursor .fetchall ()]
        return {"session": _session (row), "points": points, "events": events}

    @contextlib .contextmanager
    def _cursor (self):
        with contextlib .closing (pymysql .connect (charset = "utf8mb4", **self ._args)) as connection:
            with connection .cursor () as cursor:
                yield cursor
