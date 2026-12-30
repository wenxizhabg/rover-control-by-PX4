"""Nhận diện thay đổi hoạt động đã ổn định để ghi nhật ký."""

SETTLE_S = 0.5
TURN_FROM = 0.2
IDLE = (0, 0)


class Activity:
    def __init__ (self) -> None:
        self ._logged = IDLE
        self ._candidate = None
        self ._since = 0.0
        self ._powered_at = float ("-inf")

    def update (self, throttle: float, steer: float, speed: float | None, gps_at: float, now: float) -> str | None:
        if throttle:
            self ._powered_at = now
            # Chia ga thành nhóm 20% để dao động nhỏ không tạo thêm dòng.
            level = max (1, round (abs (throttle) * 5)) * (1 if throttle > 0 else -1)
            turn = 0 if abs (steer) < TURN_FROM else (1 if steer > 0 else -1)
            key = (level, turn)
        elif speed == 0 and gps_at > self ._powered_at:
            key = IDLE
        else:
            # Mất GPS hoặc còn trôi cắt quãng thời gian xác nhận đứng yên.
            self ._candidate = None
            return None

        if key != self ._candidate:
            self ._candidate, self ._since = key, now
        if key == self ._logged or now - self ._since < SETTLE_S:
            return None
        self ._logged = key
        if key == IDLE:
            return "đã dừng, đứng yên"
        direction = "chạy tới" if throttle > 0 else "chạy lùi"
        turning = {-1: ", rẽ trái", 0: "", 1: ", rẽ phải"} [key [1]]
        motion = "tốc độ chưa rõ" if speed is None else f"{speed:.1f}" .replace (".", ",") + " m/s"
        return f"{direction}, ga {abs (throttle):.0%}{turning}, {motion}"
