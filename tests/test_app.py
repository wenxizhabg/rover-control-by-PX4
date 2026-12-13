"""Kiểm tra tầng 1 – vòng lặp RoverApp bằng màn hình, đồng hồ và kênh xe giả lập (không cần cửa sổ thật, không cần PX4)."""

import pytest

from rover.app import RoverApp, run_app
from rover .core .model import ArmAck, Attitude, Heartbeat, InputState, LocalPosition, VehicleInfo
from rover .core .vehicle import MAX_THROTTLE, PROFILES
from tests.fakes import FakeClock, FakeScreen, FakeVehicleLink, hold, press

ROVER = VehicleInfo (system_id = 1, component_id = 1, autopilot = "PX4", vehicle_type = "GROUND_ROVER")


def _heartbeat (armed: bool = False) -> Heartbeat:
    """Một HEARTBEAT giả lập của xe với trạng thái khóa armed (base_mode có hoặc không có bit 128)."""
    return Heartbeat (info = ROVER, armed = armed, base_mode = 193 if armed else 65, custom_mode = 0x10000, system_status = 3)


def _armed_app (inputs: list [InputState]):
    """App đã kết nối và xe đã mở khóa ở vòng đầu; inputs là phím cho các vòng tiếp theo."""
    screen = FakeScreen ([InputState (), *inputs])
    clock = FakeClock ()
    link = FakeVehicleLink ()
    app = RoverApp (screen, clock, link)
    link .push (_heartbeat (armed = True))
    assert app .step () is True
    return app, screen, clock, link


def _run (app: RoverApp, clock: FakeClock, steps: int) -> None:
    """Chạy steps vòng, mỗi vòng 0.05 s như app thật (không tự gửi HEARTBEAT: mỗi lần gọi nên dưới 3 s để còn kết nối)."""
    for _ in range (steps):
        clock .advance (0.05)
        app .step ()


# ---------------------------------------------------------------- khung app (US-04)

def test_first_frame_shows_waiting_and_no_data ():
    # Đầu vào: chưa có gói nào từ xe; gọi step () lần đầu.
    screen = FakeScreen ()
    app = RoverApp (screen, FakeClock (), FakeVehicleLink ())

    # Mong đợi: WAITING, chưa có HEARTBEAT, không gửi lệnh lái (US-04 AC1, US-02 AC4).
    assert app .step () is True
    assert "WAITING" in screen .text ()
    assert "HEARTBEAT  -" in screen .lines


def test_header_shows_vehicle_profile ():
    # Đầu vào: app chạy với hồ sơ r1.
    screen = FakeScreen ()
    RoverApp (screen, FakeClock (), FakeVehicleLink (), PROFILES ["r1"]) .step ()

    # Mong đợi: dòng tiêu đề ghi hồ sơ xe đang dùng.
    assert "hồ sơ xe: r1" in screen .lines [0]


def test_run_app_rejects_unknown_profile (capsys):
    # Đầu vào: python -m rover xe_la, và python -m rover r1 thua.
    # Mong đợi: trả mã 2, in cách dùng kèm lệnh bật mô phỏng của từng xe; không mở cửa sổ hay cổng UDP.
    assert run_app (["xe_la"]) == 2
    assert run_app (["r1", "thua"]) == 2
    assert "make px4_sitl gz_rover_ackermann" in capsys .readouterr () .out


def test_press_q_or_close_window_quits_and_closes_everything ():
    # Đầu vào: (a) bấm Q; (b) bấm nút đóng cửa sổ.
    for keys in (press ("q"), InputState (closed = True)):
        screen = FakeScreen ([keys])
        link = FakeVehicleLink ()

        # Mong đợi: run () trả 0, đóng cửa sổ và kết nối (US-04 AC3).
        assert RoverApp (screen, FakeClock (), link) .run () == 0
        assert screen .closed is True
        assert link .closed is True


def test_ctrl_c_closes_screen_and_returns_0 ():
    class InterruptingScreen (FakeScreen):
        def read_input (self) -> InputState:
            raise KeyboardInterrupt

    screen = InterruptingScreen ()
    assert RoverApp (screen, FakeClock (), FakeVehicleLink ()) .run () == 0
    assert screen .closed is True


# ---------------------------------------------------------------- kết nối và số liệu thô (US-02)

def test_link_connected_lost_and_reconnected_are_logged ():
    # Đầu vào: HEARTBEAT -> step; 3.5 s không có gói -> step; HEARTBEAT lại -> step.
    screen = FakeScreen ()
    clock = FakeClock ()
    link = FakeVehicleLink ()
    app = RoverApp (screen, clock, link)

    link .push (_heartbeat ())
    app .step ()
    # Mong đợi 1: CONNECTED, in trường gốc của HEARTBEAT (US-02 AC1).
    assert "CONNECTED" in screen .text ()
    assert "sys=1 comp=1 autopilot=PX4 type=GROUND_ROVER" in screen .text ()

    clock .advance (3.5)
    app .step ()
    # Mong đợi 2: quá 3 s không có HEARTBEAT -> LOST, có dòng nhật ký (US-02 AC2).
    assert "kết nối CONNECTED -> LOST" in screen .text ()

    link .push (_heartbeat ())
    app .step ()
    # Mong đợi 3: nhận lại HEARTBEAT -> CONNECTED, đếm 2 (US-02 AC3).
    assert "kết nối LOST -> CONNECTED" in screen .text ()
    assert "heartbeat=2" in screen .text ()


def test_position_and_attitude_are_shown_raw ():
    # Đầu vào: xe gửi LOCAL_POSITION_NED và ATTITUDE.
    screen = FakeScreen ()
    link = FakeVehicleLink ()
    app = RoverApp (screen, FakeClock (), link)
    link .push (_heartbeat ())
    link .push (LocalPosition (1.5, -2.0, 0.0, 0.3, 0.0, 0.0))
    link .push (Attitude (0.0, 0.0, 0.785, 0.1))
    app .step ()

    # Mong đợi: in đúng giá trị gốc; bộ đếm gói tăng theo số gói nhận.
    assert "x=  +1.500 y=  -2.000" in screen .text ()
    assert "yaw=+0.785 rad" in screen .text ()
    assert "gói=3" in screen .text ()


# ---------------------------------------------------------------- mở / khóa xe (US-03a)

def test_press_r_when_connected_sends_arm_and_logs_ack ():
    # Đầu vào: HEARTBEAT (khóa) -> bấm R -> ACK chấp nhận + HEARTBEAT (mở khóa).
    screen = FakeScreen ([InputState (), press ("r")])
    link = FakeVehicleLink ()
    app = RoverApp (screen, FakeClock (), link)

    link .push (_heartbeat (armed = False))
    app .step ()
    app .step ()
    # Mong đợi 1: đã yêu cầu chế độ Manual rồi gửi lệnh mở khóa, nhật ký ghi lệnh gửi (US-03a AC1).
    assert link .manual_mode_requests == 1
    assert link .sent_arm == [True]
    assert "gửi COMMAND_LONG 400 param1=1" in screen .text ()

    link .push (ArmAck (True, 0))
    link .push (_heartbeat (armed = True))
    app .step ()
    # Mong đợi 2: nhật ký có ACK result=0 và cờ armed đổi 0 -> 1; base_mode có bit armed (US-03a AC1).
    assert "nhận COMMAND_ACK 400 result=0: Xe chấp nhận lệnh mở khóa" in screen .text ()
    assert "HEARTBEAT armed 0 -> 1" in screen .text ()
    assert "armed=1" in screen .text ()


def test_rejected_arm_shows_raw_result ():
    # Đầu vào: đã kết nối -> bấm R -> xe trả ACK result = 2 (DENIED).
    screen = FakeScreen ([InputState (), press ("r")])
    link = FakeVehicleLink ()
    app = RoverApp (screen, FakeClock (), link)
    link .push (_heartbeat ())
    app .step ()
    app .step ()
    link .push (ArmAck (False, 2))
    app .step ()

    # Mong đợi: nhật ký ghi result gốc và lời giải thích (US-03a AC3).
    assert "nhận COMMAND_ACK 400 result=2: Xe từ chối lệnh mở khóa" in screen .text ()


def test_press_r_when_not_connected_does_not_send ():
    # Đầu vào: chưa có HEARTBEAT; bấm R.
    screen = FakeScreen ([press ("r")])
    link = FakeVehicleLink ()
    RoverApp (screen, FakeClock (), link) .step ()

    # Mong đợi: không gửi lệnh, nhật ký ghi lý do (US-03a AC4).
    assert link .sent_arm == []
    assert "không gửi lệnh mở khóa: Chưa kết nối xe" in screen .text ()


# ---------------------------------------------------------------- lái xe kiểu game (US-03b)

def test_holding_w_drives_forward_and_release_stops ():
    # Đầu vào: xe đã mở khóa; bấm và giữ W 40 vòng (2 s), rồi nhả 40 vòng.
    inputs = [hold ("w", pressed = ("w",))] + [hold ("w")] * 39 + [InputState ()] * 40
    app, screen, clock, link = _armed_app (inputs)

    _run (app, clock, 40)
    # Mong đợi 1: chuyển chế độ Manual một lần khi vừa bấm; ga tăng tới hết ga (US-03b AC1).
    assert link .manual_mode_requests == 1
    assert link .sent_drive [-1] == pytest .approx ((MAX_THROTTLE, 0.0))
    assert "giữ=[w]" in screen .text ()
    assert "send_drive (forward=+1.000, turn=+0.000)" in screen .text ()

    link .push (_heartbeat (armed = True))
    _run (app, clock, 40)
    # Mong đợi 2: nhả phím -> ga giảm về 0 (US-03b AC1).
    assert link .sent_drive [-1] == (0.0, 0.0)


def test_holding_w_and_a_drives_and_turns_together ():
    # Đầu vào: xe đã mở khóa; giữ W + A 2 s.
    app, screen, clock, link = _armed_app ([hold ("w", "a")] * 40)
    _run (app, clock, 40)

    # Mong đợi: gửi đồng thời ga dương và lái âm (rẽ trái) (phản hồi khách hàng Sprint 03).
    forward, turn = link .sent_drive [-1]
    assert forward > 0 and turn < 0


def test_space_brakes_immediately ():
    # Đầu vào: giữ W 1 s, rồi giữ W + Space.
    app, screen, clock, link = _armed_app ([hold ("w")] * 20 + [hold ("w", "space")])
    _run (app, clock, 21)

    # Mong đợi: ngay vòng giữ Space gửi (0, 0), cờ phanh = 1 (US-03b AC3).
    assert link .sent_drive [-1] == (0.0, 0.0)
    assert "phanh=1" in screen .text ()


def test_emergency_stop_zeroes_throttle_sends_disarm_and_latches ():
    # Đầu vào: giữ W 1 s, bấm X, giữ tiếp W thêm 10 vòng (xe chưa kịp báo đã khóa), rồi bấm R và giữ W.
    inputs = [hold ("w")] * 20 + [hold ("w", pressed = ("x",))] + [hold ("w")] * 10 + [hold ("w", pressed = ("r",))] * 5
    app, screen, clock, link = _armed_app (inputs)
    _run (app, clock, 31)

    # Mong đợi 1: từ vòng bấm X ga và lái bằng 0 dù vẫn giữ W, đã gửi lệnh khóa, cờ dừng khẩn = 1.
    assert link .sent_drive [-11:] == [(0.0, 0.0)] * 11
    assert link .sent_arm == [False]
    assert "dừng_khẩn=1" in screen .text ()

    _run (app, clock, 5)
    # Mong đợi 2: bấm R thì bỏ chốt dừng khẩn và lái lại được.
    assert link .sent_arm [-1] is True
    assert link .sent_drive [-1] [0] > 0


def test_drive_key_when_disarmed_does_not_drive_and_explains ():
    # Đầu vào: HEARTBEAT (khóa); bấm và giữ W.
    screen = FakeScreen ([hold ("w", pressed = ("w",))])
    link = FakeVehicleLink ()
    app = RoverApp (screen, FakeClock (), link)
    link .push (_heartbeat (armed = False))
    app .step ()

    # Mong đợi: vẫn gửi (0, 0) để giữ kết nối điều khiển, không đổi Manual, nhật ký ghi lý do (US-03b AC4a).
    assert link .sent_drive == [(0.0, 0.0)]
    assert link .manual_mode_requests == 0
    assert "bỏ qua phím W: xe chưa mở khóa (bấm R)" in screen .text ()


def test_drive_key_when_not_connected_sends_nothing ():
    # Đầu vào: chưa có HEARTBEAT; bấm và giữ W.
    screen = FakeScreen ([hold ("w", pressed = ("w",))])
    link = FakeVehicleLink ()
    RoverApp (screen, FakeClock (), link) .step ()

    # Mong đợi: không gửi gì, nhật ký ghi lý do (US-03b AC4b).
    assert link .sent_drive == []
    assert "bỏ qua phím W: chưa kết nối xe" in screen .text ()


def test_losing_link_while_driving_resets_throttle ():
    # Đầu vào: giữ W 1 s, rồi xe im lặng 3.5 s (vẫn giữ W), rồi xe gửi lại HEARTBEAT.
    app, screen, clock, link = _armed_app ([hold ("w")] * 25)
    _run (app, clock, 20)
    clock .advance (3.5)
    app .step ()
    sent_before = len (link .sent_drive)
    link .push (_heartbeat (armed = True))
    app .step ()

    # Mong đợi: khi mất kết nối không gửi gì; có lại kết nối thì ga bắt đầu lại từ 0, xe không vọt lên.
    assert len (link .sent_drive) == sent_before + 1
    assert link .sent_drive [-1] [0] < 0.05
