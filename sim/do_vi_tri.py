"""Đo xem vị trí nào của xe đúng hơn so với vị trí thật trong Gazebo: LOCAL_POSITION_NED hay GPS.

Bật sim/sim.sh và máy chủ, vào lái xe trên trang web, rồi trong lúc lái chạy (bằng Python của hệ thống vì cần gz.transport13):
    /usr/bin/python3 sim/do_vi_tri.py                          xe đầu tiên, 60 giây, bản đồ rover
    /usr/bin/python3 sim/do_vi_tri.py --map city --seconds 30
Kết quả từng lúc ghi vào file CSV, sai lệch in ra màn hình. Nghe cổng 14550 (PX4 gửi cho QGroundControl), nên phải tắt QGroundControl.
"""

import argparse
import csv
import math
import os
import sys
import time

EARTH_RADIUS = 6371000.0


def main () -> int:
    parser = argparse .ArgumentParser (description = "Đo sai lệch vị trí của xe so với Gazebo")
    parser .add_argument ("--map", default = "rover", help = "tên bản đồ đang chạy")
    parser .add_argument ("--instance", type = int, default = 0, help = "số thứ tự của xe, đếm từ 0")
    parser .add_argument ("--model", default = "rover_ackermann", help = "tên mẫu xe, không có số ở cuối")
    parser .add_argument ("--seconds", type = float, default = 60.0)
    parser .add_argument ("--out", default = "/tmp/do_vi_tri.csv")
    args = parser .parse_args ()

    os .environ .setdefault ("GZ_IP", "127.0.0.1")  # như sim.sh; phải đặt trước khi nạp gz
    from gz .msgs10 .pose_v_pb2 import Pose_V
    from gz .transport13 import Node
    from pymavlink import mavutil

    name = f"{args .model}_{args .instance}"
    truth = {}

    def on_pose (message) -> None:
        for pose in message .pose:
            if pose .name == name:
                # Gazebo: x là Đông, y là Bắc; đổi sang (Bắc, Đông) như PX4.
                truth ["now"] = (pose .position .y, pose .position .x)

    node = Node ()
    node .subscribe (Pose_V, f"/world/{args .map}/dynamic_pose/info", on_pose)
    link = mavutil .mavlink_connection ("udpin:127.0.0.1:14550", dialect = "common")

    rows, latest = [], {}
    started = time .monotonic ()
    while time .monotonic () - started < args .seconds:
        message = link .recv_match (type = ["LOCAL_POSITION_NED", "GPS_RAW_INT"], blocking = True, timeout = 0.5)
        if message is None or message .get_srcSystem () != args .instance + 1:
            continue
        if message .get_type () == "GPS_RAW_INT":
            if message .fix_type >= 3:
                latest ["gps"] = (math .radians (message .lat / 1e7), math .radians (message .lon / 1e7))
        else:
            latest ["local"] = (message .x, message .y)
        # Mỗi gói GPS một dòng: GPS thưa hơn, nên lúc này cả ba số đều mới.
        if message .get_type () == "GPS_RAW_INT" and "now" in truth and len (latest) == 2:
            rows .append ((time .monotonic () - started, truth ["now"], latest ["local"], latest ["gps"]))
    if not rows:
        print (f"Không đủ số liệu: Gazebo {'có' if truth else 'KHÔNG có'} xe {name}, PX4 gửi được: {', ' .join (latest) or 'không có gì'}")
        return 1

    _, truth0, local0, gps0 = rows [0]
    errors = {"LOCAL_POSITION_NED": [], "GPS_RAW_INT": []}
    path, before = 0.0, (0.0, 0.0)
    with open (args .out, "w", newline = "", encoding = "utf-8") as file:
        writer = csv .writer (file)
        writer .writerow (["giay", "that_bac", "that_dong", "local_bac", "local_dong", "gps_bac", "gps_dong"])
        for at, true, local, gps in rows:
            # Trừ điểm đầu của từng nguồn, vì mỗi nguồn có gốc tọa độ riêng.
            true = (true [0] - truth0 [0], true [1] - truth0 [1])
            local = (local [0] - local0 [0], local [1] - local0 [1])
            gps = ((gps [0] - gps0 [0]) * EARTH_RADIUS, (gps [1] - gps0 [1]) * EARTH_RADIUS * math .cos (gps0 [0]))
            errors ["LOCAL_POSITION_NED"] .append (math .dist (true, local))
            errors ["GPS_RAW_INT"] .append (math .dist (true, gps))
            path, before = path + math .dist (true, before), true
            writer .writerow ([f"{v:.3f}" for v in (at, *true, *local, *gps)])
    print (f"{len (rows)} mẫu, xe đi {path:.1f} m, ghi vào {args .out}")
    for source, values in errors .items ():
        print (f"{source:18}: lệch trung bình {sum (values) / len (values):.2f} m, lớn nhất {max (values):.2f} m, lúc cuối {values [-1]:.2f} m")
    if path < 5:
        print ("Xe đi chưa tới 5 m nên kết quả chưa nói lên gì, hãy lái trong lúc đo.")
    return 0


if __name__ == "__main__":
    sys .exit (main ())
