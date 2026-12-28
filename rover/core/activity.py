"""Mô tả xe đang làm gì để ghi nhật ký, ví dụ "chạy tới, ga 60%, rẽ trái, 1.8 m/s"."""

SETTLE_S = 0.5      # phải giữ nguyên chừng này mới ghi, để kéo cần qua lại không ghi ra cả chục dòng
TURN_FROM = 0.2     # cần lái lệch từ mức này mới coi là rẽ
IDLE = (0, 0)


class Activity:
    """Gọi update đều đặn; trả một câu khi xe chuyển sang việc khác, còn lại trả None."""

    def __init__ (self) -> None:
        self ._logged = IDLE
        self ._current = IDLE
        self ._since = 0.0

    def update (self, throttle: float, steer: float, speed: float, now: float) -> str | None:
        if throttle:
            # Ga chia mức 20%: chỉnh ga chút ít thì không ghi thêm.
            level = max (1, round (abs (throttle) * 5)) * (1 if throttle > 0 else -1)
            turn = 0 if abs (steer) < TURN_FROM else (1 if steer > 0 else -1)
            key = (level, turn)
        elif speed > 0:
            return None  # hết ga nhưng còn trôi: đợi dừng hẳn
        else:
            key = IDLE
        if key != self ._current:
            self ._current, self ._since = key, now
        if key == self ._logged or now - self ._since < SETTLE_S:
            return None
        self ._logged = key
        if key == IDLE:
            return "đã dừng, đứng yên"
        way = "chạy tới" if throttle > 0 else "chạy lùi"
        side = {0: "", 1: ", rẽ phải", -1: ", rẽ trái"} [key [1]]
        return f"{way}, ga {abs (throttle):.0%}{side}, {speed:.1f} m/s"
