"""Thiết lập một lần cho MySQL cục bộ bằng tài khoản quản trị qua Unix socket."""

from configparser import ConfigParser
import os
import secrets
import subprocess

import pymysql

from rover .drivers .mysql_history import mysql_config_path


def _admin_sql (sql: str) -> str:
    result = subprocess .run (
        ["sudo", "-n", "mysql", "--no-defaults", "--protocol=socket", "--user=root",
         "--batch", "--skip-column-names", "--raw"],
        input = sql + "\n", text = True, capture_output = True, check = True)
    return result .stdout .strip ()


def setup () -> None:
    path = mysql_config_path ()
    if path .exists ():
        print (f"Đã có cấu hình MySQL tại {path}.")
        return
    path .parent .mkdir (mode = 0o700, parents = True, exist_ok = True)
    subprocess .run (["sudo", "-v"], check = True)
    socket = _admin_sql ("SELECT @@socket;")
    account = "rover_app_" + secrets .token_hex (8)
    password = secrets .token_urlsafe (24) + "aA9-"
    identity = f"'{account}'@'localhost'"
    _admin_sql (f"CREATE USER {identity} IDENTIFIED BY '{password}';")
    try:
        _admin_sql (f"GRANT SELECT, INSERT, UPDATE, CREATE, ALTER, REFERENCES ON rover.* TO {identity};")
        with pymysql .connect (user = account, password = password, unix_socket = socket, connect_timeout = 3):
            pass
        config = ConfigParser (interpolation = None)
        config ["mysql"] = {"unix_socket": socket, "user": account, "password": password, "database": "rover"}
        fd = os .open (path, os .O_WRONLY | os .O_CREAT | os .O_EXCL, 0o600)
        try:
            with os .fdopen (fd, "w", encoding = "utf-8") as output:
                config .write (output)
        except BaseException:
            path .unlink ()
            raise
    except BaseException:
        try:
            _admin_sql (f"DROP USER IF EXISTS {identity};")
        except (OSError, subprocess .CalledProcessError):
            print ("Không thu hồi được tài khoản MySQL vừa tạo.")
        raise
    print (f"Đã lưu cấu hình MySQL tại {path}. Có thể chạy máy chủ web.")


def main () -> None:
    try:
        setup ()
    except (OSError, subprocess .CalledProcessError, pymysql .MySQLError):
        # Lỗi của lệnh tạo tài khoản có thể chứa câu SQL có mật khẩu.
        raise SystemExit ("Không thiết lập được MySQL. Kiểm tra dịch vụ và quyền sudo mysql.") from None


if __name__ == "__main__":
    main ()
