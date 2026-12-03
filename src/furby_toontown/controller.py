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

class AntennaController:
    """Prefer a virtual Xbox 360 pad; fall back to keyboard input when needed."""

    def __init__(self) -> None:
        self.error: str | None = None
        self.note: str | None = None
        self.backend = "unavailable"
        self._vgamepad: Any = None
        self._pad: Any = None
        self._keyboard: KeyboardController | None = None
        self._stick = (0, 0)
        self._a_down = False
        try:
            import vgamepad as vg

            self._vgamepad = vg
            self._pad = vg.VX360Gamepad()
            self.backend = "Xbox 360 virtual controller"
        except Exception as exc:
            self.note = f"Virtual Xbox controller unavailable ({exc}); using keyboard fallback."
            self._keyboard = KeyboardController()
            if self._keyboard.available:
                self.backend = "keyboard fallback"
            else:
                self.error = self._keyboard.error or "No controller backend available."

    @property
    def available(self) -> bool:
        return self._pad is not None or bool(self._keyboard and self._keyboard.available)

    def hold(self, directions: tuple[str, ...]) -> bool:
        if self._pad is not None:
            x = (32767 if "right" in directions else 0) - (32767 if "left" in directions else 0)
            # Raw back is physically up; raw forward is physically down.
            y = (32767 if "back" in directions else 0) - (32767 if "forward" in directions else 0)
            if (x, y) == self._stick:
                return True
            try:
                self._pad.left_joystick(x_value=x, y_value=y)
                self._pad.update()
                self._stick = (x, y)
                return True
            except Exception as exc:
                self.error = f"Virtual Xbox controller failed: {exc}"
                self.release_all()
                return False
        if self._keyboard is not None:
            return self._keyboard.hold(directions)
        return False

    def tap_a(self) -> bool:
        if self._pad is not None:
            try:
                button = self._vgamepad.XUSB_BUTTON.XUSB_GAMEPAD_A
                self._pad.press_button(button=button)
                self._a_down = True
                self._pad.update()
                time.sleep(0.06)
                self._pad.release_button(button=button)
                self._a_down = False
                self._pad.update()
                return True
            except Exception as exc:
                self.error = f"Virtual Xbox controller failed: {exc}"
                self.release_all()
                return False
        if self._keyboard is not None:
            return self._keyboard.tap_ctrl()
        return False

    def release_all(self) -> None:
        if self._pad is not None:
            try:
                self._pad.left_joystick(x_value=0, y_value=0)
                if self._a_down:
                    self._pad.release_button(
                        button=self._vgamepad.XUSB_BUTTON.XUSB_GAMEPAD_A
                    )
                    self._a_down = False
                self._pad.update()
            except Exception:
                pass
            self._stick = (0, 0)
            return
        if self._keyboard is not None:
            self._keyboard.release_all()

    def close(self) -> None:
        self.release_all()
        if self._keyboard is not None:
            self._keyboard.close()
        self._pad = None