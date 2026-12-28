"""Tầng 2 – kiểu dữ liệu dùng chung cho mọi tầng: trạng thái kết nối, hành động người dùng, thông tin xe và các sự kiện driver trả về. File này chỉ định nghĩa kiểu, không có xử lý (hợp đồng API: docs/diagrams/class/class.txt)."""

# Cho phép ghi kiểu ở dạng chuỗi được đánh giá muộn, không cần đúng thứ tự khai báo.
from __future__ import annotations

# dataclass: khai báo lớp chỉ để chứa dữ liệu; Python tự sinh hàm khởi tạo, hàm so sánh == và hàm in ra chuỗi.
from dataclasses import dataclass
# Enum: tập hằng số có tên; khác enum trong C ở chỗ mỗi giá trị là một đối tượng, in ra được tên. auto () tự đánh số, vì code chỉ so sánh theo tên, không dùng con số.
from enum import Enum, auto


class LinkState (Enum):
    """Trạng thái kết nối với xe, do LinkMonitor (US-02) tính từ thời điểm nhận HEARTBEAT."""

    WAITING = auto ()    # chưa nhận HEARTBEAT nào của xe từ lúc mở app
    CONNECTED = auto ()  # HEARTBEAT cuối cách hiện tại không quá 3 s
    LOST = auto ()       # đã từng nhận HEARTBEAT, nhưng quá 3 s chưa có HEARTBEAT mới


class Action (Enum):
    """Việc người dùng muốn làm khi VỪA BẤM một phím (mỗi lần bấm một hành động), đổi từ tên phím bằng view .action_for. Các phím lái W / S / A / D và Space không nằm ở đây vì chúng có tác dụng trong suốt thời gian GIỮ phím (đọc từ InputState .held)."""

    QUIT = auto ()            # thoát app
    ARM = auto ()             # mở khóa xe
    DISARM = auto ()          # khóa xe
    EMERGENCY_STOP = auto ()  # dừng khẩn cấp: về ga 0 ngay và gửi lệnh khóa xe


@dataclass (frozen = True)
class InputState:
    """Trạng thái bàn phím trong MỘT vòng lặp, do Screen .read_input () trả về. Tên phím viết thường: "w", "a", "1", "space"...

    Hai cách đọc phím khác nhau, giống trong game:
    - held   : các phím ĐANG GIỮ tại thời điểm đọc -> dùng cho lái (giữ W thì xe còn chạy, nhả ra thì giảm ga).
    - pressed: các phím VỪA BẤM XUỐNG từ lần đọc trước, theo đúng thứ tự -> dùng cho lệnh một lần (R, F, X, Q).
    """

    held: frozenset [str] = frozenset ()
    pressed: tuple [str, ...] = ()
    closed: bool = False  # True khi người dùng bấm nút đóng cửa sổ


@dataclass (frozen = True)
class VehicleInfo:
    """Thông tin cơ bản của một xe, đọc từ HEARTBEAT. frozen = True nghĩa là tạo xong thì không sửa được các trường, tránh vô tình thay đổi thông tin xe ở chỗ khác trong chương trình."""

    system_id: int      # số hiệu của xe trên mạng MAVLink, lấy từ phần đầu (header) của gói
    component_id: int   # số hiệu của bộ phận gửi gói trong xe; 1 là autopilot
    autopilot: str      # tên loại firmware, ví dụ "PX4"
    vehicle_type: str   # tên loại thiết bị, ví dụ "GROUND_ROVER"


@dataclass (frozen = True)
class Heartbeat:
    """Một HEARTBEAT của xe đã được driver giải mã. Ngoài cờ armed đã tách sẵn, giữ nguyên các trường số gốc để hiện thô lên màn hình. frozen = True: tạo xong thì không sửa được."""

    info: VehicleInfo        # thông tin xe (system_id, component_id, autopilot, vehicle_type)
    armed: bool              # True nếu bit MAV_MODE_FLAG_SAFETY_ARMED (128) trong base_mode đang bật
    base_mode: int = 0       # trường base_mode gốc: các cờ MAV_MODE_FLAG
    custom_mode: int = 0     # trường custom_mode gốc: chế độ riêng của PX4 (main mode ở byte 2, sub mode ở byte 3)
    system_status: int = 0   # trường system_status gốc: MAV_STATE (3 = STANDBY, 4 = ACTIVE...)


@dataclass (frozen = True)
class ArmAck:
    """Xe trả lời lệnh mở / khóa (COMMAND_ACK của lệnh MAV_CMD_COMPONENT_ARM_DISARM = 400), do driver giải mã."""

    accepted: bool  # True nếu result = MAV_RESULT_ACCEPTED (0)
    result: int = 0  # trường result gốc: MAV_RESULT (0 ACCEPTED, 1 TEMPORARILY_REJECTED, 2 DENIED, 4 FAILED...)


@dataclass (frozen = True)
class LocalPosition:
    """Gói LOCAL_POSITION_NED của xe: vị trí và vận tốc trong hệ tọa độ cục bộ (Bắc, Đông, Xuống), đơn vị m và m/s, giữ nguyên giá trị gốc."""

    x: float   # hướng Bắc (m)
    y: float   # hướng Đông (m)
    z: float   # hướng Xuống (m)
    vx: float  # vận tốc hướng Bắc (m/s)
    vy: float  # vận tốc hướng Đông (m/s)
    vz: float  # vận tốc hướng Xuống (m/s)


@dataclass (frozen = True)
class Attitude:
    """Gói ATTITUDE của xe: góc và tốc độ quay quanh trục đứng, đơn vị rad và rad/s, giữ nguyên giá trị gốc."""

    roll: float      # góc lăn (rad)
    pitch: float     # góc chúc (rad)
    yaw: float       # góc hướng (rad), 0 là hướng Bắc, dương là quay phải
    yawspeed: float  # tốc độ quay hướng (rad/s)


@dataclass (frozen = True)
class GpsSpeed:
    """Tốc độ mặt đất do GPS đo (m/s)."""

    speed: float


@dataclass (frozen = True)
class GpsPosition:
    """Vị trí do GPS đo, tính bằng mét so với một điểm gốc cố định của xe. Gốc này khác gốc của LocalPosition."""

    x: float  # hướng Bắc (m)
    y: float  # hướng Đông (m)


# Kiểu của mỗi phần tử mà VehicleLink .poll () trả về.
VehicleEvent = Heartbeat | ArmAck | LocalPosition | Attitude | GpsSpeed | GpsPosition
