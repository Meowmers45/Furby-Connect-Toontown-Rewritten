"""Optional global arrow-key controller used by the Furby antenna joystick."""

from __future__ import annotations

import contextlib
import time
from typing import Any

MOVEMENT_KEYS: dict[str, str] = {
    # The toy's raw forward/back bits are inverted relative to the physical
    # antenna direction on tested units, so swap the vertical arrows here.
    "forward": "down",
    "back": "up",
    "left": "left",
    "right": "right",
}


def movement_keys(directions: tuple[str, ...]) -> set[str]:
    return {MOVEMENT_KEYS[item] for item in directions if item in MOVEMENT_KEYS}


class KeyboardController:
    """Press and hold arrow keys while the antenna is deflected."""

    def __init__(self) -> None:
        self.error: str | None = None
        self._controller: Any = None
        self._keys: dict[str, Any] = {}
        self._held: set[str] = set()
        try:
            from pynput.keyboard import Controller, Key

            self._controller = Controller()
            self._keys = {
                "up": Key.up,
                "down": Key.down,
                "left": Key.left,
                "right": Key.right,
                "ctrl": Key.ctrl,
            }
        except Exception as exc:
            self.error = f"Keyboard control unavailable: {exc}"

    @property
    def available(self) -> bool:
        return self._controller is not None

    def hold(self, directions: tuple[str, ...]) -> bool:
        desired = movement_keys(directions)
        if not self.available:
            return False
        try:
            for name in self._held - desired:
                self._controller.release(self._keys[name])
            for name in desired - self._held:
                self._controller.press(self._keys[name])
            self._held = desired
            return True
        except Exception as exc:
            self.error = f"Keyboard control failed: {exc}"
            self.release_all()
            return False

    def tap_ctrl(self) -> bool:
        """Tap Control once, which is Toontown's default jump key."""

        if not self.available:
            return False
        try:
            self._controller.press(self._keys["ctrl"])
            time.sleep(0.06)
            self._controller.release(self._keys["ctrl"])
            return True
        except Exception as exc:
            self.error = f"Keyboard control failed: {exc}"
            return False

    def release_all(self) -> None:
        if self._controller is None:
            self._held.clear()
            return
        for name in list(self._held):
            with contextlib.suppress(Exception):
                self._controller.release(self._keys[name])
        self._held.clear()

    def close(self) -> None:
        self.release_all()
