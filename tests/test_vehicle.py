"""Kiểm tra tầng 2 – trạng thái của xe: LinkMonitor (US-02), ArmControl (US-03a) và DriveController (US-03b); thời gian giả lập, không cần mạng hay mô phỏng."""

import pytest

from rover .core .model import ArmAck, LinkState
from rover .core .vehicle import (
    COAST_DECEL_PER_S,
    ACCEL_PER_S,
    MAX_THROTTLE,
    LINK_TIMEOUT_S,
    PROFILES,
    ArmControl,
    DriveController,
    LinkMonitor,
)


def _drive (ctrl: DriveController, seconds: float, throttle_dir: int = 0, steer_dir: int = 0, brake: bool = False) -> None:
    """Giữ một tổ hợp phím trong seconds giây, mỗi vòng 0.05 s như vòng lặp app thật."""
    for _ in range (round (seconds / 0.05)):
        ctrl .update (throttle_dir, steer_dir, brake, 0.05)


def test_1_initial_state_is_waiting ():
    # Đầu vào: LinkMonitor () mới tạo, chưa nhận HEARTBEAT nào; kiểm tra tại now = 10.0.
    monitor = LinkMonitor ()

    # Mong đợi: trạng thái WAITING, heartbeat_count = 0, seconds_since_last là None (phục vụ AC4).
    assert monitor .state (10.0) == LinkState .WAITING
    assert monitor .heartbeat_count == 0
    assert monitor .seconds_since_last (10.0) is None


def test_2_heartbeat_sets_connected ():
    # Đầu vào: nhận một HEARTBEAT tại now = 1.0; kiểm tra trạng thái tại now = 1.5.
    monitor = LinkMonitor ()
    monitor .on_heartbeat (1.0)

    # Mong đợi: trạng thái CONNECTED, heartbeat_count = 1, seconds_since_last = 0.5 s (phục vụ AC1).
    assert monitor .state (1.5) == LinkState .CONNECTED
    assert monitor .heartbeat_count == 1
    assert monitor .seconds_since_last (1.5) == 0.5


def test_3_timeout_threshold_connected_then_lost ():
    # Đầu vào: nhận HEARTBEAT tại 1.0; kiểm tra tại đúng ngưỡng 1.0 + 3.0 = 4.0 và quá ngưỡng 4.1.
    monitor = LinkMonitor (timeout_s = LINK_TIMEOUT_S)
    monitor .on_heartbeat (1.0)

    # Mong đợi: đúng ngưỡng 3.0 s vẫn CONNECTED, lớn hơn 3.0 s mới LOST (phục vụ AC2: không báo mất sớm).
    assert monitor .state (4.0) == LinkState .CONNECTED
    assert monitor .state (4.1) == LinkState .LOST


def test_4_lost_then_reconnected ():
    # Đầu vào: nhận HEARTBEAT tại 1.0 -> kiểm tra tại 10.0 (mất) -> nhận HEARTBEAT tiếp tại 10.0 -> kiểm tra tại 10.2.
    monitor = LinkMonitor ()
    monitor .on_heartbeat (1.0)
    assert monitor .state (10.0) == LinkState .LOST

    monitor .on_heartbeat (10.0)

    # Mong đợi: chuyển lại sang CONNECTED, heartbeat_count = 2 (phục vụ AC3: xe bật lại tự kết nối).
    assert monitor .state (10.2) == LinkState .CONNECTED
    assert monitor .heartbeat_count == 2


def test_5_regular_heartbeats_stay_connected ():
    # Đầu vào: nhận HEARTBEAT đều đặn mỗi giây tại 0, 1, 2, ..., 30; kiểm tra tại mỗi thời điểm cộng thêm 0.9 s.
    monitor = LinkMonitor ()
    for t in range (31):
        monitor .on_heartbeat (float (t))
        # Mong đợi: luôn duy trì trạng thái CONNECTED trong suốt 30 s (phục vụ AC1).
        assert monitor .state (float (t) + 0.9) == LinkState .CONNECTED

    assert monitor .heartbeat_count == 31


def test_6_initial_armed_is_none ():
    # Đầu vào: tạo mới một ArmControl (), chưa nhận HEARTBEAT nào từ xe.
    ctrl = ArmControl ()

    # Mong đợi: armed = None để màn hình hiển thị "chưa rõ" trước khi thấy xe (phục vụ AC4).
    assert ctrl .armed is None


def test_7_heartbeat_updates_armed_state ():
    # Đầu vào: gọi on_heartbeat (True) rồi gọi tiếp on_heartbeat (False).
    ctrl = ArmControl ()
    ctrl .on_heartbeat (True)
    assert ctrl .armed is True

    ctrl .on_heartbeat (False)

    # Mong đợi: armed đổi theo HEARTBEAT mới nhất là False (phục vụ AC1, AC2: trạng thái lấy từ xe).
    assert ctrl .armed is False


def test_8_request_arm_when_connected_sends_command ():
    # Đầu vào: người dùng bấm mở khóa khi xe đang kết nối -> request (True, LinkState .CONNECTED).
    ctrl = ArmControl ()

    should_send, message = ctrl .request (True, LinkState .CONNECTED)

    # Mong đợi: cho phép gửi lệnh và báo "Đã gửi lệnh mở khóa" (phục vụ AC1).
    assert (should_send, message) == (True, "Đã gửi lệnh mở khóa")


def test_9_request_disarm_when_connected_sends_command ():
    # Đầu vào: người dùng bấm khóa khi xe đang kết nối -> request (False, LinkState .CONNECTED).
    ctrl = ArmControl ()

    should_send, message = ctrl .request (False, LinkState .CONNECTED)

    # Mong đợi: cho phép gửi lệnh và báo "Đã gửi lệnh khóa" (phục vụ AC2).
    assert (should_send, message) == (True, "Đã gửi lệnh khóa")


def test_10_request_when_disconnected_does_not_send ():
    # Đầu vào: người dùng bấm mở khóa khi LinkState .WAITING và khi LinkState .LOST.
    ctrl = ArmControl ()

    res_waiting = ctrl .request (True, LinkState .WAITING)
    res_lost = ctrl .request (True, LinkState .LOST)

    # Mong đợi: cả hai trường hợp đều không gửi lệnh và báo "Chưa kết nối xe" (phục vụ AC4).
    assert res_waiting == (False, "Chưa kết nối xe")
    assert res_lost == (False, "Chưa kết nối xe")


def test_11_on_ack_returns_message_for_last_request ():
    # Đầu vào: gửi mở khóa -> bị từ chối; gửi khóa -> bị từ chối; gửi mở khóa -> được chấp nhận; gửi khóa -> được chấp nhận.
    ctrl = ArmControl ()

    ctrl .request (True, LinkState .CONNECTED)
    msg_arm_denied = ctrl .on_ack (ArmAck (False))

    ctrl .request (False, LinkState .CONNECTED)
    msg_disarm_denied = ctrl .on_ack (ArmAck (False))

    ctrl .request (True, LinkState .CONNECTED)
    msg_arm_accepted = ctrl .on_ack (ArmAck (True))

    ctrl .request (False, LinkState .CONNECTED)
    msg_disarm_accepted = ctrl .on_ack (ArmAck (True))

    # Mong đợi: thông báo khớp đúng với lệnh mở / khóa vừa gửi gần nhất (phục vụ AC1, AC2, AC3).
    assert msg_arm_denied == "Xe từ chối lệnh mở khóa"
    assert msg_disarm_denied == "Xe từ chối lệnh khóa"
    assert msg_arm_accepted == "Xe chấp nhận lệnh mở khóa"
    assert msg_disarm_accepted == "Xe chấp nhận lệnh khóa"


def test_12_drive_controller_starts_idle ():
    # Đầu vào: tạo mới DriveController ().
    ctrl = DriveController ()

    # Mong đợi: đứng yên (0, 0), không phanh (phục vụ US-03b AC1: mở app xe không tự chạy).
    assert ctrl .setpoint () == (0.0, 0.0)
    assert ctrl .braking is False


def test_13_holding_w_ramps_up_like_a_pedal ():
    # Đầu vào: giữ W 0.25 s rồi giữ tiếp tới đủ 2 s.
    ctrl = DriveController ()
    _drive (ctrl, 0.25, throttle_dir = 1)
    partial = ctrl .setpoint () [0]
    _drive (ctrl, 1.75, throttle_dir = 1)

    # Mong đợi: ga tăng dần như đạp ga (sau 0.25 s mới được 0.2), rồi dừng ở MAX_THROTTLE (phục vụ US-03b AC1: tiến khi giữ W).
    assert partial == pytest .approx (0.25 * ACCEL_PER_S)
    assert ctrl .setpoint () [0] == pytest .approx (MAX_THROTTLE)


def test_14_releasing_w_coasts_down_to_zero ():
    # Đầu vào: giữ W 2 s cho đạt tối đa, sau đó nhả phím.
    ctrl = DriveController ()
    _drive (ctrl, 2.0, throttle_dir = 1)
    _drive (ctrl, 0.2)
    coasting = ctrl .setpoint () [0]
    _drive (ctrl, 1.0)

    # Mong đợi: sau khi nhả ga giảm dần (không về 0 ngay), sau 1.2 s thì về 0 (phục vụ US-03b AC1: nhả phím thì xe dừng).
    assert coasting == pytest .approx (1.0 - 0.2 * COAST_DECEL_PER_S)
    assert ctrl .setpoint () == (0.0, 0.0)


def test_15_holding_s_reverses_and_w_plus_a_drives_and_turns ():
    # Đầu vào: (a) giữ S 2 s; (b) xe mới, giữ W + A 2 s.
    reverse = DriveController ()
    _drive (reverse, 2.0, throttle_dir = -1)
    combo = DriveController ()
    _drive (combo, 2.0, throttle_dir = 1, steer_dir = -1)

    # Mong đợi: (a) ga âm tới mức tối đa (lùi); (b) vừa tiến vừa rẽ trái cùng lúc (phục vụ US-03b AC2 và phản hồi khách hàng Sprint 03).
    assert reverse .setpoint () [0] == pytest .approx (-MAX_THROTTLE)
    assert combo .setpoint () == pytest .approx ((MAX_THROTTLE, -combo .profile .max_steer))


def test_19_profile_sets_steering_limit ():
    # Đầu vào: giữ D 2 s với hồ sơ r1 và với hồ sơ ackermann.
    r1 = DriveController (PROFILES ["r1"])
    ackermann = DriveController (PROFILES ["ackermann"])
    _drive (r1, 2.0, steer_dir = 1)
    _drive (ackermann, 2.0, steer_dir = 1)

    # Mong đợi: mỗi xe dừng ở mức lái tối đa của hồ sơ của nó (r1 0.15, ackermann 1.0, theo số đo trên PX4).
    assert r1 .setpoint () [1] == pytest .approx (0.15)
    assert ackermann .setpoint () [1] == pytest .approx (1.0)


def test_16_space_brakes_to_zero_immediately ():
    # Đầu vào: giữ W + D 2 s, rồi giữ Space một vòng (0.05 s).
    ctrl = DriveController ()
    _drive (ctrl, 2.0, throttle_dir = 1, steer_dir = 1)
    ctrl .update (1, 1, True, 0.05)

    # Mong đợi: ga và lái về 0 ngay trong vòng đó, cờ phanh bật (phục vụ US-03b AC3: dừng ngay).
    assert ctrl .setpoint () == (0.0, 0.0)
    assert ctrl .braking is True


def test_17_pressing_opposite_direction_brakes_before_reversing ():
    # Đầu vào: giữ W 2 s (hết ga), sau đó giữ S 0.1 s.
    ctrl = DriveController ()
    _drive (ctrl, 2.0, throttle_dir = 1)
    _drive (ctrl, 0.1, throttle_dir = -1)

    # Mong đợi: ga vẫn dương nhưng giảm nhanh (đang phanh), chưa nhảy sang lùi ngay.
    assert 0.0 < ctrl .setpoint () [0] < MAX_THROTTLE


def test_18_large_dt_is_clamped ():
    # Đầu vào: app bị khựng 5 s giữa hai vòng, trong lúc giữ W.
    ctrl = DriveController ()
    ctrl .update (1, 0, False, 5.0)

    # Mong đợi: ga chỉ tăng như một bước 0.2 s, không nhảy vọt lên tối đa.
    assert ctrl .setpoint () [0] == pytest .approx (ACCEL_PER_S * 0.2)
