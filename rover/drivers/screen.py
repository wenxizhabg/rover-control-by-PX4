"""Tầng 4 – driver cửa sổ và bàn phím bằng pygame (hiện thực Screen), và đồng hồ hệ thống (hiện thực Clock).

Vì sao dùng pygame thay cho terminal (curses): lái kiểu game cần biết phím nào ĐANG GIỮ và lúc nào NHẢ ra
(ví dụ giữ W + A để vừa tiến vừa rẽ). Terminal chỉ nhận được ký tự vừa gõ, không có sự kiện nhả phím; pygame có đủ cả hai.
Phần hiển thị cố ý đơn giản: chỉ in các dòng chữ do tầng 2 dựng sẵn bằng font đơn cách, giống một terminal.
"""

import os
import time

# Tắt dòng chào "Hello from the pygame community" mà pygame in ra khi import.
os .environ .setdefault ("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

from rover .core .model import InputState

# Kích thước cửa sổ (điểm ảnh), cỡ chữ, khoảng cách dòng và số vòng lặp mỗi giây.
# 30 vòng / giây nghĩa là gửi MANUAL_CONTROL khoảng 30 lần / giây, nhanh hơn nhiều mức tối thiểu 2 lần / giây PX4 cần.
WIDTH, HEIGHT = 1000, 600
FONT_SIZE = 16
LINE_HEIGHT = 22
MARGIN = 16
FPS = 30

BACKGROUND = (12, 12, 12)
FOREGROUND = (215, 215, 215)

# Font đơn cách có đủ dấu tiếng Việt (kể cả chữ hai dấu như "ế", "ố"); thử lần lượt, máy nào thiếu thì pygame dùng font mặc định.
# Không dùng DejaVu Sans Mono: font này thiếu các chữ hai dấu nên hiện sai "KẾT NỐI".
FONT_NAMES = "liberationmono,freemono,couriernew"

# Các phím lái cần biết trạng thái giữ / nhả, theo tên dùng trong InputState.
HELD_KEYS: dict [str, int] = {
    "w": pygame .K_w,
    "a": pygame .K_a,
    "s": pygame .K_s,
    "d": pygame .K_d,
    "space": pygame .K_SPACE,
}


def key_name (key: int) -> str:
    """Tên phím theo quy ước của InputState: "w", "1", "space"; phím số ở bàn phím số "[1]" cũng thành "1"."""
    return pygame .key .name (key) .strip ("[]") .lower ()


class PygameScreen:
    """Cửa sổ in các dòng chữ và đọc bàn phím (phím đang giữ, phím vừa bấm)."""

    def __init__ (self) -> None:
        pygame .init ()
        self ._closed = False
        self ._window = pygame .display .set_mode ((WIDTH, HEIGHT))
        pygame .display .set_caption ("Rover Control – PX4")
        self ._ticker = pygame .time .Clock ()
        self ._font = pygame .font .SysFont (FONT_NAMES, FONT_SIZE)

    def read_input (self) -> InputState:
        """Chờ tới vòng kế (giữ nhịp FPS), rồi đọc mọi sự kiện bàn phím từ lần đọc trước."""
        self ._ticker .tick (FPS)

        pressed: list [str] = []
        closed = False
        for event in pygame .event .get ():
            if event .type == pygame .QUIT:
                closed = True
            elif event .type == pygame .KEYDOWN:
                pressed .append (key_name (event .key))

        state = pygame .key .get_pressed ()
        held = frozenset (name for name, key in HELD_KEYS .items () if state [key])
        return InputState (held = held, pressed = tuple (pressed), closed = closed)

    def draw (self, lines: list [str]) -> None:
        """Xóa cửa sổ rồi in từng dòng từ trên xuống; dòng thừa so với chiều cao cửa sổ bị bỏ."""
        self ._window .fill (BACKGROUND)
        max_rows = (HEIGHT - 2 * MARGIN) // LINE_HEIGHT
        for row, line in enumerate (lines [:max_rows]):
            if line:
                surface = self ._font .render (line, True, FOREGROUND)
                self ._window .blit (surface, (MARGIN, MARGIN + row * LINE_HEIGHT))
        pygame .display .flip ()

    def close (self) -> None:
        """Đóng cửa sổ pygame; gọi nhiều lần không gây lỗi."""
        if self ._closed:
            return
        self ._closed = True
        pygame .quit ()


class SystemClock:
    """Đồng hồ hệ thống chỉ tăng, không phụ thuộc giờ lịch."""

    def now (self) -> float:
        """Trả thời gian hiện tại theo giây từ time.monotonic ()."""
        return time .monotonic ()
