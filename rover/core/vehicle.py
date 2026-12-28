"""Tầng 2 – trạng thái của xe: kết nối (theo nhịp HEARTBEAT), mở / khóa xe và bộ lái (ga, lái tăng giảm mượt như xe trong game)."""

from __future__ import annotations

from dataclasses import dataclass

from rover .core .model import ArmAck, LinkState

# Ngưỡng thời gian mất kết nối (giây); quá 3.0 s không có HEARTBEAT thì coi là mất kết nối.
LINK_TIMEOUT_S: float = 3.0


class LinkMonitor:
    """Theo dõi nhịp HEARTBEAT nhận được từ xe và tính toán trạng thái kết nối theo thời gian."""

    def __init__ (self, timeout_s: float = LINK_TIMEOUT_S) -> None:
        self .timeout_s = timeout_s
        self ._last_heartbeat_time: float | None = None
        self ._heartbeat_count: int = 0

    def on_heartbeat (self, now: float) -> None:
        """Ghi nhận một HEARTBEAT của xe vừa nhận được tại thời điểm now."""
        self ._last_heartbeat_time = now
        self ._heartbeat_count += 1

    @property
    def heartbeat_count (self) -> int:
        """Số HEARTBEAT của xe đã nhận được từ lúc mở app."""
        return self ._heartbeat_count

    def seconds_since_last (self, now: float) -> float | None:
        """Số giây trôi qua từ lần cuối nhận HEARTBEAT; trả về None nếu chưa từng nhận gói nào."""
        if self ._last_heartbeat_time is None:
            return None
        return now - self ._last_heartbeat_time

    def state (self, now: float) -> LinkState:
        """Tính trạng thái kết nối: WAITING nếu chưa có gói, LOST nếu quá timeout_s, ngược lại là CONNECTED."""
        if self ._last_heartbeat_time is None:
            return LinkState .WAITING

        elapsed = now - self ._last_heartbeat_time
        # Đúng ngưỡng 3.0 s vẫn là CONNECTED; chỉ khi lớn hơn 3.0 s mới tính là LOST.
        if elapsed > self .timeout_s:
            return LinkState .LOST

        return LinkState .CONNECTED


class ArmControl:
    """Quản lý trạng thái khóa xe theo HEARTBEAT, kiểm tra điều kiện gửi lệnh mở / khóa và tạo thông báo phản hồi."""

    def __init__ (self) -> None:
        # Trạng thái khóa thật của xe lấy từ HEARTBEAT; None khi chưa nhận gói nào.
        self ._armed: bool | None = None
        # Ghi nhớ lệnh gửi gần nhất (True = mở khóa, False = khóa) để on_ack trả đúng thông báo.
        self ._last_arm_request: bool = True

    @property
    def armed (self) -> bool | None:
        """Trạng thái khóa theo HEARTBEAT gần nhất; None nếu chưa có HEARTBEAT."""
        return self ._armed

    def on_heartbeat (self, armed: bool) -> None:
        """Cập nhật trạng thái khóa của xe từ cờ armed trong HEARTBEAT."""
        self ._armed = armed

    def request (self, arm: bool, link_state: LinkState) -> tuple [bool, str]:
        """Kiểm tra có được gửi lệnh mở (arm = True) hoặc khóa (arm = False) hay không; trả (gửi?, thông báo)."""
        # Chỉ gửi lệnh khi đang kết nối xe; mất kết nối hoặc đang chờ thì chặn ngay và báo người dùng.
        if link_state != LinkState .CONNECTED:
            return (False, "Chưa kết nối xe")

        # Lưu lại loại lệnh vừa được phép gửi để đối chiếu khi xe gửi COMMAND_ACK về.
        self ._last_arm_request = arm
        action_text = "mở khóa" if arm else "khóa"
        return (True, f"Đã gửi lệnh {action_text}")

    def on_ack (self, ack: ArmAck) -> str:
        """Tạo thông báo tiếng Việt theo phản hồi COMMAND_ACK của xe cho lệnh gửi gần nhất."""
        action_text = "mở khóa" if self ._last_arm_request else "khóa"
        if ack .accepted:
            return f"Xe chấp nhận lệnh {action_text}"
        return f"Xe từ chối lệnh {action_text}"


# Giữ W / S giống đạp ga: ga tăng dần tới mức tối đa MAX_THROTTLE với tốc độ ACCEL_PER_S (0 -> hết ga trong khoảng 1.25 s).
# Đo (2026-12-12): gz_rover_ackermann ga 0.3 -> 0.83 m/s, ga 1.0 -> 2.94 m/s; gz_r1_rover ga 0.3 -> khoảng 0.8 m/s, ga 1.0 -> khoảng 2.1 m/s.
MAX_THROTTLE: float = 1.0
ACCEL_PER_S: float = 0.8
# Nhả ga: ga tự giảm về 0 với tốc độ này (xe trôi chậm dần như nhả chân ga).
COAST_DECEL_PER_S: float = 1.5
# Đang chạy một chiều mà bấm chiều ngược lại (ví dụ đang tiến bấm S): phanh về 0 nhanh hơn rồi mới đổi chiều.
REVERSE_BRAKE_PER_S: float = 3.0
# Bước thời gian lớn nhất cho một lần update: nếu app bị khựng lâu, ga không nhảy vọt trong một vòng.
MAX_DT_S: float = 0.2


@dataclass (frozen = True)
class VehicleProfile:
    """Thông số lái riêng của từng loại xe. Cần vì cùng một mức lái (kênh y của MANUAL_CONTROL) có nghĩa khác nhau:
    xe vi sai hiểu là tốc độ quay, xe ackermann hiểu là góc bẻ bánh trước. HEARTBEAT của cả hai đều báo GROUND_ROVER,
    nên app không tự phân biệt được: người dùng chọn khi chạy (python -m rover <tên hồ sơ>)."""

    name: str                # tên hồ sơ, cũng là tham số dòng lệnh
    sim_target: str          # lệnh make của PX4 bật đúng xe này
    max_steer: float         # mức lái tối đa khi giữ A / D, trong (0, 1]
    steer_rate_per_s: float  # tốc độ đánh lái / trả lái (đơn vị lái mỗi giây)


PROFILES: dict [str, VehicleProfile] = {
    # Xe lái như ô tô: bánh trước bẻ lái tối đa 30 độ, không quay tại chỗ được.
    # Đo (2026-12-12), ga 0.5: lái 0.15 -> 0.24 rad/s, 0.5 -> 0.72 rad/s, 1.0 -> 1.31 rad/s (bán kính khoảng 1 m); đứng yên lái 1.0 -> không quay.
    # Lái tối đa 1.0 (bẻ hết lái như ô tô); 0.5 giây từ thẳng tới hết lái.
    "ackermann": VehicleProfile ("ackermann", "gz_rover_ackermann", max_steer = 1.0, steer_rate_per_s = 2.0),
    # Xe vi sai (như xe tăng), quay tại chỗ được.
    # Đo (2026-12-12), quay tại chỗ: lái 0.5 -> 3.5 rad/s, 0.25 -> 2.3 rad/s, 0.15 -> 1.5 rad/s (khoảng 87 độ/s).
    # Lái tối đa 0.15: mức lớn hơn quay quá nhanh, khó dừng đúng hướng.
    "r1": VehicleProfile ("r1", "gz_r1_rover", max_steer = 0.15, steer_rate_per_s = 2.5),
}
# Hồ sơ khi chạy python -m rover không kèm tham số: xe ackermann vì lái giống ô tô nhất.
DEFAULT_PROFILE: str = "ackermann"


def _approach (current: float, target: float, rate_per_s: float, dt: float) -> float:
    """Đưa current tiến về target, mỗi giây thay đổi tối đa rate_per_s; không vượt quá target."""
    step = rate_per_s * dt
    if current < target:
        return min (current + step, target)
    return max (current - step, target)


class DriveController:
    """Bộ lái kiểu game: nhận phím đang giữ mỗi vòng lặp, trả mức (ga, lái) trong [-1, 1] để gửi cho xe.

    - Giữ W / S: ga tăng dần như đạp ga (tiến / lùi), tới MAX_THROTTLE. Nhả: ga giảm dần về 0.
    - Đang tiến mà giữ S (hoặc ngược lại): phanh về 0 nhanh rồi mới chạy chiều kia, giống xe trong game.
    - Giữ A / D: đánh lái dần sang trái / phải tới mức tối đa của hồ sơ xe; nhả thì trả lái về thẳng. Giữ W + A thì vừa tiến vừa rẽ.
    - Giữ Space: phanh, ga và lái về 0 ngay lập tức.
    Lớp này không đọc đồng hồ: app truyền dt (số giây từ vòng trước) để test kiểm được chính xác.
    """

    def __init__ (self, profile: VehicleProfile = PROFILES [DEFAULT_PROFILE], max_reverse: float = MAX_THROTTLE) -> None:
        self .profile = profile
        self ._max_reverse = max_reverse
        self ._throttle: float = 0.0  # dương là tiến, âm là lùi
        self ._steer: float = 0.0     # dương là rẽ phải, âm là rẽ trái
        self ._braking: bool = False

    @property
    def braking (self) -> bool:
        """True nếu ở vòng update gần nhất người lái đang giữ phanh."""
        return self ._braking

    def start (self, throttle: float, steer: float) -> None:
        """Bắt đầu từ mức ga, lái đang có (chuyển từ cần gạt sang phím), để xe không giật."""
        self ._throttle = throttle
        self ._steer = steer

    def stop (self) -> None:
        """Dừng ngay: ga và lái về 0 (dùng khi phanh khẩn, mất kết nối hoặc xe bị khóa)."""
        self ._throttle = 0.0
        self ._steer = 0.0

    def update (self, throttle_dir: int, steer_dir: int, brake: bool, dt: float) -> None:
        """Cập nhật ga và lái sau dt giây.

        throttle_dir: +1 đang giữ W, -1 đang giữ S, 0 không giữ (hoặc giữ cả hai).
        steer_dir   : +1 đang giữ D, -1 đang giữ A, 0 không giữ (hoặc giữ cả hai).
        brake       : True nếu đang giữ Space.
        """
        dt = max (0.0, min (dt, MAX_DT_S))
        self ._braking = brake
        if brake:
            self .stop ()
            return

        target = MAX_THROTTLE if throttle_dir > 0 else -self ._max_reverse if throttle_dir < 0 else 0.0
        if throttle_dir == 0:
            # Nhả ga: trôi chậm dần về 0.
            self ._throttle = _approach (self ._throttle, 0.0, COAST_DECEL_PER_S, dt)
        elif self ._throttle * target < 0:
            # Đang chạy ngược chiều phím đang giữ: phanh về 0 trước, vòng sau mới tăng ga chiều mới.
            self ._throttle = _approach (self ._throttle, 0.0, REVERSE_BRAKE_PER_S, dt)
        else:
            # Đang giữ ga cùng chiều: tăng dần.
            self ._throttle = _approach (self ._throttle, target, ACCEL_PER_S, dt)

        self ._steer = _approach (self ._steer, steer_dir * self .profile .max_steer, self .profile .steer_rate_per_s, dt)

    def setpoint (self) -> tuple [float, float]:
        """Mức (ga, lái) hiện tại để gửi cho xe qua VehicleLink .send_drive."""
        return (self ._throttle, self ._steer)
