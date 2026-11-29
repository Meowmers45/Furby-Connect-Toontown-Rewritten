"""Furby Connect BLE protocol helpers.

The UUIDs and packet formats are documented by the bluefluff project and its
Python port PyFluff. Only the small, well-tested subset needed by this bridge
lives here.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass
from enum import IntEnum
from typing import Final

FLUFF_SERVICE: Final[str] = "dab91435b5a1e29cb041bcd562613bde"
GP_WRITE: Final[str] = "dab91383b5a1e29cb041bcd562613bde"
GP_LISTEN: Final[str] = "dab91382b5a1e29cb041bcd562613bde"
NORDIC_WRITE: Final[str] = "dab90757b5a1e29cb041bcd562613bde"
NORDIC_LISTEN: Final[str] = "dab90756b5a1e29cb041bcd562613bde"
FILE_WRITE: Final[str] = "dab90758b5a1e29cb041bcd562613bde"

DEVICE_NAME: Final[str] = "00002a00-0000-1000-8000-00805f9b34fb"
MANUFACTURER_NAME: Final[str] = "00002a29-0000-1000-8000-00805f9b34fb"
MODEL_NUMBER: Final[str] = "00002a24-0000-1000-8000-00805f9b34fb"
FIRMWARE_REVISION: Final[str] = "00002a26-0000-1000-8000-00805f9b34fb"

KEEPALIVE: Final[bytes] = b"\x20\x06"
START_SENSOR_STREAM: Final[bytes] = b"\x20\x0d"
STOP_SENSOR_STREAM: Final[bytes] = b"\x20\x0e"
DLC_SLOT_COUNT: Final[int] = 14
SWAPOFWA: Final[str] = "SWAPOFWA"


class FurbyActionId(IntEnum):
    """GeneralPlus command 0x13, the fully specified action trigger."""

    TRIGGER_ACTION = 0x13


class Personality(IntEnum):
    BASE = 0
    DJ = 1
    PRINCESS = 2
    NINJA = 3
    PIRATE = 4
    CAT = 5
    POPSTAR = 6


@dataclass(frozen=True, slots=True)
class PersonalityInfo:
    index: int
    key: str
    name: str
    emoji: str
    color: str
    blurb: str


PERSONALITIES: Final[tuple[PersonalityInfo, ...]] = (
    PersonalityInfo(0, "base", "Base", "🌀", "#8f9dff", "The classic Furby you know."),
    PersonalityInfo(1, "dj", "DJ", "🎧", "#4ed9c1", "Drops beats and remixes everything."),
    PersonalityInfo(2, "princess", "Princess", "👑", "#ff86c8", "Royal, sparkly, and a little extra."),
    PersonalityInfo(3, "ninja", "Ninja", "🥷", "#a7b6ff", "Quiet paws. Lightning reactions."),
    PersonalityInfo(4, "pirate", "Pirate", "🏴‍☠️", "#ffb15c", "Yo-ho-ho and a belly full of snacks."),
    PersonalityInfo(5, "cat", "Cat", "🐱", "#ffd166", "Meows, purrs, and knocks things over."),
    PersonalityInfo(6, "popstar", "Popstar", "⭐", "#ff6b8b", "Stage lights on. Furby is ready."),
)
PERSONALITY_BY_INDEX: Final[dict[int, PersonalityInfo]] = {p.index: p for p in PERSONALITIES}
PERSONALITY_BY_KEY: Final[dict[str, PersonalityInfo]] = {p.key: p for p in PERSONALITIES}

# Population bands used by the optional "bands" mapping. The default "cycle"
# mapping steps once per 25 Toons and wraps after Popstar.
PERSONALITY_BANDS: Final[tuple[tuple[int, int, int], ...]] = (
    (0, 499, 0),
    (500, 999, 1),
    (1000, 1499, 2),
    (1500, 1999, 3),
    (2000, 2499, 4),
    (2500, 2999, 5),
    (3000, 10**9, 6),
)


@dataclass(frozen=True, slots=True)
class Action:
    input: int
    index: int
    subindex: int
    specific: int

    def __post_init__(self) -> None:
        for label, value in (
            ("input", self.input),
            ("index", self.index),
            ("subindex", self.subindex),
            ("specific", self.specific),
        ):
            if not isinstance(value, int) or not 0 <= value <= 255:
                raise ValueError(f"{label} must be 0-255, got {value!r}")

    def command(self) -> bytes:
        return bytes([0x13, 0x00, self.input, self.index, self.subindex, self.specific])

    def as_list(self) -> list[int]:
        return [self.input, self.index, self.subindex, self.specific]

    @property
    def label(self) -> str:
        return "/".join(str(part) for part in self.as_list())


@dataclass(frozen=True, slots=True)
class DlcSlot:
    slot: int
    name: str
    size: int
    checksum: int
    active: bool = False

    @property
    def exists(self) -> bool:
        return bool(self.name) or self.size > 0

    @property
    def normalized_name(self) -> str:
        return normalize_dlc_name(self.name)

    @property
    def is_swapofwa(self) -> bool:
        return self.normalized_name == SWAPOFWA

    def to_dict(self) -> dict[str, object]:
        return {
            "slot": self.slot,
            "name": self.name,
            "size": self.size,
            "checksum": f"0x{self.checksum:08x}",
            "active": self.active,
            "swapofwa": self.is_swapofwa,
        }


@dataclass(frozen=True, slots=True)
class SensorState:
    """Decoded 0x21 sensor packet, with the antenna joystick axes."""

    left: bool = False
    right: bool = False
    forward: bool = False
    back: bool = False
    down: bool = False
    tongue_pushed: bool = False
    orientation: str = ""

    @property
    def directions(self) -> tuple[str, ...]:
        result: list[str] = []
        if self.forward:
            result.append("forward")
        if self.back:
            result.append("back")
        if self.left:
            result.append("left")
        if self.right:
            result.append("right")
        return tuple(result)

    @property
    def label(self) -> str:
        directions = self.directions
        if directions:
            return "-".join(directions)
        if self.down:
            return "down"
        return "neutral"


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    address: str
    name: str
    rssi: int | None = None

    def to_dict(self) -> dict[str, object]:
        return {"address": self.address, "name": self.name, "rssi": self.rssi}


def normalize_dlc_name(name: str) -> str:
    """Return the 8.3 base name in a comparable form.

    The toy stores an 8 character filename padded with underscores (for
    example ____PINK) and the .DLC extension is implied. We strip both so
    SWAPOFWA.DLC and the reported SWAPOFWA compare equal.
    """

    cleaned = (name or "").strip().upper()
    if cleaned.endswith(".DLC"):
        cleaned = cleaned[:-4]
    return cleaned.strip("_ \x00")


def looks_like_swapofwa(name: str) -> bool:
    return normalize_dlc_name(name) == SWAPOFWA


def action_command(action: Action | tuple[int, int, int, int]) -> bytes:
    if isinstance(action, Action):
        return action.command()
    return Action(*action).command()


def personality_action(index: int) -> bytes:
    """The SWAPOFWA personality packet: (73, 0, 0, index)."""

    if index not in PERSONALITY_BY_INDEX:
        raise ValueError(f"personality index must be 0-6, got {index!r}")
    return Action(73, 0, 0, index).command()


def personality_for_population(
    total_population: int, mapping: str = "cycle", cycle_size: int = 25
) -> PersonalityInfo:
    """Choose one of the seven personalities from the live population."""

    if total_population < 0:
        raise ValueError("population cannot be negative")
    if cycle_size < 1:
        raise ValueError("personality cycle size must be positive")
    if mapping == "cycle":
        # Every cycle_size additional Toons steps the personality forward by
        # one and wraps from 6 (Popstar) back to 0 (Base).
        index = (total_population // cycle_size) % 7
    elif mapping == "bands":
        index = 6
        for low, high, candidate in PERSONALITY_BANDS:
            if low <= total_population <= high:
                index = candidate
                break
    else:
        raise ValueError(f"unknown personality mapping: {mapping!r}")
    return PERSONALITY_BY_INDEX[index]


def parse_slot_info(packet: bytes) -> DlcSlot | None:
    """Parse a 0x73 slot-info notification.

    Layout (confirmed by fluffkit and furby-mcp on real Furbies):
    73 <slot> <8-byte name> <3-byte size BE> <4-byte Adler-32 BE>.
    """

    if len(packet) < 13 or packet[0] != 0x73:
        return None
    slot = packet[1]
    if not 0 <= slot < DLC_SLOT_COUNT:
        return None
    raw_name = packet[2:10]
    name = normalize_dlc_name(raw_name.decode("ascii", "replace"))
    size = int.from_bytes(packet[10:13], "big")
    checksum = int.from_bytes(packet[13:17], "big") if len(packet) >= 17 else 0
    if not name and size == 0:
        return None
    return DlcSlot(slot=slot, name=name, size=size, checksum=checksum)


def parse_slot_map(packet: bytes) -> tuple[list[int], list[int]] | None:
    """Parse a 0x72 reply into (filled_slots, active_slots).

    The bitmaps live at bytes 3-4 and 7-8 in every observed reply.
    """

    if len(packet) < 9 or packet[0] != 0x72:
        return None
    filled = (packet[3] << 8) | packet[4]
    active = (packet[7] << 8) | packet[8]
    return (
        [slot for slot in range(DLC_SLOT_COUNT) if filled & (1 << slot)],
        [slot for slot in range(DLC_SLOT_COUNT) if active & (1 << slot)],
    )


def build_slot_info_packet(slot: int, name: str, size: int, checksum: int | None = None) -> bytes:
    """Build a fake 0x73 reply, useful for tests and the demo backend."""

    if not 0 <= slot < DLC_SLOT_COUNT:
        raise ValueError("slot out of range")
    base = normalize_dlc_name(name)
    if len(base) > 8:
        raise ValueError("DLC base name is at most 8 characters")
    padded = base.rjust(8, "_").encode("ascii")
    if checksum is None:
        checksum = zlib.adler32(padded + size.to_bytes(3, "big"))
    return (
        bytes([0x73, slot])
        + padded
        + size.to_bytes(3, "big")
        + checksum.to_bytes(4, "big")
    )


def build_slot_map_packet(filled: list[int], active: list[int]) -> bytes:
    filled_bits = sum(1 << slot for slot in filled)
    active_bits = sum(1 << slot for slot in active)
    return bytes(
        [
            0x72,
            0x00,
            0x00,
            (filled_bits >> 8) & 0xFF,
            filled_bits & 0xFF,
            0x00,
            0x00,
            (active_bits >> 8) & 0xFF,
            active_bits & 0xFF,
        ]
    )


def parse_sensor_state(packet: bytes) -> SensorState | None:
    """Decode the antenna joystick from a 0x21 sensor notification."""

    if len(packet) < 5 or packet[0] != 0x21:
        return None
    left = bool(packet[1] & 0x02)
    right = bool(packet[1] & 0x01)
    down = packet[2] == 0xC0
    forward = not down and bool(packet[2] & 0x40)
    back = not down and bool(packet[2] & 0x80)
    tongue_pushed = bool(packet[2] & 0x20)
    orientation = ""
    flags = packet[4]
    for bit, name in (
        (0x01, "upright"),
        (0x02, "upside-down"),
        (0x04, "right-side"),
        (0x08, "left-side"),
        (0x20, "leaning-back"),
        (0x40, "tilted-right"),
        (0x80, "tilted-left"),
    ):
        if flags & bit:
            orientation = name
            break
    return SensorState(
        left=left,
        right=right,
        forward=forward,
        back=back,
        down=down,
        tongue_pushed=tongue_pushed,
        orientation=orientation,
    )


def checksum(data: bytes) -> int:
    """The checksum the toy reports for stored DLC data."""

    return zlib.adler32(data)
