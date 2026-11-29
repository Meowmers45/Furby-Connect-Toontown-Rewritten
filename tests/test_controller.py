from __future__ import annotations

from furby_toontown.controller import movement_keys


def test_movement_keys_map_antenna_to_arrows() -> None:
    assert movement_keys(("forward",)) == {"down"}
    assert movement_keys(("back",)) == {"up"}
    assert movement_keys(("left",)) == {"left"}
    assert movement_keys(("right",)) == {"right"}
    assert movement_keys(("forward", "left")) == {"down", "left"}
    assert movement_keys(()) == set()
    assert movement_keys(("down",)) == set()
