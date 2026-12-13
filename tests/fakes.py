"""Giả lập tầng 3 dùng trong test: màn hình, đồng hồ và kênh xe, để kiểm RoverApp mà không cần cửa sổ thật hay xe thật."""

from rover .core .model import InputState, VehicleEvent


class FakeClock:
    """Đồng hồ giả lập có thể tăng thời gian theo yêu cầu."""

    def __init__ (self, start: float = 0.0) -> None:
        self ._time = start

    def now (self) -> float:
        """Trả thời gian giả lập hiện tại."""
        return self ._time

    def advance (self, seconds: float) -> None:
        """Tăng thời gian giả lập."""
        self ._time += seconds


class FakeScreen:
    """Màn hình giả lập: trả lần lượt các InputState đã xếp sẵn và lưu các dòng chữ cuối cùng được vẽ."""

    def __init__ (self, inputs: list [InputState] | None = None) -> None:
        self ._inputs = list (inputs or [])
        self .lines: list [str] = []
        self .closed = False

    def read_input (self) -> InputState:
        """Trả InputState kế tiếp; hết danh sách thì trả trạng thái không có phím nào."""
        if not self ._inputs:
            return InputState ()
        return self ._inputs .pop (0)

    def draw (self, lines: list [str]) -> None:
        """Lưu khung cuối cùng được yêu cầu vẽ để test kiểm tra."""
        self .lines = list (lines)

    def text (self) -> str:
        """Toàn bộ khung cuối nối thành một chuỗi, để test tìm chữ cho gọn."""
        return "\n" .join (self .lines)

    def close (self) -> None:
        """Đánh dấu màn hình giả lập đã được đóng."""
        self .closed = True


def press (*keys: str) -> InputState:
    """InputState có các phím vừa bấm (lệnh một lần), ví dụ press ("r")."""
    return InputState (pressed = tuple (keys))


def hold (*keys: str, pressed: tuple [str, ...] = ()) -> InputState:
    """InputState có các phím đang giữ (phím lái), ví dụ hold ("w", "a")."""
    return InputState (held = frozenset (keys), pressed = pressed)


class FakeVehicleLink:
    """Kênh xe giả lập, trả các sự kiện đã xếp sẵn cho lần poll kế tiếp và ghi lại lệnh gửi đi."""

    def __init__ (self) -> None:
        self ._events: list[VehicleEvent] = []
        self ._packets = 0
        self .sent_arm: list[bool] = []
        self .sent_drive: list[tuple[float, float]] = []
        self .manual_mode_requests: int = 0
        self .closed = False

    def push (self, event: VehicleEvent) -> None:
        """Xếp một sự kiện để app nhận trong lần poll kế tiếp."""
        self ._events .append (event)

    @property
    def packets_received (self) -> int:
        """Số gói đã trả qua poll (giả lập bộ đếm gói của driver)."""
        return self ._packets

    def poll (self) -> list[VehicleEvent]:
        """Trả các sự kiện đang chờ rồi xóa chúng khỏi hàng đợi."""
        events = self ._events
        self ._events = []
        self ._packets += len (events)
        return events

    def send_arm (self, arm: bool) -> None:
        """Ghi lại lệnh mở khóa (True) hoặc khóa (False) để test kiểm tra."""
        self .sent_arm .append (arm)

    def send_drive (self, forward: float, turn: float) -> None:
        """Ghi lại mức lái (forward, turn) đã gửi để test kiểm tra."""
        self .sent_drive .append ((forward, turn))

    def send_manual_mode (self) -> None:
        """Đếm số lần yêu cầu xe chuyển sang chế độ Manual."""
        self .manual_mode_requests += 1

    def close (self) -> None:
        """Đánh dấu link giả lập đã được đóng."""
        self .closed = True