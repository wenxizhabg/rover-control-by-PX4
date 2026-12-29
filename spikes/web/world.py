"""Đọc tên world từ SDF để PX4 và Gazebo dùng cùng một sân."""

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def world_name (path: Path) -> str:
    if path .suffix .lower () != ".sdf":
        raise ValueError ("Cần file .sdf")
    try:
        root = ET .parse (path) .getroot ()
    except ET .ParseError as error:
        raise ValueError (f"XML lỗi: {error}") from error
    worlds = root .findall ("world")
    if root .tag != "sdf" or len (worlds) != 1:
        raise ValueError ("File SDF cần đúng một world")
    name = worlds [0] .get ("name", "")
    if not re .fullmatch (r"[A-Za-z0-9_-]+", name):
        raise ValueError ("Tên world cần dùng chữ, số, dấu gạch ngang hoặc gạch dưới")
    for node in root .iter ("uri"):
        uri = (node .text or "") .strip ()
        if uri .startswith (("http://", "https://", "model://")):
            continue
        if not uri or not (path .parent / uri .removeprefix ("file://")) .exists ():
            raise ValueError (f"Thiếu tài nguyên: {uri}")
    return name


if __name__ == "__main__":
    try:
        print (world_name (Path (sys .argv [1])))
    except (ValueError, OSError) as error:
        sys .exit (f"Không mở được bản đồ: {error}")
