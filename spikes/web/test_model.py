"""Test quy tắc an toàn của Model (giả lập, không cần PX4). Chạy: pytest spikes/web"""

import asyncio
import pathlib
import sys

ROOT = pathlib .Path (__file__) .resolve () .parents [2]
sys .path [:0] = [str (ROOT), str (ROOT / "tests"), str (ROOT / "spikes" / "web")]

from fakes import FakeVehicleLink
from model import GpsSpeed, VehicleModel
from rover .core .model import Heartbeat, VehicleInfo
from rover .core .vehicle import PROFILES

INFO = VehicleInfo (1, 1, "PX4", "GROUND_ROVER")



def ready ():
    link = FakeVehicleLink ()
    model = VehicleModel ("Xe 1", link, PROFILES ["ackermann"])
    driver = object ()
    link .push (Heartbeat (INFO, False))
    model .tick (0)
    model .handle (driver, {"type": "take"}, 0)
    model .handle (driver, {"type": "arm"}, 0)
    link .push (Heartbeat (INFO, True))
    model .tick (0)
    return model, link, driver


def drive (model, driver, now, throttle = 0.8, steer = 0.5, epoch = None):
    model .handle (driver, {"type": "drive", "epoch": model .epoch if epoch is None else epoch,
                           "throttle": throttle, "steer": steer}, now)


def test_two_axes_and_limits ():
    model, link, driver = ready ()
    for i in range (20):
        drive (model, driver, i / 20)
        model .tick (i / 20)
        assert model .steer == 0.5 and link .sent_drive [-1][0] == 0.8
    drive (model, driver, 1, -1, 0)
    assert (model .throttle, model .steer) == (-0.25, 0)
    for bad in (None, True, "1", float ("nan"), [], 10 ** 500):
        drive (model, driver, 1, bad, bad)
        assert (model .throttle, model .steer) == (0, 0)


def test_timeout_and_delayed_packets ():
    model, link, driver = ready ()
    old = model .epoch
    drive (model, driver, 0)
    model .tick (0.39)
    assert model .throttle == 0.8
    model .tick (0.41)
    assert model .epoch > old and link .sent_drive [-1] == (0, 0)
    assert link .sent_arm [-1] is False and not model .can_drive ()
    drive (model, driver, 0.42, epoch = old)
    drive (model, driver, 0.43)
    model .tick (0.8)
    assert model .throttle == 0 and link .sent_arm .count (False) >= 2


def test_blur_keeps_arm_and_timeout_still_applies ():
    model, link, driver = ready ()
    drive (model, driver, 0)
    old = model .epoch
    model .handle (driver, {"type": "zero", "by": "blur"}, 0.1)
    drive (model, driver, 0.2, epoch = old)
    assert model .throttle == model .steer == 0 and model .can_drive ()
    assert link .sent_arm == [True]
    model .tick (0.51)
    assert link .sent_arm [-1] is False


def test_only_driver_and_lock_confirmation ():
    for action in ("away", "disarm", "estop", "release"):
        model, link, driver = ready ()
        drive (model, driver, 0)
        model .handle (object (), {"type": action}, 0.05)
        assert model .throttle == 0.8
        model .handle (driver, {"type": action}, 0.1)
        assert link .sent_arm [-1] is False and link .sent_drive [-1] == (0, 0)
        model .handle (driver, {"type": "arm"}, 0.2)
        assert not model .can_drive () and link .sent_arm [-1] is False
        link .push (Heartbeat (INFO, False))
        model .tick (0.3)
        assert model .driver is driver
        if action == "release":
            link .push (GpsSpeed (0))
            model .tick (0.4)
            assert model .driver is None


def test_gps_expires_and_link_loss_invalidates_commands ():
    model, link, driver = ready ()
    link .push (GpsSpeed (1.25))
    model .tick (0)
    assert model .snapshot () ["speed"] == 1.25
    drive (model, driver, 0)
    old = model .epoch
    model .tick (4)
    assert model .snapshot () ["speed"] is None
    assert not model .can_drive () and model .epoch > old


def test_websocket_disconnect_locks_vehicle ():
    from aiohttp .test_utils import TestClient, TestServer
    from server import make_app

    async def check ():
        link = FakeVehicleLink ()
        model = VehicleModel ("Xe 1", link, PROFILES ["ackermann"])
        link .push (Heartbeat (INFO, False))
        async with TestClient (TestServer (make_app (model))) as client:
            assert "DỪNG KHẨN" in await (await client .get ("/")) .text ()
            async with client .ws_connect ("/ws") as ws:
                await ws .send_json ({"type": "take"})
                await ws .send_json ({"type": "arm"})
                assert (await ws .receive_json ()) ["role"] == "driver"
                link .push (Heartbeat (INFO, True))
                state = await ws .receive_json ()
                await ws .send_json ({"type": "drive", "epoch": state ["epoch"], "throttle": 1, "steer": 0, "t": 1})
                assert (await ws .receive_json ()) ["type"] == "echo"
                assert model .throttle == 1
            await asyncio .sleep (0.05)
            assert model .throttle == 0 and link .sent_arm [-1] is False
    asyncio .run (check ())


def test_release_waits_for_fresh_gps_after_disconnect ():
    model, link, driver = ready ()
    link .push (GpsSpeed (0))
    model .tick (0.01)
    drive (model, driver, 0.02)
    model .handle (driver, {"type": "release"}, 0.1)
    link .push (Heartbeat (INFO, False))
    model .tick (0.2)
    assert model .driver is driver
    for value in (None, 0.6, 0):
        link .push (GpsSpeed (value))
        model .tick (0.3)
        assert (model .driver is None) == (value == 0)


def test_late_arm_after_emergency_cannot_restore_control ():
    model, link, driver = ready ()
    model .handle (driver, {"type": "estop"}, 0.1)
    link .push (Heartbeat (INFO, False))
    model .tick (0.2)
    link .push (Heartbeat (INFO, True))
    model .tick (0.3)
    assert not model .can_drive () and link .sent_arm .count (False) == 2


def test_brake_resets_both_axes_and_rejects_late_drive ():
    model, link, driver = ready ()
    old = model .epoch
    drive (model, driver, 0)
    model .handle (driver, {"type": "zero"}, 0.1)
    drive (model, driver, 0.2, epoch = old)
    assert link .sent_drive [-1] == (0, 0) and model .can_drive ()
    drive (model, driver, 0.51)
    assert not model .can_drive () and link .sent_arm [-1] is False


def test_fleet_lifecycle ():
    from controller import Client, FleetController
    import json

    class Fleet:
        def __init__ (self):
            self .links = {}

        async def spawn (self, slot):
            link = FakeVehicleLink ()
            self .links [slot] = link
            link .push (Heartbeat (INFO, False))
            return VehicleModel (f"Xe {slot + 1}", link, PROFILES ["ackermann"])

        async def remove (self, slot):
            self .links .pop (slot)

    async def check ():
        fleet = Fleet ()
        c = FleetController (fleet, lambda: 0)
        a, b, viewer = [Client (None, "test") for _ in range (3)]
        c .clients .update ((a, b, viewer))

        async def send (user, action, **fields):
            await c ._handle (user, json .dumps (dict (type = action, **fields)))
            await asyncio .sleep (0)

        await send (a, "create", name = "A")
        await send (b, "create", name = "B")
        c .tick (0)
        assert a .model is not b .model and len (fleet .links) == 2
        await send (viewer, "join", vehicle = a .vehicle, name = "C")
        assert viewer .model is a .model
        await send (viewer, "estop")
        await send (viewer, "release")
        assert viewer .model is None and not fleet .links [0] .sent_arm
        await send (viewer, "join", vehicle = a .vehicle, name = "C")
        await send (a, "arm")
        await send (b, "arm")
        for link in fleet .links .values ():
            link .push (Heartbeat (INFO, True))
        c .tick (0)
        drive (b .model, b, 0)
        await send (a, "away")
        assert fleet .links [0] .sent_arm [-1] is False
        assert a .model is not None and b .model .throttle == 0.8
        c ._release (a)
        c .tick (0.1)
        assert set (fleet .links) == {0, 1}
        fleet .links [0] .push (Heartbeat (INFO, False))
        c .tick (0.2)
        assert 0 in fleet .links
        fleet .links [0] .push (GpsSpeed (0))
        c .tick (0.3)
        await asyncio .sleep (0)
        assert set (fleet .links) == {1} and viewer .model is None
        assert b .model .throttle == 0.8 and b .model .driver is b
    asyncio .run (check ())


def test_disconnect_during_spawn_does_not_leave_orphan ():
    from controller import Client, FleetController

    class SlowFleet:
        def __init__ (self):
            self .pending = asyncio .Event ()
            self .removed = []

        async def spawn (self, slot):
            await self .pending .wait ()
            return VehicleModel ("Xe 1", FakeVehicleLink (), PROFILES ["ackermann"])

        async def remove (self, slot):
            self .removed .append (slot)

    async def check ():
        fleet = SlowFleet ()
        c = FleetController (fleet, lambda: 0)
        client = Client (None, "test")
        c .clients .add (client)
        for _ in range (2):
            await c .dispatch (client, {"type": "create", "name": "A"})
        assert len (c .slots) == 1
        c .clients .remove (client)
        c ._release (client)
        fleet .pending .set ()
        await asyncio .sleep (0)
        assert client .model is None
        model = c .slots [0]
        model ._link .push (Heartbeat (INFO, False))
        model ._link .push (GpsSpeed (0))
        c .tick (1)
        await asyncio .sleep (0)
        assert not c .slots and fleet .removed == [0]
    asyncio .run (check ())
