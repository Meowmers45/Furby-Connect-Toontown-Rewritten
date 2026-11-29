from __future__ import annotations

import pytest

from furby_toontown.protocol import (
    DLC_SLOT_COUNT,
    Action,
    build_slot_info_packet,
    build_slot_map_packet,
    looks_like_swapofwa,
    normalize_dlc_name,
    parse_sensor_state,
    parse_slot_info,
    parse_slot_map,
    personality_action,
    personality_for_population,
)


def test_personality_packets_are_the_documented_values() -> None:
    assert personality_action(0) == bytes([0x13, 0x00, 73, 0, 0, 0])
    assert personality_action(1) == bytes([0x13, 0x00, 73, 0, 0, 1])
    assert personality_action(2) == bytes([0x13, 0x00, 73, 0, 0, 2])
    assert personality_action(3) == bytes([0x13, 0x00, 73, 0, 0, 3])
    assert personality_action(4) == bytes([0x13, 0x00, 73, 0, 0, 4])
    assert personality_action(5) == bytes([0x13, 0x00, 73, 0, 0, 5])
    assert personality_action(6) == bytes([0x13, 0x00, 73, 0, 0, 6])


def test_action_command_has_the_general_plus_header() -> None:
    assert Action(34, 0, 0, 0).command() == bytes([0x13, 0, 34, 0, 0, 0])
    assert Action(34, 0, 0, 0).label == "34/0/0/0"


def test_personality_mapping_cycle() -> None:
    assert personality_for_population(0, "cycle").key == "base"
    assert personality_for_population(24, "cycle").key == "base"
    assert personality_for_population(25, "cycle").key == "dj"
    assert personality_for_population(49, "cycle").key == "dj"
    assert personality_for_population(50, "cycle").key == "princess"
    assert personality_for_population(125, "cycle").key == "cat"
    assert personality_for_population(150, "cycle").key == "popstar"
    assert personality_for_population(175, "cycle").key == "base"
    assert personality_for_population(1407, "cycle").key == "base"
    assert personality_for_population(50, "cycle", cycle_size=10).key == "cat"


def test_personality_mapping_bands() -> None:
    assert personality_for_population(0, "bands").key == "base"
    assert personality_for_population(499, "bands").key == "base"
    assert personality_for_population(500, "bands").key == "dj"
    assert personality_for_population(1000, "bands").key == "princess"
    assert personality_for_population(1407, "bands").key == "princess"
    assert personality_for_population(9999, "bands").key == "popstar"
    with pytest.raises(ValueError):
        personality_for_population(100, "nonsense")


def test_dlc_name_normalization() -> None:
    assert normalize_dlc_name("SWAPOFWA.DLC") == "SWAPOFWA"
    assert normalize_dlc_name("____PINK") == "PINK"
    assert normalize_dlc_name("____PINK.DLC") == "PINK"
    assert looks_like_swapofwa("SWAPOFWA.DLC")
    assert looks_like_swapofwa("_SWAPOFWA")
    assert not looks_like_swapofwa("TU003410.DLC")


def test_parse_slot_info() -> None:
    packet = build_slot_info_packet(2, "SWAPOFWA", 38_912, 0xA1B2C3D4)
    slot = parse_slot_info(packet)
    assert slot is not None
    assert slot.slot == 2
    assert slot.name == "SWAPOFWA"
    assert slot.size == 38_912
    assert slot.checksum == 0xA1B2C3D4
    assert slot.is_swapofwa
    assert not slot.active


def test_parse_empty_slot_returns_none() -> None:
    assert parse_slot_info(bytes([0x73, 0]) + b"_" * 8 + b"\x00\x00\x00" + b"\x00" * 4) is None
    assert parse_slot_info(b"not a slot") is None


def test_parse_slot_map() -> None:
    filled, active = parse_slot_map(build_slot_map_packet([0, 2, 13], [2])) or ([], [])
    assert filled == [0, 2, 13]
    assert active == [2]
    assert parse_slot_map(b"\x72") is None


def test_sensor_antenna_directions() -> None:
    forward = parse_sensor_state(bytes([0x21, 0x00, 0x40, 0x00, 0x01, 0x00]))
    assert forward is not None
    assert forward.directions == ("forward",)
    assert forward.label == "forward"
    assert forward.orientation == "upright"

    back_left = parse_sensor_state(bytes([0x21, 0x02, 0x80, 0x00, 0x02, 0x00]))
    assert back_left is not None
    assert back_left.directions == ("back", "left")

    down = parse_sensor_state(bytes([0x21, 0x00, 0xC0, 0x00, 0x00, 0x00]))
    assert down is not None
    assert down.down
    assert down.directions == ()
    assert down.label == "down"

    tongue = parse_sensor_state(bytes([0x21, 0x00, 0x20, 0x00, 0x00, 0x00]))
    assert tongue is not None
    assert tongue.tongue_pushed
    assert tongue.directions == ()

    assert parse_sensor_state(b"\x21\x00") is None


def test_slot_count_is_14() -> None:
    assert DLC_SLOT_COUNT == 14
