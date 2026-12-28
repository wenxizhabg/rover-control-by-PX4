"""Tầng 3 – trừu tượng: các interface giữa tầng ứng dụng và driver (VehicleLink, DriveHistory, CameraSource, Screen, Clock). Giống HAL trên STM32: RoverApp gọi các hàm ở đây mà không biết bên dưới là MAVLink, pygame hay đồng hồ thật; test truyền vào bản giả lập. File này chỉ có chữ ký hàm, không có xử lý."""

# Cho phép ghi kiểu ở dạng chuỗi được đánh giá muộn (ví dụ list [VehicleEvent]) mà không cần đúng thứ tự khai báo.
from __future__ import annotations

# Protocol: khai báo interface chỉ gồm chữ ký hàm. Lớp nào có đủ các hàm đúng tên và tham số thì dùng thay được, không cần kế thừa; giống một struct gồm các con trỏ hàm trong C.
from typing import Protocol

from rover .core .model import InputState, VehicleEvent


class VehicleLink (Protocol):
    """Kênh nói chuyện với xe. Hiện thực thật: MavlinkVehicleLink (US-02/T2, US-03a/T2, US-03b/T2); giả lập trong test: FakeVehicleLink."""

    def poll (self) -> list [VehicleEvent]:
        """Đọc mọi gói đang chờ, không chờ gói mới; chỉ trả gói của xe (bỏ HEARTBEAT autopilot = INVALID như QGroundControl): Heartbeat, ArmAck, LocalPosition, Attitude, GpsSpeed, GpsPosition; không có gói nào thì trả danh sách rỗng."""
        ...

    @property
    def packets_received (self) -> int:
        """Tổng số gói MAVLink đã nhận từ lúc mở cổng (mọi loại, kể cả gói không phải của xe)."""
        ...

    def send_arm (self, arm: bool) -> None:
        """Gửi lệnh mở khóa (arm = True) hoặc khóa (arm = False) tới xe đã thấy gần nhất; xe trả lời sau, qua ArmAck trong poll ()."""
        ...

    def send_drive (self, forward: float, turn: float) -> None:
        """Gửi mức lái tới xe đã thấy gần nhất: forward trong [-1, 1] (dương là tiến, âm là lùi), turn trong [-1, 1] (dương là quay phải, âm là quay trái); chưa thấy xe thì không gửi. Phải gửi đều đặn, xe chỉ chạy khi đang ở chế độ Manual và đã mở khóa."""
        ...

    def send_manual_mode (self) -> None:
        """Yêu cầu xe đã thấy gần nhất chuyển sang chế độ Manual để nhận lệnh lái; chưa thấy xe thì không gửi."""
        ...

    def close (self) -> None:
        """Đóng cổng kết nối."""
        ...


class DriveHistory (Protocol):
    """Nơi lưu lịch sử lái của một xe. Model gọi các hàm này trong vòng lặp lái nên không hàm nào được chờ hay báo lỗi ra ngoài. Hiện thực thật: VehicleHistory (drivers/mysql_history.py); không lưu: NoHistory (core/vehicle_model.py)."""

    def session_started (self, operator: str) -> None:
        """Bắt đầu một lần lái của người tên operator."""
        ...

    def session_ended (self, reason: str) -> None:
        """Kết thúc lần lái đang mở, kèm lý do."""
        ...

    def event (self, text: str) -> None:
        """Một dòng nhật ký; có thể xảy ra khi không có ai lái."""
        ...

    def track (self, x: float, y: float, heading: float, speed: float | None) -> None:
        """Một điểm đường chạy: x hướng Bắc, y hướng Đông (m), cùng một gốc trong cả lần lái; heading (rad), 0 là Bắc, tăng theo chiều kim đồng hồ; speed (m/s), None là không biết."""
        ...


class CameraSource (Protocol):
    """Nguồn hình của một xe. Hiện thực thật: GazeboCamera (drivers/gazebo_camera.py)."""

    fps: int  # số hình / giây đang chọn

    def set_fps (self, fps: int) -> bool:
        """Đổi số hình / giây; trả False nếu không phải mức cho phép."""
        ...

    async def start (self) -> None:
        """Bắt đầu lấy hình (khi có người xem đầu tiên)."""
        ...

    async def stop (self) -> None:
        """Ngừng lấy hình (khi hết người xem); gọi khi chưa chạy cũng không lỗi."""
        ...

    async def next_frame (self, after: float) -> tuple [float, bytes]:
        """Chờ hình mới hơn thời điểm after; trả (thời điểm vẽ xong, ảnh JPEG)."""
        ...


class Screen (Protocol):
    """Cửa sổ hiển thị và bàn phím. Hiện thực thật: PygameScreen (drivers/screen.py); giả lập trong test: FakeScreen."""

    def read_input (self) -> InputState:
        """Đọc bàn phím một lần: phím đang giữ, phím vừa bấm từ lần đọc trước, và người dùng có đóng cửa sổ không. Hàm này cũng giữ nhịp vòng lặp (khoảng 30 vòng / giây)."""
        ...

    def draw (self, lines: list [str]) -> None:
        """Xóa và vẽ lại toàn bộ cửa sổ bằng các dòng chữ lines (font đơn cách, mỗi phần tử một dòng)."""
        ...

    def close (self) -> None:
        """Đóng cửa sổ; gọi nhiều lần không gây lỗi."""
        ...


class Clock (Protocol):
    """Đồng hồ. Hiện thực thật: SystemClock (drivers/screen.py); giả lập trong test: FakeClock."""

    def now (self) -> float:
        """Thời điểm hiện tại tính bằng giây, chỉ tăng (không lùi khi đổi giờ hệ thống)."""
        ...