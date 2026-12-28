"""Tạo city.sdf cho Gazebo mới từ small_city.world (Gazebo cũ). Chỉ cần chạy lại khi muốn đổi bản đồ:

    curl -O https://raw.githubusercontent.com/leonhartyao/gazebo_models_worlds_collection/cce115b82691b7c529a02f47e5efa391145a4ca1/worlds/small_city.world
    python spikes/web/worlds/make_city.py small_city.world ~/PX4-Autopilot/Tools/simulation/gz/worlds/rover.sdf > spikes/web/worlds/city.sdf

Khác bản gốc:
- Nhà, cây, ô tô lấy từ kho Gazebo Fuel (OpenRobotics) thay cho kho mẫu của Gazebo cũ.
- Mặt đất, ánh sáng, tọa độ, bước vật lý lấy từ bản đồ rover của PX4, để xe chạy giống như trên bản đồ cũ.
- Đường vẽ bằng hộp mỏng, vì Gazebo mới không vẽ thẻ <road>. Vỉa hè hạ thấp vì bản gốc cũng không cản xe.
- Bỏ đồi, mặt nước vì Fuel không có mẫu (đồi trong bản gốc chỉ là hình, xe không leo lên được); bỏ bến tàu, cầu vì hết nước.
- Bớt cột điện và cây; bỏ đèn giao thông (mẫu trên Fuel bị thiếu file) và chiếc ô tô chắn ngay trước chỗ xe xuất phát.
"""

import sys
import xml.etree.ElementTree as ET

FUEL = "https://fuel.gazebosim.org/1.0/OpenRobotics/models/"
SPECIAL = {"osrf_first_office": "OSRF First Office", "suv": "SUV"}
DROP = {"city_terrain", "ocean", "pier", "truss_bridge", "stop_light_post"}
DROP_NAMES = {"hatchback_blue_252"}
KEEP_EVERY = {"telephone_pole": 3, "pine_tree": 3, "oak_tree": 2}
# Các mẫu này khai màu theo kiểu Gazebo cũ nên hiện đen kịt. Dựng lại từ hình và ảnh bề mặt có sẵn trong gói Fuel (bản 3).
# kiểu -> (file hình, ảnh bề mặt, tỷ lệ, độ cao)
RECOLOR = {
    "house_1": ("house_1.dae", "House_1_Diffuse.png", "1.5 1.5 1.5", 0),
    "house_2": ("house_2.dae", "House_2_Diffuse.png", "1.5 1.5 1.5", 0),
    "house_3": ("house_3.dae", "House_3_Diffuse.png", "1.5 1.5 1.5", 0),
    "gas_station": ("gas_station.dae", "GasStation_Diffuse.png", "1 1 1", 0),
    "fast_food": ("fast_food.dae", "FastFood_Diffuse.png", "3 3 2", 3.15931296),
}
HEADER = """
  Thành phố nhỏ cho Gazebo mới, tạo bằng make_city.py. Đừng sửa tay.
  Bố cục  : small_city.world, https://github.com/leonhartyao/gazebo_models_worlds_collection (commit cce115b), giấy phép GPL-3.0.
            File này là bản sửa đổi của file đó nên cũng theo GPL-3.0.
  Mẫu nhà, cây, xe: Gazebo Fuel, OpenRobotics, giấy phép CC0 1.0. Gazebo tự tải về lần chạy đầu.
  Mặt đất, ánh sáng: rover.sdf của PX4-Autopilot, giấy phép BSD-3-Clause.
"""


def fuel_uri (name: str) -> str:
    return FUEL + SPECIAL .get (name, name .replace ("_", " ") .capitalize ())


def include (name: str, uri: str, pose: str) -> ET .Element:
    element = ET .Element ("include")
    for tag, text in (("uri", uri), ("name", name), ("static", "true"), ("pose", " " .join (pose .split ()))):
        ET .SubElement (element, tag) .text = text
    return element


def add (parent: ET .Element, path: str, text: str | None = None) -> ET .Element:
    """Tạo lần lượt các thẻ trong path ("a/b/c") rồi trả thẻ cuối."""
    for tag in path .split ("/"):
        parent = ET .SubElement (parent, tag)
    parent .text = text
    return parent


def building (kind: str, name: str, pose: str) -> ET .Element:
    """Một mẫu Fuel; mẫu trong RECOLOR thì dựng lại với cách khai màu của Gazebo mới."""
    if kind not in RECOLOR:
        return include (name, fuel_uri (kind), pose)
    mesh, texture, scale, height = RECOLOR [kind]
    files = f"{FUEL .replace ('OpenRobotics', 'openrobotics')}{kind .replace ('_', ' ')}/3/files"
    model = ET .Element ("model", name = name)
    add (model, "static", "true")
    add (model, "pose", " " .join (pose .split ()))
    link = ET .SubElement (model, "link", name = "link")
    add (link, "pose", f"0 0 {height} 0 0 0")
    for part in ("collision", "visual"):
        shape = add (ET .SubElement (link, part, name = part), "geometry/mesh")
        add (shape, "uri", f"{files}/meshes/{mesh}")
        add (shape, "scale", scale)
    material = add (link .find ("visual"), "material")
    add (material, "diffuse", "1 1 1 1")
    add (material, "specular", "0.1 0.1 0.1 1")
    metal = add (material, "pbr/metal")
    add (metal, "albedo_map", f"{files}/materials/textures/{texture}")
    add (metal, "metalness", "0")
    add (metal, "roughness", "0.9")
    return model


def visual_model (name: str, pose: str, geometry: ET .Element, color: str) -> ET .Element:
    model = ET .Element ("model", name = name)
    ET .SubElement (model, "static") .text = "true"
    ET .SubElement (model, "pose") .text = pose
    visual = ET .SubElement (ET .SubElement (model, "link", name = "link"), "visual", name = "visual")
    ET .SubElement (visual, "cast_shadows") .text = "false"
    visual .append (geometry)
    material = ET .SubElement (visual, "material")
    for tag in ("ambient", "diffuse"):
        ET .SubElement (material, tag) .text = color
    return model


def road (element: ET .Element, height: float) -> ET .Element:
    width = float (element .findtext ("width"))
    (x1, y1, _), (x2, y2, _) = [[float (v) for v in point .text .split ()] for point in element .findall ("point")]
    size = (abs (x2 - x1) or width, abs (y2 - y1) or width, height)
    geometry = ET .Element ("geometry")
    ET .SubElement (ET .SubElement (geometry, "box"), "size") .text = " " .join (map (str, size))
    return visual_model (element .get ("name"), f"{(x1 + x2) / 2} {(y1 + y2) / 2} {height / 2} 0 0 0", geometry, "0.12 0.12 0.13 1")


def sidewalk (element: ET .Element) -> ET .Element:
    geometry = element .find (".//visual/geometry")
    geometry .find ("polyline/height") .text = "0.03"
    return visual_model (element .get ("name"), "0 0 0 0 0 0", geometry, "0.55 0.55 0.55 1")


def main () -> None:
    city = ET .parse (sys .argv [1]) .getroot () .find ("world")
    root = ET .parse (sys .argv [2]) .getroot ()
    world = root .find ("world")
    world .set ("name", "city")
    seen: dict [str, int] = {}
    for element in city:
        name = element .get ("name", "")
        if element .tag == "include":
            kind = element .findtext ("uri") .removeprefix ("model://") .strip ()
            label = (element .findtext ("name") or kind) .strip ()
            seen [kind] = seen .get (kind, 0) + 1
            if kind in DROP or label in DROP_NAMES or seen [kind] % KEEP_EVERY .get (kind, 1):
                continue
            world .append (building (kind, label, element .findtext ("pose")))
        elif element .tag == "road" and name != "sandy_path":
            # Đường dọc cao hơn đường ngang chút xíu để chỗ giao nhau không bị nhấp nháy.
            world .append (road (element, 0.014 if name .startswith ("road_y") else 0.010))
        elif name .startswith ("sidewalk"):
            world .append (sidewalk (element))
        elif name .startswith (("gas_station", "asphalt_plane")):
            world .append (building (name .rsplit ("_", 1) [0], name, element .findtext ("pose")))
    ET .indent (root)
    print ('<?xml version="1.0" encoding="UTF-8"?>\n<!--' + HEADER + "-->\n" + ET .tostring (root, encoding = "unicode"))


if __name__ == "__main__":
    main ()
