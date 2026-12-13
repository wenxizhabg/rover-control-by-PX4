"""Tầng 2 – giao diện người dùng: đổi phím thành hành động, ghi nhật ký sự kiện và dựng các dòng chữ của màn hình.

Màn hình hiện số liệu THÔ: giá trị nhận từ xe (HEARTBEAT, LOCAL_POSITION_NED, ATTITUDE, COMMAND_ACK) và giá trị app gửi đi
(MANUAL_CONTROL) in ra gần như nguyên bản, chỉ định dạng số cho thẳng cột; không đổi thành nhãn, màu hay hình vẽ.
File này không vẽ: driver ở tầng 4 (drivers/screen.py) chỉ in các dòng chữ này ra cửa sổ.
"""

from collections import deque
from dataclasses import dataclass, field

from rover .core .model import Action, Attitude, Heartbeat, LinkState, LocalPosition

# Phím bấm một lần -> hành động (tên phím viết thường, xem InputState).
KEY_BINDINGS: list [tuple [str, Action]] = [
    ("r", Action .ARM),
    ("f", Action .DISARM),
    ("x", Action .EMERGENCY_STOP),
    ("q", Action .QUIT),
]

# Dòng nhắc phím ở cuối màn hình. Phím lái có tác dụng khi GIỮ, phím lệnh có tác dụng mỗi lần BẤM.
KEY_HINT = "GIỮ W/S tiến/lùi  A/D rẽ  Space phanh | BẤM R mở khóa  F khóa  X dừng khẩn  Q thoát"

# Số dòng nhật ký giữ lại trên màn hình (dòng cũ nhất bị đẩy ra khi có dòng mới).
LOG_LINES: int = 8

# Độ rộng đường kẻ ngang giữa các phần.
_RULE = "-" * 96


def action_for (key: str | None) -> Action | None:
    """Trả hành động của phím vừa bấm, không phân biệt chữ hoa hay chữ thường; phím không có trong KEY_BINDINGS trả None."""
    if key is None:
        return None

    normalized_key = key .lower ()
    for bound_key, action in KEY_BINDINGS:
        if normalized_key == bound_key:
            return action
    return None


class EventLog:
    """Nhật ký sự kiện: giữ LOG_LINES dòng gần nhất kèm thời điểm. Khác bảng thông báo cũ (mỗi lúc một dòng, phải giữ 0.5 s),
    nhật ký giữ lại nhiều dòng một lúc nên người vận hành đọc kịp mà không cần hẹn giờ."""

    def __init__ (self, size: int = LOG_LINES) -> None:
        self ._entries: deque [tuple [float, str]] = deque (maxlen = size)

    def add (self, now: float, text: str) -> None:
        """Ghi một dòng tại thời điểm now (giây, theo đồng hồ của app)."""
        self ._entries .append ((now, text))

    def entries (self) -> list [tuple [float, str]]:
        """Các dòng đang giữ, cũ nhất trước."""
        return list (self ._entries)


@dataclass
class Snapshot:
    """Toàn bộ số liệu thô của một khung hình; app gom lại, render đổi thành dòng chữ."""

    elapsed: float = 0.0                               # số giây từ lúc mở app
    profile: str = ""                                  # tên hồ sơ xe đang dùng (ackermann, r1)
    packets: int = 0                                   # tổng số gói MAVLink đã nhận
    link_state: LinkState = LinkState .WAITING
    heartbeat_count: int = 0
    heartbeat_age: float | None = None                 # số giây từ HEARTBEAT cuối; None nếu chưa nhận
    heartbeat: Heartbeat | None = None                 # HEARTBEAT cuối của xe
    position: LocalPosition | None = None              # LOCAL_POSITION_NED cuối
    attitude: Attitude | None = None                   # ATTITUDE cuối
    held: frozenset [str] = frozenset ()               # phím lái đang giữ
    braking: bool = False
    emergency: bool = False                            # đang chốt dừng khẩn (chờ bấm R)
    forward: float = 0.0                               # mức ga đang gửi trong MANUAL_CONTROL, [-1, 1]
    turn: float = 0.0                                  # mức lái đang gửi trong MANUAL_CONTROL, [-1, 1]
    sending: bool = False                              # True nếu vòng này có gửi MANUAL_CONTROL (chỉ gửi khi CONNECTED)
    log: list [tuple [float, str]] = field (default_factory = list)


def _link_lines (snap: Snapshot) -> list [str]:
    """Phần kết nối và HEARTBEAT: in thẳng các trường gốc của gói."""
    age = "-" if snap .heartbeat_age is None else f"{snap .heartbeat_age:.2f} s"
    lines = [f"KẾT NỐI    {snap .link_state .name:<10} gói={snap .packets}  heartbeat={snap .heartbeat_count}  lần cuối={age}"]

    hb = snap .heartbeat
    if hb is None:
        lines .append ("HEARTBEAT  -")
        lines .append ("")
    else:
        info = hb .info
        lines .append (f"HEARTBEAT  sys={info .system_id} comp={info .component_id} autopilot={info .autopilot} type={info .vehicle_type}")
        lines .append (
            f"           base_mode={hb .base_mode} ({hb .base_mode:#010b}) armed={int (hb .armed)}"
            f"  custom_mode={hb .custom_mode:#010x}  system_status={hb .system_status}"
        )
    return lines


def _telemetry_lines (snap: Snapshot) -> list [str]:
    """Phần vị trí và tư thế: giá trị gốc của LOCAL_POSITION_NED (m, m/s) và ATTITUDE (rad, rad/s)."""
    pos = snap .position
    att = snap .attitude
    pos_line = "VỊ TRÍ     -" if pos is None else (
        f"VỊ TRÍ     x={pos .x:+8.3f} y={pos .y:+8.3f} z={pos .z:+7.3f} m"
        f"   vx={pos .vx:+6.3f} vy={pos .vy:+6.3f} vz={pos .vz:+6.3f} m/s"
    )
    att_line = "TƯ THẾ     -" if att is None else (
        f"TƯ THẾ     roll={att .roll:+6.3f} pitch={att .pitch:+6.3f} yaw={att .yaw:+6.3f} rad"
        f"   yawspeed={att .yawspeed:+6.3f} rad/s"
    )
    return [pos_line, att_line]


def _drive_lines (snap: Snapshot) -> list [str]:
    """Phần điều khiển: phím đang giữ, trạng thái bộ lái và đúng giá trị đang gửi cho xe."""
    held = " " .join (sorted (snap .held)) or "-"
    send = (
        f"GỬI        send_drive (forward={snap .forward:+.3f}, turn={snap .turn:+.3f})"
        if snap .sending
        else "GỬI        - (chỉ gửi MANUAL_CONTROL khi CONNECTED)"
    )
    return [
        f"PHÍM       giữ=[{held}]  phanh={int (snap .braking)}  dừng_khẩn={int (snap .emergency)}",
        send,
    ]


def render (snap: Snapshot) -> list [str]:
    """Dựng toàn bộ màn hình thành các dòng chữ, theo thứ tự: tiêu đề, kết nối, telemetry, điều khiển, nhật ký, phím."""
    title = f"ROVER CONTROL  –  PX4 qua MAVLink, UDP 14540  –  hồ sơ xe: {snap .profile}"
    lines = [f"{title:<84}t={snap .elapsed:8.1f} s", _RULE]
    lines .extend (_link_lines (snap))
    lines .extend (_telemetry_lines (snap))
    lines .append (_RULE)
    lines .extend (_drive_lines (snap))
    lines .append (_RULE)
    lines .append ("NHẬT KÝ")
    log_rows = [f"  {at:8.2f}  {text}" for at, text in snap .log]
    # Luôn chiếm đủ LOG_LINES dòng để phần dưới không nhảy lên xuống khi nhật ký còn ít.
    log_rows .extend ([""] * (LOG_LINES - len (log_rows)))
    lines .extend (log_rows)
    lines .append (_RULE)
    lines .append (KEY_HINT)
    return lines
