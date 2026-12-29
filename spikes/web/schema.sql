CREATE TABLE IF NOT EXISTS operators (
    id   INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(32) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS vehicles (
    id      INT AUTO_INCREMENT PRIMARY KEY,
    name    VARCHAR(20) NOT NULL UNIQUE,
    profile VARCHAR(20) NOT NULL
);

-- Một lần lái: từ lúc bấm Lái tới lúc hết quyền lái. ended_at để trống là đang lái, hoặc máy chủ bị tắt ngang.
CREATE TABLE IF NOT EXISTS sessions (
    id          CHAR(32) PRIMARY KEY,
    operator_id INT NOT NULL,
    vehicle_id  INT NOT NULL,
    started_at  DATETIME(3) NOT NULL,
    ended_at    DATETIME(3),
    end_reason  VARCHAR(100),
    FOREIGN KEY (operator_id) REFERENCES operators (id),
    FOREIGN KEY (vehicle_id) REFERENCES vehicles (id),
    INDEX (started_at)
);

-- Nhật ký. session_id để trống là việc xảy ra khi không có ai lái (ví dụ mất tín hiệu xe).
CREATE TABLE IF NOT EXISTS events (
    id         BIGINT AUTO_INCREMENT PRIMARY KEY,
    event_key  CHAR(32) NOT NULL UNIQUE,
    vehicle_id INT NOT NULL,
    session_id CHAR(32),
    at         DATETIME(3) NOT NULL,
    text       VARCHAR(255) NOT NULL,
    FOREIGN KEY (vehicle_id) REFERENCES vehicles (id),
    FOREIGN KEY (session_id) REFERENCES sessions (id)
);
