"""Kênh xe cho bản web: như MavlinkVehicleLink của app pygame, thêm tốc độ và vị trí GPS.

Lý do lấy tốc độ: tốc độ trong LOCAL_POSITION_NED là số PX4 ước lượng. Xe mô phỏng tăng tốc và phanh gần như tức thời nên số này
sai nhiều: xe chạy 3,0 m/s báo tới 4,3; xe đã dừng còn báo khoảng 3 m/s trong 2 giây. Tốc độ GPS lệch không quá 0,1 m/s
khi xe chạy đều hoặc đứng yên (đo so với Gazebo, 2026-12-28).
Lý do lấy vị trí: xem docs/agile/user-stories/US-09.txt mục 3.
"""

import math

from rover .core .model import GpsPosition, GpsSpeed
from rover .drivers .mavlink import MavlinkVehicleLink

FIX_3D = 3
UNKNOWN = 65535
EARTH_RADIUS = 6371000.0


class WebVehicleLink (MavlinkVehicleLink):
    """Trả thêm GpsPosition, GpsSpeed mỗi khi có gói GPS_RAW_INT mới."""

    def __init__ (self, url: str) -> None:
        super () .__init__ (url)
        self ._last_gps = None
        self ._origin: tuple [int, int] | None = None  # lần đầu GPS bắt được vị trí; giữ nguyên tới khi tắt máy chủ

    def poll (self) -> list:
        events = super () .poll ()
        gps = self .conn .messages .get ("GPS_RAW_INT")  # pymavlink giữ sẵn gói mới nhất của từng loại
        if gps is not None and gps is not self ._last_gps:
            self ._last_gps = gps
            if gps .fix_type >= FIX_3D:
                events .append (self ._position (gps .lat, gps .lon))
                if gps .vel != UNKNOWN:
                    events .append (GpsSpeed (gps .vel / 100))
        return events

    def _position (self, lat: int, lon: int) -> GpsPosition:
        """Đổi vĩ độ, kinh độ (độ x 1e7) ra mét. Coi mặt đất quanh điểm gốc là phẳng, đủ đúng trong phạm vi vài km."""
        if self ._origin is None:
            self ._origin = (lat, lon)
        north, east = (math .radians ((now - start) / 1e7) * EARTH_RADIUS for now, start in zip ((lat, lon), self ._origin))
        return GpsPosition (north, east * math .cos (math .radians (self ._origin [0] / 1e7)))
