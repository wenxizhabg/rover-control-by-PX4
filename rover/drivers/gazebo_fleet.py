"""Quản lý từng tiến trình PX4 trong sân Gazebo riêng của phiên mô phỏng."""

import asyncio
import json
import os
import re
import signal
import tempfile
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from rover .drivers .gazebo_camera import GazeboCamera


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


class GazeboFleet:
    """Mỗi vị trí gắn với một PX4 và một mô hình trong cùng phiên Gazebo."""

    def __init__ (self, profile: str = "ackermann"):
        self ._model, self ._autostart = {
            "ackermann": ("rover_ackermann", "51000"),
            "r1": ("r1_rover", "4009"),
        } [profile]
        self ._env = os .environ .copy ()
        self ._world = self ._env ["PX4_GZ_WORLD"]
        if not self ._env .get ("GZ_PARTITION"):
            raise RuntimeError ("Hãy mở sân riêng bằng sim/sim.sh")
        self ._build = Path (self ._env ["PX4_DIR"]) / "build/px4_sitl_default"
        self ._processes = {}
        self ._cameras = {}
        self ._camera_limit = int (self ._env .get ("CAMERAS", "2"))
        self ._locks = [asyncio .Lock () for _ in range (4)]

    def _lock (self, slot: int) -> asyncio .Lock:
        if type (slot) is not int or not 0 <= slot < len (self ._locks):
            raise ValueError ("Vị trí xe phải từ 0 đến 3")
        return self ._locks [slot]

    async def _gz (self, *args: str) -> str:
        proc = await asyncio .create_subprocess_exec (
            "gz", *args, env = self ._env, stdout = asyncio .subprocess .PIPE)
        try:
            output, _ = await asyncio .wait_for (proc .communicate (), 8)
        finally:
            if proc .returncode is None:
                proc .kill ()
                await proc .wait ()
        if proc .returncode:
            raise RuntimeError ("Gazebo không trả lời yêu cầu " + args [0])
        return output .decode ()

    async def _present (self, slot: int) -> bool:
        listing = await self ._gz ("model", "--list")
        if f"world [{self ._world}]" not in listing or "Available models:" not in listing:
            raise RuntimeError ("Không xác nhận được danh sách mô hình trên sân")
        return any (line .strip () == f"- {self ._model}_{slot}" for line in listing .splitlines ())

    def camera (self, slot):
        return self ._cameras .get (slot)

    async def _create_camera_model (self, slot, x, y):
        name = f"{self ._model}_{slot}"
        topic = f"/camera/{slot}"
        directory = Path (self ._env ["PX4_DIR"]) / "Tools/simulation/gz/models"
        model = ET .parse (directory / self ._model / "model.sdf")
        model .find ("model") .set ("name", name)
        model .find ("model/link[@name='base_link']") .append (ET .fromstring (f"""
            <sensor name="front" type="camera">
              <pose>0 0 0.55 0 0 0</pose>
              <topic>{topic}</topic><update_rate>30</update_rate><always_on>1</always_on>
              <camera><horizontal_fov>1.4</horizontal_fov>
                <image><width>1600</width><height>900</height></image>
                <clip><near>0.05</near><far>300</far></clip>
              </camera>
            </sensor>"""))
        sdf = json .dumps (ET .tostring (model .getroot (), encoding = "unicode"))
        output = await self ._gz (
            "service", "-s", f"/world/{self ._world}/create",
            "--reqtype", "gz.msgs.EntityFactory", "--reptype", "gz.msgs.Boolean", "--timeout", "5000",
            "--req", f'sdf: {sdf}, pose: {{position: {{x: {x}, y: {y}, z: 0.2}}}}')
        if "data: true" not in output:
            raise RuntimeError ("Gazebo chưa nhận xe gắn camera")
        camera = GazeboCamera (topic, self ._env)
        self ._cameras [slot] = camera
        await camera .start ()
        return name

    async def _start (self, slot: int) -> asyncio .subprocess .Process:
        # Trên City phải tránh hàng cửa hàng phía bắc.
        x, y = (-4 * (slot // 2), -2 * (slot % 2)) if self ._world == "city" else (0, 4 * slot)
        env = dict (self ._env, PX4_SIM_MODEL = "gz_" + self ._model, PX4_SYS_AUTOSTART = self ._autostart,
                    PX4_GZ_STANDALONE = "1", PX4_GZ_NO_FOLLOW = "1", PX4_GZ_MODEL_POSE = f"{x},{y},0.2")
        env .pop ("PX4_GZ_MODEL_NAME", None)
        if slot < self ._camera_limit and self ._model == "rover_ackermann":
            env ["PX4_GZ_MODEL_NAME"] = await self ._create_camera_model (slot, x, y)
        with tempfile .NamedTemporaryFile (prefix = f"rover-{slot}-", suffix = ".log", delete = False) as log:
            print (f"Xe {slot + 1}: {log .name}", flush = True)
            return await asyncio .create_subprocess_exec (
                "./bin/px4", "-i", str (slot), "-d", cwd = self ._build, env = env,
                stdout = log, stderr = asyncio .subprocess .STDOUT, start_new_session = True)

    async def spawn (self, slot: int) -> None:
        async with self ._lock (slot):
            if slot in self ._processes or await self ._present (slot):
                raise RuntimeError ("Vị trí xe đã được sử dụng")
            try:
                proc = await self ._start (slot)
                self ._processes [slot] = proc
                deadline = asyncio .get_running_loop () .time () + 30
                while asyncio .get_running_loop () .time () < deadline:
                    present = await self ._present (slot)
                    if proc .returncode is not None:
                        raise RuntimeError ("PX4 thoát khi khởi động")
                    if present:
                        return
                    await asyncio .sleep (0.2)
                raise TimeoutError ("Không thấy xe trong Gazebo")
            except (Exception, asyncio .CancelledError):
                if slot in self ._processes or slot in self ._cameras:
                    await self ._cleanup (slot)
                raise

    async def _stop (self, proc: asyncio .subprocess .Process) -> None:
        if proc .returncode is None:
            os .killpg (proc .pid, signal .SIGTERM)
            try:
                await asyncio .wait_for (proc .wait (), 3)
            except asyncio .TimeoutError:
                os .killpg (proc .pid, signal .SIGKILL)
                await proc .wait ()

    async def _delete (self, slot: int) -> None:
        output = await self ._gz (
            "service", "-s", f"/world/{self ._world}/remove", "--reqtype", "gz.msgs.Entity",
            "--reptype", "gz.msgs.Boolean", "--timeout", "3000", "--req",
            f'name: "{self ._model}_{slot}", type: MODEL')
        if "data: true" not in output:
            raise RuntimeError ("Gazebo chưa nhận yêu cầu hủy xe")

    async def _cleanup (self, slot: int) -> None:
        camera = self ._cameras .pop (slot, None)
        if camera is not None:
            await camera .stop ()
        if slot in self ._processes:
            await self ._stop (self ._processes [slot])
        if await self ._present (slot):
            await self ._delete (slot)
            # Dịch vụ remove có thể trả lời trước khi Gazebo thực sự xóa mô hình.
            for _ in range (5):
                if not await self ._present (slot):
                    break
                await asyncio .sleep (0.1)
            else:
                raise RuntimeError ("Xe vẫn còn trên sân, giữ lại vị trí")
        self ._processes .pop (slot, None)

    async def remove (self, slot: int) -> None:
        async with self ._lock (slot):
            if slot in self ._processes:
                await self ._cleanup (slot)


if __name__ == "__main__":
    try:
        print (world_name (Path (sys .argv [1])))
    except (ValueError, OSError) as error:
        sys .exit (f"Không mở được bản đồ: {error}")
