"""Quản lý từng tiến trình PX4 trong sân Gazebo riêng của phiên mô phỏng."""

import asyncio
import json
import os
import re
import signal
import tempfile
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from math import isfinite, pi, tan
from pathlib import Path

from rover .drivers .gazebo_camera import GazeboCamera
from rover .drivers .gazebo_heading import GazeboHeadings


@dataclass (frozen = True)
class WorldOverview:
    world: str
    bounds: tuple [float, float, float, float]
    jpeg: bytes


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
        self ._spawned = set ()
        self ._generation = [0] * 4
        self ._camera_limit = int (self ._env .get ("CAMERAS", "2"))
        self ._locks = [asyncio .Lock () for _ in range (4)]
        self ._overview_lock = asyncio .Lock ()
        self ._overview = None
        self ._headings = GazeboHeadings (self ._world, self ._model, self ._env)

    def heading (self, slot, now):
        return self ._headings .heading (self ._model_name (slot), now)

    def _model_name (self, slot):
        generation = self ._generation [slot]
        return f"{self ._model}_{slot}_{generation}" if generation else f"{self ._model}_{slot}"

    def _camera_topic (self, slot):
        generation = self ._generation [slot]
        return f"/camera/{slot}_{generation}" if generation else f"/camera/{slot}"

    def start_headings (self):
        self ._headings .start ()

    async def stop_headings (self):
        await self ._headings .stop ()

    def _overview_bounds (self):
        configured = self ._env .get ("ROVER_MAP_BOUNDS")
        if configured is None:
            # Yard có tường ở ±30 m; City gồm cả cụm công trình phía đông.
            configured = {"yard": "-34,-34,34,34", "city": "-65,-135,195,125"} .get (self ._world, "")
        try:
            west, south, east, north = map (float, configured .split (","))
            size = max (east - west, north - south)
            if not all (map (isfinite, (west, south, east, north, size))) or east <= west or north <= south:
                raise ValueError ()
        except ValueError:
            raise ValueError ("Cần ROVER_MAP_BOUNDS theo thứ tự tây,nam,đông,bắc (m)") from None
        x, y = west + (east - west) / 2, south + (north - south) / 2
        half = size / 2
        return x - half, y - half, x + half, y + half

    async def overview (self) -> WorldOverview:
        async with self ._overview_lock:
            if self ._overview is None:
                self ._overview = await self ._capture_overview ()
            return self ._overview

    def overview_ready (self) -> bool:
        return self ._overview is not None

    async def _capture_overview (self) -> WorldOverview:
        west, south, east, north = bounds = self ._overview_bounds ()
        fov = 0.55
        height = (east - west) / (2 * tan (fov / 2))
        name, topic = "rover_world_overview", "/rover/world_overview"
        # Camera nhìn xuống với Bắc ở trên và Đông ở bên phải ảnh.
        sdf = f"""<sdf version="1.9"><model name="{name}"><static>true</static>
          <pose>{(west + east) / 2} {(south + north) / 2} {height} 0 {pi / 2} {pi / 2}</pose>
          <link name="camera_link"><sensor name="overhead" type="camera">
            <topic>{topic}</topic><always_on>1</always_on><update_rate>2</update_rate>
            <camera><horizontal_fov>{fov}</horizontal_fov>
              <image><width>1400</width><height>1400</height></image>
              <clip><near>0.1</near><far>{height * 2}</far></clip>
            </camera>
          </sensor></link>
        </model></sdf>"""
        camera = GazeboCamera (topic, self ._env)
        await camera .start ()
        created = False
        try:
            output = await self ._gz (
                "service", "-s", f"/world/{self ._world}/create", "--reqtype", "gz.msgs.EntityFactory",
                "--reptype", "gz.msgs.Boolean", "--timeout", "5000", "--req", f"sdf: {json .dumps (sdf)}")
            created = "data: true" in output
            if not created:
                raise RuntimeError ("Gazebo chưa nhận camera toàn sân")
            _, jpeg = await asyncio .wait_for (camera .next_frame (0), 10)
        finally:
            await camera .stop ()
            if created:
                await self ._gz (
                    "service", "-s", f"/world/{self ._world}/remove", "--reqtype", "gz.msgs.Entity",
                    "--reptype", "gz.msgs.Boolean", "--timeout", "3000", "--req", f'name: "{name}", type: MODEL')
        return WorldOverview (self ._world, bounds, jpeg)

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
        return any (line .strip () == f"- {self ._model_name (slot)}" for line in listing .splitlines ())

    def camera (self, slot):
        return self ._cameras .get (slot)

    async def _create_model (self, slot, x, y, *, camera_enabled):
        name = self ._model_name (slot)
        topic = self ._camera_topic (slot)
        directory = Path (self ._env ["PX4_DIR"]) / "Tools/simulation/gz/models"
        model = ET .parse (directory / self ._model / "model.sdf")
        model .find ("model") .set ("name", name)
        gimbal = f"""<gimbal>
            <link name="camera_pan_link">
              <!-- Đặt sát nóc và lùi nhẹ để thấy mép thân khi nhìn ngang. -->
              <pose relative_to="base_link">-0.22 0 0.39 0 0 0</pose>
              <inertial><mass>0.01</mass><inertia><ixx>1e-5</ixx><iyy>1e-5</iyy><izz>1e-5</izz></inertia></inertial>
            </link>
            <!-- Gazebo Harmonic thay continuous bằng khớp cố định. Revolute không đặt giới hạn góc cho phép quay nhiều vòng. -->
            <joint name="camera_pan_joint" type="revolute">
              <parent>base_link</parent><child>camera_pan_link</child>
              <axis><xyz>0 0 1</xyz><dynamics><damping>0.05</damping></dynamics></axis>
            </joint>
            <link name="camera_link">
              <pose relative_to="camera_pan_link">0 0 0 0 0 0</pose>
              <inertial><mass>0.01</mass><inertia><ixx>1e-5</ixx><iyy>1e-5</iyy><izz>1e-5</izz></inertia></inertial>
              <sensor name="camera" type="camera">
                <topic>{topic}</topic><update_rate>30</update_rate><always_on>1</always_on>
                <camera><horizontal_fov>1.4</horizontal_fov>
                  <image><width>1600</width><height>900</height></image>
                  <clip><near>0.05</near><far>300</far></clip></camera>
              </sensor>
            </link>
            <joint name="camera_tilt_joint" type="revolute">
              <parent>camera_pan_link</parent><child>camera_link</child>
              <axis>
                <xyz>0 1 0</xyz>
                <limit><lower>-0.523599</lower><upper>0.523599</upper><effort>1</effort><velocity>4</velocity></limit>
                <dynamics><damping>0.05</damping></dynamics>
              </axis>
            </joint>
            <!-- Điều khiển bằng vận tốc góc để cụm camera nhẹ không bị rung lắc khi xe chạy đều. pan dương quay trái, tilt dương cúi xuống. -->
            <plugin filename="gz-sim-joint-position-controller-system" name="gz::sim::systems::JointPositionController">
              <joint_name>camera_pan_joint</joint_name>
              <topic>{topic}/pan</topic>
              <use_velocity_commands>true</use_velocity_commands>
              <p_gain>8.0</p_gain><cmd_max>4.0</cmd_max><cmd_min>-4.0</cmd_min>
              <initial_position>0.0</initial_position>
            </plugin>
            <plugin filename="gz-sim-joint-position-controller-system" name="gz::sim::systems::JointPositionController">
              <joint_name>camera_tilt_joint</joint_name>
              <topic>{topic}/tilt</topic>
              <use_velocity_commands>true</use_velocity_commands>
              <p_gain>8.0</p_gain><cmd_max>4.0</cmd_max><cmd_min>-4.0</cmd_min>
              <initial_position>0.0</initial_position>
            </plugin>
        </gimbal>"""
        if camera_enabled:
            model .find ("model") .extend (ET .fromstring (gimbal))
        sdf = json .dumps (ET .tostring (model .getroot (), encoding = "unicode"))
        output = await self ._gz (
            "service", "-s", f"/world/{self ._world}/create",
            "--reqtype", "gz.msgs.EntityFactory", "--reptype", "gz.msgs.Boolean", "--timeout", "5000",
            "--req", f'sdf: {sdf}, pose: {{position: {{x: {x}, y: {y}, z: 0.2}}}}')
        if "data: true" not in output:
            raise RuntimeError ("Gazebo chưa nhận mô hình xe")
        self ._spawned .add (slot)
        if camera_enabled:
            camera = GazeboCamera (topic, self ._env)
            self ._cameras [slot] = camera
            await camera .start ()
        return name

    def spawn_origin (self, slot: int) -> tuple [float, float]:
        # Trên City phải tránh hàng cửa hàng phía bắc.
        return (-4 * (slot // 2), -2 * (slot % 2)) if self ._world == "city" else (0, 4 * slot)

    def map_reference (self, slot):
        try:
            bounds = self ._overview_bounds ()
        except ValueError:
            return None
        return self ._world, bounds, *self .spawn_origin (slot)

    async def _start (self, slot: int) -> asyncio .subprocess .Process:
        x, y = self .spawn_origin (slot)
        env = dict (self ._env, PX4_SIM_MODEL = "gz_" + self ._model, PX4_SYS_AUTOSTART = self ._autostart,
                    PX4_GZ_STANDALONE = "1", PX4_GZ_NO_FOLLOW = "1", PX4_GZ_MODEL_POSE = f"{x},{y},0.2")
        camera_enabled = slot < self ._camera_limit and self ._model == "rover_ackermann"
        env ["PX4_GZ_MODEL_NAME"] = await self ._create_model (slot, x, y, camera_enabled = camera_enabled)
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
                if slot in self ._processes or slot in self ._spawned:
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
            f'name: "{self ._model_name (slot)}", type: MODEL')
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
        self ._spawned .discard (slot)
        self ._headings .forget (self ._model_name (slot))
        # Topic cảm biến cũ có thể còn được Gazebo phát sau khi xóa mô hình.
        self ._generation [slot] += 1

    async def remove (self, slot: int) -> None:
        async with self ._lock (slot):
            if slot in self ._processes:
                await self ._cleanup (slot)


if __name__ == "__main__":
    try:
        print (world_name (Path (sys .argv [1])))
    except (ValueError, OSError) as error:
        sys .exit (f"Không mở được bản đồ: {error}")
