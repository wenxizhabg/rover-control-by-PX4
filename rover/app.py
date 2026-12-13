"""Tầng 1 – ứng dụng: vòng lặp chính RoverApp nối các tầng lại với nhau, và run_app là nơi duy nhất tạo driver thật."""

from rover .core .model import Action, ArmAck, Attitude, Heartbeat, InputState, LinkState, LocalPosition
from rover .core .vehicle import DEFAULT_PROFILE, PROFILES, ArmControl, DriveController, LinkMonitor, VehicleProfile
from rover .core .view import EventLog, Snapshot, action_for, render
from rover .drivers .mavlink import MavlinkVehicleLink
from rover .drivers .screen import PygameScreen, SystemClock
from rover .hal import Clock, Screen, VehicleLink

# Phím lái: bấm xuống khi chưa lái được thì ghi lý do vào nhật ký; khi lái được thì yêu cầu xe vào chế độ Manual.
_DRIVE_KEYS = ("w", "s", "a", "d")


class RoverApp:
    """Điều phối bàn phím, xe và màn hình qua các interface được truyền vào (Screen, Clock, VehicleLink)."""

    def __init__ (
        self,
        screen: Screen,
        clock: Clock,
        link: VehicleLink,
        profile: VehicleProfile = PROFILES [DEFAULT_PROFILE],
    ) -> None:
        self ._screen = screen
        self ._clock = clock
        self ._link = link
        self ._link_monitor = LinkMonitor ()
        self ._arm_control = ArmControl ()
        self ._drive = DriveController (profile)
        self ._log = EventLog ()
        # Gói cuối cùng nhận được của từng loại, hiện thô lên màn hình.
        self ._heartbeat: Heartbeat | None = None
        self ._position: LocalPosition | None = None
        self ._attitude: Attitude | None = None
        # Chốt dừng khẩn: sau khi bấm X, bộ lái bị khóa (ga, lái = 0) dù còn giữ phím, tới khi người lái bấm R.
        # Cần chốt vì xe chỉ báo đã khóa ở HEARTBEAT sau đó; trong khoảng chờ đó xe vẫn đang mở khóa.
        self ._emergency = False
        # Thời điểm mở app (để in thời gian tương đối) và thời điểm vòng trước (để tính dt cho bộ lái).
        self ._start: float | None = None
        self ._last_now: float | None = None
        # Trạng thái kết nối của vòng trước, để ghi nhật ký khi trạng thái đổi.
        self ._last_link_state = LinkState .WAITING

    def step (self) -> bool:
        """Một vòng lặp: nhận gói từ xe -> đọc phím -> xử lý lệnh -> cập nhật bộ lái và gửi cho xe -> vẽ. Trả False khi người dùng muốn thoát."""
        now = self ._clock .now ()
        if self ._start is None:
            self ._start = now
        dt = 0.0 if self ._last_now is None else now - self ._last_now
        self ._last_now = now

        # 1. Nhận mọi gói đang chờ từ xe.
        for event in self ._link .poll ():
            self ._on_event (event, now)

        link_state = self ._link_monitor .state (now)
        if link_state != self ._last_link_state:
            self ._note (now, f"kết nối {self ._last_link_state .name} -> {link_state .name}")
            self ._last_link_state = link_state
        connected = link_state == LinkState .CONNECTED

        # 2. Đọc bàn phím; xử lý từng phím vừa bấm theo đúng thứ tự.
        keys = self ._screen .read_input ()
        if keys .closed:
            return False
        for key in keys .pressed:
            if not self ._handle_key (key, link_state, now):
                return False

        # 3. Cập nhật bộ lái theo phím đang giữ; chưa lái được (mất kết nối, xe khóa, dừng khẩn) thì ga và lái về 0.
        if self ._can_drive (link_state):
            held = keys .held
            throttle_dir = int ("w" in held) - int ("s" in held)
            steer_dir = int ("d" in held) - int ("a" in held)
            self ._drive .update (throttle_dir, steer_dir, "space" in held, dt)
        else:
            self ._drive .stop ()

        # Luôn gửi MANUAL_CONTROL (kể cả đứng yên) khi đã kết nối: PX4 cần dòng lệnh này để cho mở khóa ở chế độ Manual,
        # và ngừng gửi quá 0.5 s thì PX4 coi là mất tay điều khiển (kết quả spike US-03b/T0).
        if connected:
            self ._link .send_drive (*self ._drive .setpoint ())

        # 4. Gom số liệu thô và vẽ.
        self ._screen .draw (render (self ._snapshot (link_state, keys, connected, now)))
        return True

    def _on_event (self, event, now: float) -> None:
        """Cập nhật trạng thái theo một gói của xe."""
        if isinstance (event, Heartbeat):
            self ._link_monitor .on_heartbeat (now)
            old_armed = self ._arm_control .armed
            self ._arm_control .on_heartbeat (event .armed)
            if old_armed is not None and old_armed != event .armed:
                self ._note (now, f"HEARTBEAT armed {int (old_armed)} -> {int (event .armed)}")
            self ._heartbeat = event
        elif isinstance (event, ArmAck):
            self ._note (now, f"nhận COMMAND_ACK 400 result={event .result}: {self ._arm_control .on_ack (event)}")
        elif isinstance (event, LocalPosition):
            self ._position = event
        elif isinstance (event, Attitude):
            self ._attitude = event

    def _can_drive (self, link_state: LinkState) -> bool:
        """Lái được khi đang kết nối, xe đã mở khóa và không đang chốt dừng khẩn."""
        return link_state == LinkState .CONNECTED and self ._arm_control .armed is True and not self ._emergency

    def _handle_key (self, key: str, link_state: LinkState, now: float) -> bool:
        """Xử lý một phím vừa bấm; trả False nếu đó là phím thoát."""
        action = action_for (key)

        if action == Action .QUIT:
            return False
        if action in (Action .ARM, Action .DISARM):
            arm = action == Action .ARM
            if arm:
                self ._emergency = False
            self ._request_arm (arm, link_state, now)
        elif action == Action .EMERGENCY_STOP:
            # Dừng khẩn: ga về 0 ngay, chốt bộ lái và gửi lệnh khóa xe.
            self ._emergency = True
            self ._drive .stop ()
            self ._note (now, "DỪNG KHẨN: ga = 0, bộ lái bị chốt tới khi bấm R")
            self ._request_arm (False, link_state, now)
        elif key in _DRIVE_KEYS:
            # Chỉ ghi lý do ở lần bấm xuống (không ghi liên tục khi giữ phím).
            if link_state != LinkState .CONNECTED:
                self ._note (now, f"bỏ qua phím {key .upper ()}: chưa kết nối xe")
            elif not self ._can_drive (link_state):
                self ._note (now, f"bỏ qua phím {key .upper ()}: xe chưa mở khóa (bấm R)")
            else:
                # Chuyển sang chế độ Manual để xe thoát Hold và nhận lệnh lái (kết quả spike US-03b/T0 Q2).
                self ._link .send_manual_mode ()
        return True

    def _request_arm (self, arm: bool, link_state: LinkState, now: float) -> None:
        """Gửi lệnh mở khóa (arm = True) hoặc khóa (arm = False) nếu đang kết nối, và ghi nhật ký."""
        should_send, message = self ._arm_control .request (arm, link_state)
        if should_send:
            if arm:
                # Đưa xe về chế độ Manual ngay trước khi mở khóa, để khi người lái giữ W là xe nhận lệnh lái luôn,
                # kể cả khi phím W được bấm trước lúc HEARTBEAT báo đã mở khóa.
                self ._link .send_manual_mode ()
            self ._link .send_arm (arm)
            self ._note (now, f"gửi COMMAND_LONG 400 param1={int (arm)}: {message}")
        else:
            self ._note (now, f"không gửi lệnh {'mở khóa' if arm else 'khóa'}: {message}")

    def _note (self, now: float, text: str) -> None:
        """Ghi một dòng nhật ký với thời gian tính từ lúc mở app."""
        self ._log .add (now - (self ._start or now), text)

    def _snapshot (self, link_state: LinkState, keys: InputState, connected: bool, now: float) -> Snapshot:
        """Gom số liệu thô hiện tại cho render."""
        forward, turn = self ._drive .setpoint ()
        return Snapshot (
            elapsed = now - (self ._start or now),
            profile = self ._drive .profile .name,
            packets = self ._link .packets_received,
            link_state = link_state,
            heartbeat_count = self ._link_monitor .heartbeat_count,
            heartbeat_age = self ._link_monitor .seconds_since_last (now),
            heartbeat = self ._heartbeat,
            position = self ._position,
            attitude = self ._attitude,
            held = keys .held,
            braking = self ._drive .braking,
            emergency = self ._emergency,
            forward = forward,
            turn = turn,
            sending = connected,
            log = self ._log .entries (),
        )

    def run (self) -> int:
        """Chạy vòng lặp tới khi thoát; luôn đóng cửa sổ và kết nối khi thoát hoặc nhấn Ctrl+C."""
        try:
            while self .step ():
                pass
        except KeyboardInterrupt:
            pass
        finally:
            try:
                self ._screen .close ()
            finally:
                self ._link .close ()

        return 0


def run_app (args: list [str]) -> int:
    """Đọc tham số dòng lệnh (tên hồ sơ xe, mặc định DEFAULT_PROFILE), tạo driver thật rồi chạy app. Tham số sai thì in cách dùng và trả 2."""
    name = args [0] if args else DEFAULT_PROFILE
    if len (args) > 1 or name not in PROFILES:
        print ("Cách dùng: python -m rover [hồ sơ xe]")
        for profile in PROFILES .values ():
            print (f"  {profile .name:<10} xe bật bằng: make px4_sitl {profile .sim_target}")
        return 2

    link = MavlinkVehicleLink ()
    screen = PygameScreen ()
    return RoverApp (screen, SystemClock (), link, PROFILES [name]) .run ()
