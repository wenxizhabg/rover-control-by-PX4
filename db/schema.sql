-- Tạo database lưu lịch sử lái. Chạy một lần, chạy lại cũng không mất dữ liệu:
--     sudo mysql < db/schema.sql
-- Tài khoản rover chỉ vào được từ chính máy này và chỉ đụng được database rover.

CREATE DATABASE IF NOT EXISTS rover CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_as_ci;
CREATE USER IF NOT EXISTS 'rover'@'localhost' IDENTIFIED BY 'rover';
GRANT SELECT, INSERT, UPDATE, DELETE ON rover.* TO 'rover'@'localhost';
USE rover;

-- Người lái. Tên không phân biệt hoa thường nhưng phân biệt dấu ("Hoàng" khác "Hoang").
CREATE TABLE IF NOT EXISTS operators (
    id   INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(20) NOT NULL UNIQUE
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
    vehicle_id INT NOT NULL,
    session_id CHAR(32),
    at         DATETIME(3) NOT NULL,
    text       VARCHAR(255) NOT NULL,
    FOREIGN KEY (vehicle_id) REFERENCES vehicles (id),
    FOREIGN KEY (session_id) REFERENCES sessions (id)
);

-- Đường xe chạy trong một lần lái, 5 điểm mỗi giây. x là hướng Bắc, y là hướng Đông (m); heading (rad), 0 là hướng Bắc,
-- tăng theo chiều kim đồng hồ; speed (m/s) để trống là lúc đó không biết vận tốc.
CREATE TABLE IF NOT EXISTS track_points (
    id         BIGINT AUTO_INCREMENT PRIMARY KEY,
    session_id CHAR(32) NOT NULL,
    at         DATETIME(3) NOT NULL,
    x          FLOAT NOT NULL,
    y          FLOAT NOT NULL,
    heading    FLOAT NOT NULL,
    speed      FLOAT,
    FOREIGN KEY (session_id) REFERENCES sessions (id),
    INDEX (session_id, at)
);
