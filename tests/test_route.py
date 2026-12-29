"""US-12 – kiểm tra lộ trình bằng xe giả và đồng hồ điều khiển được."""
import pytest

from rover.core.model import Attitude, GpsPosition, Heartbeat
from test_vehicle_model import ready, DRIVER, OTHER, INFO


def prepare():
    model, link = ready()
    link.push(GpsPosition(0, 0))
    link.push(Attitude(0, 0, 0, 0))
    model.tick(0)
    return model, link


def running():
    model, link = prepare()
    model.route_action(DRIVER, model.epoch, "add", [8, 0], 0)
    model.route_action(DRIVER, model.epoch, "add", [8, 6], 0)
    model.route_action(DRIVER, model.epoch, "start", None, 0)
    model.tick(.05)
    assert model.throttle > 0
    return model, link


def test_edit_and_permissions():
    """AC1, AC6 – chỉ người lái được sửa và chạy."""
    model, _ = prepare()
    for point in ([float("nan"), 0], [True, 4], [2], None, [500, 0]):
        model.route_action(DRIVER, model.epoch, "add", point, 0)
    model.route_action(OTHER, model.epoch, "add", [2, 2], 0)
    assert model.snapshot()["route"] == []
    model.route_action(DRIVER, model.epoch, "add", [5, 0], 0)
    for action in ("undo", "clear", "start"):
        model.route_action(OTHER, model.epoch, action, None, 0)
    assert len(model.snapshot()["route"]) == 1
    assert model.snapshot()["target"] is None
    model.route_action(DRIVER, model.epoch, "undo", None, 0)
    assert not model.snapshot()["route"]


def test_waypoints():
    """AC2 – đổi đích, rẽ phải rồi dừng và khóa."""
    model, link = running()
    link.push(GpsPosition(7, 0))
    model.tick(.1)
    assert model.snapshot()["target"] == 1 and model.steer > 0
    link.push(GpsPosition(8, 5.8))
    model.tick(.2)
    assert model.snapshot()["target"] is None and model.throttle == 0
    assert link.sent_arm[-1] is False


@pytest.mark.parametrize("kind", ["lever", "keys", "brake", "estop", "away", "timeout"])
def test_cancel(kind):
    """AC3–5 – hủy lộ trình, bỏ lệnh cũ, không tự chạy lại."""
    model, link = running()
    old = model.epoch
    if kind == "lever":
        model.command(DRIVER, old, 0, 0, .1)
    elif kind in ("keys", "brake"):
        model.drive_keys(DRIVER, old, 0, 0, kind == "brake", .1)
    elif kind == "estop":
        model.emergency_stop(DRIVER, .1)
    elif kind == "away":
        model.away(DRIVER, "ẩn trang", .1)
    else:
        model.tick(.45)
    assert model.snapshot()["target"] is None
    assert model.throttle == model.steer == 0
    model.route_action(DRIVER, old, "start", None, .46)
    assert model.snapshot()["target"] is None
    if kind in ("estop", "away", "timeout"):
        assert link.sent_arm[-1] is False


def test_stale_gps():
    """AC5 – nhịp người lái không thay được dữ liệu GPS."""
    model, link = running()
    for t in (.3, .6, .9, 1.2):
        model.route_action(DRIVER, model.epoch, "alive", None, t)
        link.push(Heartbeat(INFO, armed=True))
        link.push(Attitude(0, 0, 0, 0))
        model.tick(t)
    assert model.throttle == 0 and link.sent_arm[-1] is False


def test_route_does_not_resume_after_reconnect():
    """AC5 – xe mất tín hiệu rồi kết nối lại không tiếp tục chạy."""
    model, link = running()
    model.tick(3.1)
    link.push(Heartbeat(INFO, armed=True))
    model.tick(3.2)
    assert model.snapshot()["target"] is None
    assert link.sent_drive[-1] == (0, 0)


def test_route_stops_if_vehicle_is_stuck():
    """AC2 – điểm không tới được thì hủy lệnh sau 5 giây không tiến triển."""
    model, link = running()
    for i in range(1, 28):
        now = i / 5
        link.push(Heartbeat(INFO, armed=True))
        link.push(Attitude(0, 0, 0, 0))
        link.push(GpsPosition(0, 0))
        model.route_action(DRIVER, model.epoch, "alive", None, now)
        model.tick(now)
    assert model.snapshot()["target"] is None
    assert link.sent_arm[-1] is False


def test_active_route_is_read_only():
    """AC6 – kể cả người lái phải hủy chạy trước khi sửa."""
    model, _ = running()
    original = model.snapshot()["route"]
    for user in (DRIVER, OTHER):
        for action in ("clear", "undo", "add"):
            model.route_action(user, model.epoch, action, [3, 3], .2)
    assert model.snapshot()["route"] == original


def test_late_heartbeat_and_wrong_driver_do_not_extend_timeout():
    """AC5, AC6 – người xem hoặc bản tin quá trễ không giữ được quyền chạy."""
    model, link = running()
    model.route_action(OTHER, model.epoch, "alive", None, .35)
    model.route_action(DRIVER, model.epoch, "alive", None, .42)
    model.tick(.43)
    assert link.sent_arm[-1] is False and model.throttle == 0


def test_stale_direction_cancels_route():
    """AC5 – tọa độ còn mới nhưng thiếu hướng thì phải khóa."""
    model, link = running()
    for t in (.25, .5, .75, 1.0, 1.25):
        link.push(GpsPosition(0, 0))
        model.route_action(DRIVER, model.epoch, "alive", None, t)
        model.tick(t)
    assert model.target is None and link.sent_arm[-1] is False


def test_route_start_and_manual_takeover_on_websocket():
    """AC1–3, AC6 – hai trang dùng chung đường và đổi lượt khi giành lái."""
    import asyncio
    import json
    from rover.web.controller import Client, FleetController

    model, link = prepare()
    from unittest.mock import AsyncMock

    driver = Client(AsyncMock(), "a")
    viewer = Client(None, "b")
    driver.model = viewer.model = model
    controller = FleetController([model], lambda: .1)
    model.driver = driver

    def handle(client, **message):
        asyncio.run(controller._handle(client, json.dumps(message)))

    handle(driver, type="route", action="add", point=[8, 0], epoch=model.epoch)
    handle(viewer, type="route", action="start", epoch=model.epoch)
    assert model.target is None
    old = model.epoch
    handle(driver, type="route", action="start", epoch=old)
    handle(driver, type="drive", epoch=old, throttle=0, steer=0)
    model.tick(.15)
    shown = controller._state(viewer, {model: model.snapshot()})
    assert shown["role"] == "viewer" and shown["target"] == 0
    assert shown["route"] == [(8, 0)] and model.throttle > 0
    handle(driver, type="drive", epoch=model.epoch, throttle=0, steer=0)
    assert model.target is None and link.sent_drive[-1] == (0, 0)
