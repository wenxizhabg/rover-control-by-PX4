from pathlib import Path

import pytest

from world import world_name


def test_city ():
    assert world_name (Path (__file__) .with_name ("worlds") / "city.sdf") == "city"


def test_default_yard ():
    import xml.etree.ElementTree as ET
    folder = Path (__file__) .parent
    path = folder / "worlds/yard.sdf"
    assert world_name (path) == "yard"
    assert "worlds/yard.sdf" in (folder / "sim.sh") .read_text ()
    root = ET .parse (path)
    assert not root .findall (".//uri")
    for name in ("ground", "up", "down", "bank", "bridge"):
        link = root .find (f".//link[@name='{name}']")
        for field in ("pose", "geometry/box/size"):
            assert link .findtext ("visual/" + field) == link .findtext ("collision/" + field)
    assert root .findtext (".//link[@name='ground']/collision/geometry/box/size") == "60 60 0.2"


def test_custom_world (tmp_path):
    path = tmp_path / "san thu.sdf"
    path .write_text ('<sdf><world name="yard"><uri>mesh.stl</uri></world></sdf>')
    with pytest .raises (ValueError):
        world_name (path)
    (tmp_path / "mesh.stl") .touch ()
    assert world_name (path) == "yard"


@pytest.mark.parametrize ("xml", ["<", "<sdf/>", '<sdf><world name="a/b"/></sdf>'])
def test_invalid_world (tmp_path, xml):
    path = tmp_path / "map.sdf"
    path .write_text (xml)
    with pytest .raises (ValueError):
        world_name (path)
