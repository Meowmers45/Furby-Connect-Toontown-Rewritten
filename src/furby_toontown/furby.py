"""Bluetooth LE transport for a Furby Connect, built on bleak.

The wire protocol comes from the bluefluff/PyFluff work. This module keeps the
transport deliberately small: connect, keepalive, read DLC slots, trigger
actions, and activate a DLC slot.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from dataclasses import replace

from bleak import BleakClient, BleakScanner

from .protocol import (
    DEVICE_NAME,
    DLC_SLOT_COUNT,
    FIRMWARE_REVISION,
    GP_LISTEN,
    GP_WRITE,
    KEEPALIVE,
    MODEL_NUMBER,
    NORDIC_LISTEN,
    START_SENSOR_STREAM,
    STOP_SENSOR_STREAM,
    Action,
    DeviceInfo,
    DlcSlot,
    SensorState,
    parse_sensor_state,
    parse_slot_info,
    parse_slot_map,
    personality_action,
)

logger = logging.getLogger(__name__)

Notify = Callable[[str, dict[str, object]], None]


class FurbyError(RuntimeError):
    """Base class for friendly Furby connection errors."""


class FurbyTimeout(FurbyError):
    """The toy did not answer a command in time."""


class ActionUnavailable(FurbyError):
    """The active DLC does not define that action."""


OUT_OF_RANGE = {
    b"\x20\x0f": "input",
    b"\x20\x10": "index",
    b"\x20\x11": "subindex",
    b"\x20\x12": "specific",
}


def _ignore(_kind: str, _data: dict[str, object]) -> None:
    return None


class FurbyController:
    """One BLE connection to a Furby Connect."""

    def __init__(self, notify: Notify | None = None) -> None:
        self._notify = notify or _ignore
        self.client: BleakClient | None = None
        self._connected = False
        self._manual_disconnect = False
        self._name = "Furby"
        self._address = ""
        self._firmware = ""
        self._last_write = 0.0
        self._keepalive_task: asyncio.Task[None] | None = None
        self._op_lock = asyncio.Lock()
        self._action_lock = asyncio.Lock()
        self._waiters: list[tuple[asyncio.Future[bytes], Callable[[bytes], bool]]] = []
        self._sensor_callbacks: list[Callable[[SensorState], None]] = []

    @property
    def connected(self) -> bool:
        return bool(self._connected and self.client and self.client.is_connected)

    @property
    def address(self) -> str:
        return self._address

    @property
    def name(self) -> str:
        return self._name

    @property
    def firmware(self) -> str:
        return self._firmware

    @staticmethod
    async def scan(timeout: float = 8.0, show_all: bool = False) -> list[DeviceInfo]:
        """Find Furbies in range. ``show_all`` also returns other BLE devices."""

        try:
            found = await BleakScanner.discover(timeout=timeout, return_adv=True)
        except Exception as exc:
            raise FurbyError(f"Bluetooth scan failed: {exc}") from exc
        devices: list[DeviceInfo] = []
        values = found.values() if isinstance(found, dict) else found
        for item in values:
            if isinstance(item, tuple):
                device, advertisement = item
            else:
                device, advertisement = item, None
            name = (getattr(device, "name", None) or getattr(advertisement, "local_name", None) or "Unknown")
            if not show_all and "furby" not in str(name).lower():
                continue
            devices.append(
                DeviceInfo(
                    address=str(getattr(device, "address", "")),
                    name=str(name),
                    rssi=getattr(advertisement, "rssi", None),
                )
            )
        devices.sort(key=lambda item: item.rssi if item.rssi is not None else -999, reverse=True)
        return devices

    async def connect(
        self, address: str | None = None, timeout: float = 20.0, name: str | None = None
    ) -> None:
        if self.connected:
            return
        self._manual_disconnect = False
        chosen = (address or "").strip()
        if not chosen:
            devices = await self.scan(timeout=8.0)
            if not devices:
                raise FurbyError(
                    "No Furby found. Wake it by tilting or petting it, then scan again."
                )
            chosen = devices[0].address
            self._name = devices[0].name
        else:
            self._name = (name or "Furby").strip() or "Furby"

        self._address = chosen
        client = BleakClient(
            chosen,
            timeout=timeout,
            disconnected_callback=self._on_disconnect,
        )
        self.client = client
        try:
            await client.connect()
            self._connected = True
            await client.start_notify(GP_LISTEN, self._on_gp)
            with contextlib.suppress(Exception):
                await client.start_notify(NORDIC_LISTEN, self._on_nordic)
            self._last_write = time.monotonic()
            self._start_keepalive()
            self._firmware = await self._read_info(FIRMWARE_REVISION)
            gap_name = await self._read_info(DEVICE_NAME)
            if gap_name and len(gap_name) > 1:
                self._name = gap_name
            model = await self._read_info(MODEL_NUMBER)
            if (
                model
                and len(model) > 1
                and any(char.isalpha() for char in model)
                and self._name in {"", "Furby"}
            ):
                self._name = model
        except Exception as exc:
            self.client = None
            self._connected = False
            with contextlib.suppress(Exception):
                await client.disconnect()
            raise FurbyError(f"Could not connect to Furby: {exc}") from exc
        self._notify("connected", {"address": self._address, "name": self._name})

    async def _read_info(self, uuid: str) -> str:
        if not self.client or not self.connected:
            return ""
        try:
            data = await asyncio.wait_for(self.client.read_gatt_char(uuid), timeout=4.0)
            return bytes(data).decode("utf-8", "replace").strip("\x00 ")
        except Exception:
            return ""

    async def disconnect(self) -> None:
        self._manual_disconnect = True
        self._connected = False
        self._cancel_keepalive()
        client = self.client
        self.client = None
        if client and client.is_connected:
            with contextlib.suppress(Exception):
                await client.disconnect()
        self._notify("disconnected", {"manual": True})

    def _on_disconnect(self, _client: BleakClient) -> None:
        if self._connected and not self._manual_disconnect:
            asyncio.create_task(self._mark_disconnected())

    async def _mark_disconnected(self) -> None:
        self._connected = False
        self._cancel_keepalive()
        self._notify("disconnected", {"manual": False})

    def _start_keepalive(self) -> None:
        self._cancel_keepalive()
        self._keepalive_task = asyncio.create_task(self._keepalive_loop())

    def _cancel_keepalive(self) -> None:
        if self._keepalive_task and not self._keepalive_task.done():
            self._keepalive_task.cancel()
        self._keepalive_task = None

    async def _keepalive_loop(self) -> None:
        try:
            while self.connected:
                await asyncio.sleep(3.0)
                if self.connected and time.monotonic() - self._last_write >= 2.8:
                    try:
                        await self._write(KEEPALIVE)
                    except Exception:
                        break
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.debug("Furby keepalive stopped: %s", exc)

    def _on_gp(self, _sender: int, data: bytearray) -> None:
        packet = bytes(data)
        for waiter in list(self._waiters):
            future, predicate = waiter
            if future.done():
                with contextlib.suppress(ValueError):
                    self._waiters.remove(waiter)
                continue
            try:
                matched = predicate(packet)
            except Exception:
                matched = False
            if matched:
                future.set_result(packet)
                with contextlib.suppress(ValueError):
                    self._waiters.remove(waiter)
        if packet[:1] == b"\x21":
            state = parse_sensor_state(packet)
            if state is not None:
                for callback in list(self._sensor_callbacks):
                    with contextlib.suppress(Exception):
                        callback(state)

    def add_sensor_callback(self, callback: Callable[[SensorState], None]) -> None:
        self._sensor_callbacks.append(callback)

    async def start_sensor_stream(self) -> None:
        async with self._op_lock:
            await self._write(START_SENSOR_STREAM)

    async def stop_sensor_stream(self) -> None:
        async with self._op_lock:
            await self._write(STOP_SENSOR_STREAM)

    def _on_nordic(self, _sender: int, _data: bytearray) -> None:
        return None

    async def _write(self, data: bytes) -> None:
        if not self.client or not self.connected:
            raise FurbyError("Furby is not connected")
        await self.client.write_gatt_char(GP_WRITE, data, response=False)
        self._last_write = time.monotonic()

    async def _request(
        self,
        payload: bytes,
        predicate: Callable[[bytes], bool],
        timeout: float = 1.5,
    ) -> bytes:
        if not self.connected:
            raise FurbyError("Furby is not connected")
        future: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()
        waiter = (future, predicate)
        self._waiters.append(waiter)
        try:
            await self._write(payload)
            return await asyncio.wait_for(future, timeout=timeout)
        except TimeoutError as exc:
            raise FurbyTimeout("Furby did not answer in time") from exc
        finally:
            with contextlib.suppress(ValueError):
                self._waiters.remove(waiter)
            if not future.done():
                future.cancel()

    async def read_slots(self, timeout: float = 15.0) -> list[DlcSlot]:
        """Read DLC slot names, sizes, checksums, and active flags.

        A real Furby can take several seconds to answer each 0x73 query and
        drops queries sent in a batch, so ask one slot at a time and wait.
        """

        return await self._read_slots_locked(timeout=timeout)

    async def _read_slots_locked(self, timeout: float = 15.0) -> list[DlcSlot]:
        if not self.connected:
            raise FurbyError("Connect to a Furby first")
        await asyncio.sleep(0.8)
        filled: list[int] | None = None
        active: set[int] = set()
        for _attempt in range(2):
            try:
                async with self._op_lock:
                    packet = await self._request(
                        b"\x72", lambda data: data[:1] == b"\x72", timeout=4.0
                    )
                parsed = parse_slot_map(packet)
            except (FurbyTimeout, FurbyError):
                parsed = None
            if parsed is not None:
                filled, active_slots = parsed
                active = set(active_slots)
                break
            await asyncio.sleep(0.7)
        if filled is None:
            # Older firmware sometimes ignores 0x72. Probe every known slot.
            filled = list(range(DLC_SLOT_COUNT))
        if not filled:
            return []

        # The active DLC answers first and is the one the personality check
        # cares about most; put it at the head of the queue.
        ordered = sorted(filled, key=lambda item: (item not in active, item))
        rows: list[DlcSlot] = []
        for slot in ordered:
            # Let a queued reaction or personality change go first. A DLC read
            # can take tens of seconds; it should never hold up a scared squeak.
            while self._action_lock.locked():
                await asyncio.sleep(0.05)
            try:
                async with self._op_lock:
                    packet = await self._request(
                        bytes([0x73, slot]),
                        lambda data, wanted=slot: len(data) >= 2
                        and data[0] == 0x73
                        and data[1] == wanted,
                        timeout=timeout,
                    )
            except FurbyTimeout:
                # A missed slot should not hide the DLCs that did answer.
                continue
            parsed_slot = parse_slot_info(packet)
            if parsed_slot is not None:
                rows.append(replace(parsed_slot, active=slot in active))
            await asyncio.sleep(0.1)
        return sorted(rows, key=lambda item: item.slot)

    async def set_antenna_color(self, red: int, green: int, blue: int) -> None:
        for value in (red, green, blue):
            if not 0 <= value <= 255:
                raise ValueError("RGB values must be 0-255")
        async with self._op_lock:
            await self._write(bytes([0x14, red, green, blue]))

    async def send_personality(self, index: int) -> None:
        """Send SWAPOFWA its (73, 0, 0, index) packet."""

        async with self._action_lock, self._op_lock:
            await self._write(personality_action(index))
            await asyncio.sleep(0.08)
        self._notify("personality", {"index": index})

    async def play_action(self, action: Action, patience: float = 12.0) -> str:
        """Trigger an action, retrying if the toy is busy with a sequence.

        Returns "played" when the toy reports a sequence, "sent" when the toy
        accepts the packet without a report, or "silent" if it stayed busy.
        """

        async with self._action_lock:
            deadline = time.monotonic() + max(2.0, patience)
            while time.monotonic() < deadline:
                ended: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()
                ended_waiter = (
                    ended,
                    lambda data: data[:2] in (b"\x20\x0e", b"\x20\x0d"),
                )
                self._waiters.append(ended_waiter)
                try:
                    async with self._op_lock:
                        try:
                            reply = await self._request(
                                action.command(),
                                lambda data: data[:2]
                                in (b"\x20\x07", b"\x20\x0c", *OUT_OF_RANGE),
                                timeout=1.2,
                            )
                        except FurbyTimeout:
                            return "sent"
                    if reply[:2] == b"\x20\x0c":
                        return "played"
                    if reply[:2] in OUT_OF_RANGE:
                        what = OUT_OF_RANGE[reply[:2]]
                        raise ActionUnavailable(f"This Furby has no action with that {what}")
                    # 20:07 means the last sequence is still running. Wait for
                    # it to end, then trigger this action again.
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return "silent"
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(ended, timeout=min(remaining, 6.0))
                    await asyncio.sleep(0.15)
                finally:
                    with contextlib.suppress(ValueError):
                        self._waiters.remove(ended_waiter)
                    if not ended.done():
                        ended.cancel()
            return "silent"

    async def activate_slot(self, slot: int) -> None:
        """Load and activate one DLC slot."""

        if not 0 <= slot < DLC_SLOT_COUNT:
            raise ValueError("slot out of range")
        async with self._op_lock:
            if not self.connected:
                raise FurbyError("Furby is not connected")
            await self._write(bytes([0x60, slot]))
            await asyncio.sleep(1.8)
            await self._write(bytes([0x61]))
            await asyncio.sleep(0.5)
        self._notify("dlc-activated", {"slot": slot})


class DemoFurby:
    """A hardware-free backend used by ``--demo`` and the tests."""

    def __init__(self, notify: Notify | None = None) -> None:
        self._notify = notify or _ignore
        self._connected = False
        self._address = "DEMO-FURBY"
        self._name = "Furby (demo)"
        self._firmware = "DEMO-1.0"
        self._slots = [
            DlcSlot(0, "TU003410", 146_240, 0x51F2AB10, active=False),
            DlcSlot(2, "SWAPOFWA", 38_912, 0xA1B2C3D4, active=True),
            DlcSlot(5, "SPICY", 72_128, 0x09FA31C2, active=False),
        ]

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def address(self) -> str:
        return self._address

    @property
    def name(self) -> str:
        return self._name

    @property
    def firmware(self) -> str:
        return self._firmware

    @staticmethod
    async def scan(timeout: float = 8.0, show_all: bool = False) -> list[DeviceInfo]:
        del timeout, show_all
        return [DeviceInfo("DEMO-FURBY", "Furby (demo)", -42)]

    async def connect(
        self, address: str | None = None, timeout: float = 20.0, name: str | None = None
    ) -> None:
        del timeout
        if address:
            self._address = address
        if name:
            self._name = name
        await asyncio.sleep(0.4)
        self._connected = True
        self._notify("connected", {"address": self._address, "name": self._name})

    async def disconnect(self) -> None:
        self._connected = False
        self._notify("disconnected", {"manual": True})

    async def read_slots(self) -> list[DlcSlot]:
        await asyncio.sleep(0.2)
        return list(self._slots)

    def add_sensor_callback(self, callback: Callable[[SensorState], None]) -> None:
        del callback

    async def start_sensor_stream(self) -> None:
        await asyncio.sleep(0.05)

    async def stop_sensor_stream(self) -> None:
        await asyncio.sleep(0.05)

    async def set_antenna_color(self, red: int, green: int, blue: int) -> None:
        self._notify("antenna", {"r": red, "g": green, "b": blue})

    async def send_personality(self, index: int) -> None:
        self._notify("personality", {"index": index})

    async def play_action(self, action: Action, patience: float = 12.0) -> str:
        del patience
        await asyncio.sleep(0.05)
        self._notify("action", {"action": action.as_list()})
        return "played"

    async def activate_slot(self, slot: int) -> None:
        self._slots = [
            replace(item, active=item.slot == slot) if item.exists else item
            for item in self._slots
        ]
        self._notify("dlc-activated", {"slot": slot})
