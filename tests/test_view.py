"""Kiểm tra tầng 2 – giao diện: đổi phím thành hành động, nhật ký sự kiện và các dòng chữ thô của màn hình."""

from rover .core .model import Action, Attitude, Heartbeat, LinkState, LocalPosition, VehicleInfo
from rover .core .view import KEY_HINT, LOG_LINES, EventLog, Snapshot, action_for, render

ROVER_HEARTBEAT = Heartbeat (
    info = VehicleInfo (1, 1, "PX4", "GROUND_ROVER"),
    armed = True,
    base_mode = 193,
    custom_mode = 0x10000,
    system_status = 4,
)


def test_1_one_shot_keys_map_to_actions_case_insensitively ():
    """US-04 AC3, US-03a AC1, AC2: Q, R, F không phân biệt hoa thường."""
    assert action_for ("Q") == Action .QUIT
    assert action_for ("r") == Action .ARM
    assert action_for ("F") == Action .DISARM


def test_2_emergency_key_and_removed_number_keys ():
    """X dừng khẩn; phím số không còn tác dụng (đã bỏ 3 mức giới hạn ga)."""
    assert action_for ("x") == Action .EMERGENCY_STOP
    assert action_for ("1") is None


def test_3_drive_and_unknown_keys_have_no_one_shot_action ():
    """Phím lái chỉ có tác dụng khi GIỮ (đọc ở InputState .held), nên không là hành động bấm một lần; phím lạ bị bỏ qua."""
    for key in ("w", "a", "s", "d", "space", "z", None):
        assert action_for (key) is None


def test_4_event_log_keeps_last_lines_in_order ():
    # Đầu vào: ghi LOG_LINES + 2 dòng.
    log = EventLog ()
    for index in range (LOG_LINES + 2):
        log .add (float (index), f"dòng {index}")

    # Mong đợi: chỉ giữ LOG_LINES dòng mới nhất, cũ nhất trước (US-03b AC5: thông báo không mất ngay, đọc kịp).
    entries = log .entries ()
    assert len (entries) == LOG_LINES
    assert entries [0] == (2.0, "dòng 2")
    assert entries [-1] == (float (LOG_LINES + 1), f"dòng {LOG_LINES + 1}")


def test_5_render_waiting_shows_placeholders_and_key_hint ():
    # Đầu vào: Snapshot mặc định (chưa nhận gói nào).
    lines = render (Snapshot ())
    text = "\n" .join (lines)

    # Mong đợi: trạng thái WAITING, chưa có số liệu thì in "-", không gửi lệnh lái, có dòng nhắc phím (US-02 AC4, US-04 AC1).
    assert "WAITING" in text
    assert "HEARTBEAT  -" in lines
    assert "VỊ TRÍ     -" in lines
    assert "chỉ gửi MANUAL_CONTROL khi CONNECTED" in text
    assert lines [-1] == KEY_HINT


def test_6_render_prints_raw_heartbeat_fields ():
    # Đầu vào: đã kết nối, HEARTBEAT base_mode = 193, custom_mode = 0x10000, system_status = 4.
    snap = Snapshot (link_state = LinkState .CONNECTED, packets = 99, heartbeat_count = 3, heartbeat_age = 0.25, heartbeat = ROVER_HEARTBEAT)
    text = "\n" .join (render (snap))

    # Mong đợi: in nguyên các trường gốc của gói, không đổi thành nhãn (US-02 AC1, US-03a AC1).
    assert "CONNECTED" in text
    assert "gói=99  heartbeat=3  lần cuối=0.25 s" in text
    assert "sys=1 comp=1 autopilot=PX4 type=GROUND_ROVER" in text
    assert "base_mode=193 (0b11000001) armed=1" in text
    assert "custom_mode=0x00010000" in text
    assert "system_status=4" in text


def test_7_render_prints_raw_position_attitude_and_sent_values ():
    # Đầu vào: có LOCAL_POSITION_NED, ATTITUDE; đang giữ W + A, gửi forward = 0.45, turn = -0.5.
    snap = Snapshot (
        position = LocalPosition (12.345, -3.21, 0.02, 0.851, -0.102, 0.0),
        attitude = Attitude (0.001, -0.002, 1.234, 0.12),
        held = frozenset ({"w", "a"}),
        forward = 0.45,
        turn = -0.5,
        sending = True,
    )
    text = "\n" .join (render (snap))

    # Mong đợi: giá trị gốc (m, m/s, rad) và đúng giá trị gửi đi (US-03b AC1, AC2).
    assert "x= +12.345 y=  -3.210" in text
    assert "vx=+0.851" in text
    assert "yaw=+1.234 rad" in text
    assert "giữ=[a w]  phanh=0" in text
    assert "send_drive (forward=+0.450, turn=-0.500)" in text


def test_8_render_log_has_fixed_height ():
    # Đầu vào: nhật ký có 1 dòng và nhật ký rỗng.
    one = render (Snapshot (log = [(1.5, "kết nối WAITING -> CONNECTED")]))
    empty = render (Snapshot ())

    # Mong đợi: dòng nhật ký có thời gian; số dòng màn hình không đổi theo độ dài nhật ký (màn hình không nhảy).
    assert "      1.50  kết nối WAITING -> CONNECTED" in one
    assert len (one) == len (empty)
