"""Kiểm tra tầng 4 – driver PygameScreen ở chế độ không cửa sổ (SDL dummy), để chạy được trên máy không có màn hình; và SystemClock."""

import pytest

from rover .core .view import Snapshot, render


@pytest .fixture
def screen (monkeypatch):
    """Tạo PygameScreen với driver hình "dummy" (vẽ vào bộ nhớ, không mở cửa sổ thật)."""
    monkeypatch .setenv ("SDL_VIDEODRIVER", "dummy")
    from rover .drivers .screen import PygameScreen

    created = PygameScreen ()
    yield created
    created .close ()


def test_keydown_events_become_pressed_keys_in_order (screen):
    # Đầu vào: hai sự kiện bấm phím R rồi phím số 2 ở bàn phím số.
    import pygame

    pygame .event .post (pygame .event .Event (pygame .KEYDOWN, key = pygame .K_r))
    pygame .event .post (pygame .event .Event (pygame .KEYDOWN, key = pygame .K_KP2))
    state = screen .read_input ()

    # Mong đợi: pressed theo đúng thứ tự, tên phím viết thường, "[2]" thành "2"; không đóng cửa sổ.
    assert state .pressed == ("r", "2")
    assert state .closed is False


def test_window_close_event_sets_closed (screen):
    # Đầu vào: sự kiện người dùng bấm nút đóng cửa sổ.
    import pygame

    pygame .event .post (pygame .event .Event (pygame .QUIT))

    # Mong đợi: closed = True để app thoát.
    assert screen .read_input () .closed is True


def test_draw_lines_does_not_fail (screen):
    # Đầu vào: khung chữ thô do render dựng, có chữ tiếng Việt hai dấu, dòng rỗng, và nhiều dòng hơn chiều cao cửa sổ.
    lines = render (Snapshot (log = [(1.0, "kết nối WAITING -> CONNECTED")])) + ["thừa"] * 50

    # Mong đợi: vẽ không lỗi; dòng thừa bị bỏ.
    screen .draw (lines)


def test_close_twice_is_safe (screen):
    screen .close ()
    screen .close ()


def test_system_clock_uses_monotonic_time (monkeypatch):
    from rover .drivers import screen as screen_module

    monkeypatch .setattr (screen_module .time, "monotonic", lambda: 12.5)
    assert screen_module .SystemClock () .now () == 12.5
