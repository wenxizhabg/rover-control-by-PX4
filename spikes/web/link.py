"""Kênh xe cho bản web: như MavlinkVehicleLink của app pygame, thêm tốc độ GPS.

Lý do: tốc độ trong LOCAL_POSITION_NED là số PX4 ước lượng. Xe mô phỏng tăng tốc và phanh gần như tức thời nên số này
sai nhiều: xe chạy 3,0 m/s báo tới 4,3; xe đã dừng còn báo khoảng 3 m/s trong 2 giây. Tốc độ GPS lệch không quá 0,1 m/s
khi xe chạy đều hoặc đứng yên (đo so với Gazebo, 2026-12-28).
"""

from dataclasses import dataclass

from rover .drivers .mavlink import MavlinkVehicleLink

FIX_3D = 3
UNKNOWN = 65535


@dataclass (frozen = True)
class GpsSpeed:
    """Tốc độ mặt đất do GPS đo (m/s)."""

    speed: float


class WebVehicleLink (MavlinkVehicleLink):
    """Trả thêm GpsSpeed mỗi khi có gói GPS_RAW_INT mới."""

    def __init__ (self, url: str) -> None:
        super () .__init__ (url)
        self ._last_gps = None

    def poll (self) -> list:
        events = super () .poll ()
        gps = self .conn .messages .get ("GPS_RAW_INT")  # pymavlink giữ sẵn gói mới nhất của từng loại
        if gps is not None and gps is not self ._last_gps:
            self ._last_gps = gps
            if gps .fix_type >= FIX_3D and gps .vel != UNKNOWN:
                events .append (GpsSpeed (gps .vel / 100))
        return events
