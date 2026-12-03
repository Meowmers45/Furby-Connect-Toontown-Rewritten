"""Application orchestration: Furby, Toontown, settings, and live state."""

from __future__ import annotations

import asyncio
import contextlib
import random
import time
from collections import deque
from pathlib import Path
from typing import Any

from . import __version__
from .config import Settings, config_file
from .controller import AntennaController
from .furby import DemoFurby, FurbyController
from .gamewatch import corporate_clash_running
from .localgame import LocalGameClient, LocalProbe, LocalToon
from .protocol import (
    Action,
    DlcSlot,
    PersonalityInfo,
    SensorState,
    personality_for_population,
)
from .reactions import (
    GAG_RANDOM_ACTIONS,
    REACTION_EVENTS,
    default_reaction_actions,
    reaction_event,
)
from .toontown import (
    Invasion,
    Population,
    PopulationDelta,
    SillyMeter,
    ToontownClient,
    diff_population,
)


class ServiceError(RuntimeError):
    """A user-facing state error (not connected, DLC missing, and so on)."""


class BridgeService:
    """Owns the BLE connection and the Toontown polling loop."""

    def __init__(
        self,
        *,
        demo: bool = False,
        settings_path: Path | None = None,
        toontown: ToontownClient | None = None,
        local_game: LocalGameClient | None = None,
    ) -> None:
        self.demo = demo
        self.settings_path = Path(settings_path) if settings_path else config_file()
        self.settings = Settings.load(self.settings_path)
        self.toontown = toontown or ToontownClient(self.settings.ttr_user_agent)
        self.local_game = local_game or LocalGameClient()
        self.furby: FurbyController | DemoFurby = (
            DemoFurby(self._on_furby_event) if demo else FurbyController(self._on_furby_event)
        )
        self.furby.add_sensor_callback(self._on_sensor_state)
        self.connection = "disconnected"
        self.furby_error: str | None = None
        self.slots: list[DlcSlot] = []
        self.population: Population | None = None
        self.invasions: dict[str, Invasion] = {}
        self.silly_meter: SillyMeter | None = None
        self.history: deque[dict[str, int]] = deque(maxlen=72)
        self.activity: deque[dict[str, object]] = deque(maxlen=150)
        self.last_events: deque[dict[str, object]] = deque(maxlen=14)
        self.api_errors: list[str] = []
        self.last_poll: float | None = None
        self.last_success: float | None = None
        self.personality_last_applied: int | None = None
        self.personality_applied_at: float | None = None
        self.last_reaction_at: float = 0.0
        self.last_reaction_label: str | None = None
        self.last_reaction_message: str | None = None
        self._activity_id = 0
        self._started = False
        self._poll_task: asyncio.Task[None] | None = None
        self._poll_wake = asyncio.Event()
        self._connect_lock = asyncio.Lock()
        self._dlc_lock = asyncio.Lock()
        self._personality_lock = asyncio.Lock()
        self._dlc_task: asyncio.Task[Any] | None = None
        self.dlc_reading = False
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._background: set[asyncio.Task[Any]] = set()
        self._known_invasions: set[tuple[str, str, int]] | None = None
        self._known_silly_state: str | None = None
        self._no_dlc_warned = False
        self._reaction_task: asyncio.Task[None] | None = None
        self.local_toon: LocalToon | None = None
        self.local_status = "offline" if self.settings.local_sync else "disabled"
        self.local_error: str | None = None
        self.local_last_poll: float | None = None
        self.local_cog_active = False
        self._local_cog_reacted = False
        self._local_easter_seen: set[str] = set()
        self._local_pending_easter: str | None = None
        self._local_health_last: int | None = None
        self._local_health_dead = False
        self._local_health_low = False
        self._local_health_full = False
        self._local_gags_previous: dict[str, int] | None = None
        self._local_rewards_previous: int | None = None
        self._local_cog_levels_previous: dict[str, int] | None = None
        self._keyboard: AntennaController | None = None
        self._controller_active = False
        self._controller_direction = "neutral"
        self._controller_tongue_down = False
        self._controller_error: str | None = None
        self._local_broadcast_at = 0.0
        self._local_task: asyncio.Task[None] | None = None
        self._local_worker: asyncio.Task[None] | None = None
        self._corporate_clash_task: asyncio.Task[None] | None = None
        self._corporate_clash_running = False
        self._corporate_clash_pending = False
        self._local_wake = asyncio.Event()
        self._local_queue: asyncio.Queue[tuple[str, str, float]] = asyncio.Queue(maxsize=24)

    # ------------------------------------------------------------------ lifecycle

    async def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._log("Bridge started. Waiting for Toontown Rewritten population data.")
        self._poll_task = asyncio.create_task(self._poll_loop(), name="toontown-poll")
        self._local_task = asyncio.create_task(self._local_loop(), name="local-game-poll")
        self._local_worker = asyncio.create_task(self._local_action_worker(), name="local-game-actions")
        self._corporate_clash_task = asyncio.create_task(
            self._corporate_clash_loop(), name="corporate-clash-watch"
        )
        if self.demo:
            self._spawn(self._demo_start())
        elif self.settings.auto_connect_address:
            self._spawn(self._auto_connect(self.settings.auto_connect_address))
        await self.broadcast()

    async def stop(self) -> None:
        self._started = False
        tasks = list(self._background) + [
            self._poll_task,
            self._reaction_task,
            self._local_task,
            self._local_worker,
            self._corporate_clash_task,
        ]
        for task in tasks:
            if task and not task.done():
                task.cancel()
        for task in tasks:
            if task:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        await self._disable_controller(announce=False)
        if self._keyboard is not None:
            self._keyboard.close()
        if self.furby.connected:
            with contextlib.suppress(Exception):
                await self.furby.disconnect()
        with contextlib.suppress(Exception):
            await self.toontown.close()
        with contextlib.suppress(Exception):
            await self.local_game.close()

    def _spawn(self, coroutine: Any) -> asyncio.Task[Any]:
        task = asyncio.create_task(coroutine)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return task

    async def _demo_start(self) -> None:
        await asyncio.sleep(0.45)
        with contextlib.suppress(Exception):
            await self.connect("DEMO-FURBY")

    async def _auto_connect(self, address: str) -> None:
        await asyncio.sleep(1.0)
        with contextlib.suppress(Exception):
            await self.connect(address)

    # ------------------------------------------------------------------ BLE

    @property
    def swapofwa_slot(self) -> DlcSlot | None:
        return next((slot for slot in self.slots if slot.is_swapofwa), None)

    async def scan(self, show_all: bool = False) -> list[dict[str, object]]:
        if self.connection == "connected":
            raise ServiceError("Disconnect from your Furby before scanning again.")
        try:
            devices = await self.furby.scan(timeout=8.0, show_all=show_all)
        except Exception as exc:
            message = str(exc)
            self.furby_error = message
            self._log(message, "error")
            await self.broadcast()
            raise ServiceError(message) from exc
        self.furby_error = None
        if not devices:
            self._log("No Furby found. Wake it, then try again.", "warning")
        else:
            self._log(f"Found {len(devices)} Bluetooth device(s) nearby.")
        await self.broadcast()
        return [device.to_dict() for device in devices]

    async def connect(self, address: str | None = None, name: str | None = None) -> None:
        async with self._connect_lock:
            if self.connection == "connected" and self.furby.connected:
                return
            self.connection = "connecting"
            self.furby_error = None
            self._log("Connecting to Furby over Bluetooth LE...")
            await self.broadcast()
            try:
                await self.furby.connect(address or None, name=name)
            except Exception as exc:
                self.connection = "error"
                self.furby_error = str(exc)
                self._log(str(exc), "error")
                await self.broadcast()
                raise ServiceError(str(exc)) from exc
            self.connection = "connected"
            self.personality_last_applied = None
            self._no_dlc_warned = False
            self.dlc_reading = True
            self._log(f"Connected to {self.furby.name}.", "success")
            await self.broadcast()
            with contextlib.suppress(Exception):
                await self.furby.set_antenna_color(80, 220, 190)
            with contextlib.suppress(Exception):
                await self.furby.play_action(Action(34, 0, 0, 0), patience=2.0)
            if self.settings.furby_controller:
                await self._enable_controller()
            if self.demo:
                await self._finish_connect()
            else:
                # The first 0x73 replies can take 20-30 seconds. Keep the HTTP
                # request responsive and let the DLC read finish in the background.
                self._dlc_task = self._spawn(self._finish_connect())
            await self._deliver_pending_local()
            await self.broadcast()

    async def _finish_connect(self) -> None:
        try:
            await asyncio.sleep(0.6)
            if self.connection != "connected":
                return
            self._log("Reading the Furby's DLC slots. The first replies can be slow.")
            await self.broadcast()
            await self.refresh_dlc(announce=True)
            if self.connection == "connected" and self.settings.personality_follow:
                await self._apply_current_personality(force=True)
        except asyncio.CancelledError:
            raise
        except ServiceError:
            pass
        except Exception as exc:
            self._log(f"Could not finish DLC setup: {exc}", "warning")
        finally:
            self.dlc_reading = False
            await self.broadcast()

    async def disconnect(self) -> None:
        async with self._connect_lock:
            if self._dlc_task and not self._dlc_task.done():
                self._dlc_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await self._dlc_task
            self._dlc_task = None
            await self._disable_controller(announce=False)
            with contextlib.suppress(Exception):
                await self.furby.disconnect()
            self.connection = "disconnected"
            self.furby_error = None
            self.slots = []
            self.dlc_reading = False
            self.personality_last_applied = None
            self._log("Furby disconnected.")
            await self.broadcast()

    async def refresh_dlc(self, announce: bool = True) -> list[dict[str, object]]:
        if self.connection != "connected":
            raise ServiceError("Connect to a Furby first.")
        if self._dlc_lock.locked():
            raise ServiceError("The bridge is already reading DLC slots. Give it a moment.")
        async with self._dlc_lock:
            if self.connection != "connected":
                raise ServiceError("Connect to a Furby first.")
            self.dlc_reading = True
            await self.broadcast()
            try:
                self.slots = await self.furby.read_slots()
            except Exception as exc:
                self.furby_error = f"Could not read DLC slots: {exc}"
                self.dlc_reading = False
                self._log(self.furby_error, "warning")
                await self.broadcast()
                raise ServiceError(self.furby_error) from exc
            finally:
                self.dlc_reading = False
            self.furby_error = None
            swap = self.swapofwa_slot
            if self.slots and not swap:
                if announce or self._no_dlc_warned is False:
                    self._log(
                        "SWAPOFWA.DLC was not found. Personality switching is locked "
                        "until that DLC is installed on the Furby.",
                        "warning",
                    )
                self._no_dlc_warned = True
            elif not self.slots:
                if announce:
                    self._log(
                        "The Furby did not report any DLC slots. It may still be busy; "
                        "try Refresh DLC in a moment.",
                        "warning",
                    )
                self._no_dlc_warned = False
            elif swap:
                state = "active" if swap.active else "installed but inactive"
                if announce:
                    self._log(
                        f"SWAPOFWA.DLC found in slot {swap.slot} ({state}).",
                        "success",
                    )
            await self.broadcast()
            return [slot.to_dict() for slot in self.slots]

    async def activate_dlc(self, slot: int) -> None:
        if self.connection != "connected":
            raise ServiceError("Connect to a Furby first.")
        target = next((item for item in self.slots if item.slot == slot), None)
        if target is None:
            await self.refresh_dlc(announce=False)
            target = next((item for item in self.slots if item.slot == slot), None)
        if target is None:
            raise ServiceError(f"No DLC was reported in slot {slot}.")
        self._log(f"Activating {target.name} in slot {slot}. The Furby may restart its audio.")
        await self.broadcast()
        try:
            await self.furby.activate_slot(slot)
        except Exception as exc:
            self._log(f"Could not activate slot {slot}: {exc}", "error")
            await self.broadcast()
            raise ServiceError(str(exc)) from exc
        await asyncio.sleep(1.0)
        await self.refresh_dlc(announce=False)
        self._log(f"{target.name} is now the active DLC.", "success")
        await self.broadcast()

    # ------------------------------------------------------------------ personality

    def species_eggs_enabled(self) -> bool:
        """Mouse/Cat easter eggs are only active in the Base personality."""

        return self.personality_last_applied in (None, 0)

    def personality_preview(self) -> PersonalityInfo | None:
        if not self.population:
            return None
        try:
            return personality_for_population(
                self.population.total_population,
                self.settings.personality_mapping,
                self.settings.personality_cycle_size,
            )
        except ValueError:
            return None

    async def _apply_current_personality(self, force: bool = False) -> bool:
        preview = self.personality_preview()
        if not preview:
            return False
        return await self._apply_personality(preview.index, "population", force=force)

    async def _apply_personality(self, index: int, reason: str, force: bool = False) -> bool:
        from .protocol import PERSONALITY_BY_INDEX

        if not force and not self.settings.personality_follow:
            return False
        if not self.swapofwa_slot:
            if not self._no_dlc_warned:
                self._log(
                    "Personality follow is on, but SWAPOFWA.DLC is not installed on the Furby.",
                    "warning",
                )
                self._no_dlc_warned = True
            return False
        if not force and self.personality_last_applied == index:
            return False
        info = PERSONALITY_BY_INDEX[index]
        async with self._personality_lock:
            if not force and not self.settings.personality_follow:
                return False
            if not self.swapofwa_slot:
                return False
            if not force and self.personality_last_applied == index:
                return False
            if not self.furby.connected:
                return False
            try:
                await self.furby.send_personality(index)
            except Exception as exc:
                self._log(f"Could not switch personality: {exc}", "error")
                await self.broadcast()
                return False
            previous_personality = self.personality_last_applied
            self.personality_last_applied = index
            self.personality_applied_at = time.time()
            if index != 0 and previous_personality in (None, 0):
                self._log(
                    "Species reactions will use the generic other-species action outside Base.",
                    "info",
                )
            if self.population is not None:
                detail = (
                    f"Personality set to {info.emoji} {info.name} "
                    f"(73/0/0/{index}) for {self.population.total_population:,} Toons online."
                )
            else:
                detail = f"Personality set to {info.emoji} {info.name} (73/0/0/{index})."
            self._log(detail, "action")
            self._record_event("personality", f"{info.name} personality applied")
            await self.broadcast()
            return True

    async def test_personality(self, index: int) -> None:
        if self.connection != "connected":
            raise ServiceError("Connect to a Furby first.")
        if not self.swapofwa_slot:
            raise ServiceError("SWAPOFWA.DLC must be installed before personalities can change.")
        if not 0 <= index <= 6:
            raise ServiceError("Personality index must be 0-6.")
        from .protocol import PERSONALITY_BY_INDEX

        info = PERSONALITY_BY_INDEX[index]
        self._log(f"Testing {info.name} personality (73/0/0/{index})...")
        await self.broadcast()
        try:
            await self.furby.send_personality(index)
        except Exception as exc:
            self._log(f"Personality test failed: {exc}", "error")
            await self.broadcast()
            raise ServiceError(str(exc)) from exc
        previous_personality = self.personality_last_applied
        self.personality_last_applied = index
        self.personality_applied_at = time.time()
        if index != 0 and previous_personality in (None, 0):
            self._log(
                "Species reactions will use the generic other-species action outside Base.",
                "info",
            )
        self._log(f"{info.emoji} {info.name} personality sent to the Furby.", "action")
        self._record_event("personality", f"{info.name} personality sent manually")
        await self.broadcast()

    async def test_action(self, action: Action) -> str:
        if self.connection != "connected":
            raise ServiceError("Connect to a Furby first.")
        try:
            result = await self.furby.play_action(action, patience=6.0)
        except Exception as exc:
            self._log(f"Action {action.label} failed: {exc}", "error")
            await self.broadcast()
            raise ServiceError(str(exc)) from exc
        self._log(f"Test action {action.label}: {result}.", "action")
        await self.broadcast()
        return result

    async def test_reaction(self, key: str) -> str:
        event = reaction_event(key)
        if event is None:
            raise ServiceError(f"Unknown reaction event: {key}")
        code = self.settings.reaction_actions.get(key, event.default.action.as_list())
        return await self.test_action(Action(*code))

    async def reset_reactions(self) -> None:
        await self.update_settings({"reaction_actions": default_reaction_actions()})
        self._log("Reaction choices reset to the defaults.")
        await self.broadcast()

    # ------------------------------------------------------------------ settings

    async def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        previous = self.settings
        try:
            updated = previous.patched(patch)
        except (TypeError, ValueError) as exc:
            raise ServiceError(f"Invalid setting: {exc}") from exc
        self.settings = updated
        try:
            updated.save(self.settings_path)
        except OSError as exc:
            self._log(f"Could not save settings: {exc}", "warning")
        if updated.ttr_user_agent != previous.ttr_user_agent:
            await self.toontown.close()
            self.toontown = ToontownClient(updated.ttr_user_agent)
        if updated.paused != previous.paused:
            self._log("Toontown polling paused." if updated.paused else "Toontown polling resumed.")
            self._poll_wake.set()
        if updated.personality_follow != previous.personality_follow:
            self._log(
                "Personality follow enabled."
                if updated.personality_follow
                else "Personality follow paused.",
                "success" if updated.personality_follow else "info",
            )
        if updated.personality_mapping != previous.personality_mapping:
            self._log(f"Personality mapping set to {updated.personality_mapping}.")
        if updated.personality_cycle_size != previous.personality_cycle_size:
            self._log(f"Personality cycle set to every {updated.personality_cycle_size} Toons.")
        if updated.poll_interval != previous.poll_interval:
            self._poll_wake.set()
        if updated.furby_controller != previous.furby_controller:
            if updated.furby_controller and self.furby.connected:
                await self._enable_controller()
            elif not updated.furby_controller:
                await self._disable_controller()
        if updated.local_sync != previous.local_sync:
            self._local_wake.set()
            if not updated.local_sync:
                self._release_controller_keys()
            self.local_toon = None
            self.local_cog_active = False
            self._local_cog_reacted = False
            self._local_pending_easter = None
            self._local_easter_seen.clear()
            self._reset_local_activity_tracking()
            self.local_error = None
            self.local_status = "offline" if updated.local_sync else "disabled"
            self._log(
                "Local game sync enabled." if updated.local_sync else "Local game sync disabled."
            )
        if updated.local_poll_interval != previous.local_poll_interval:
            self._local_wake.set()
        if updated.reaction_actions != previous.reaction_actions:
            self._log("Reaction choices saved.")
        if updated.personality_follow and (
            not previous.personality_follow
            or updated.personality_mapping != previous.personality_mapping
            or updated.personality_cycle_size != previous.personality_cycle_size
        ):
            self._spawn(self._apply_current_personality(force=True))
        await self.broadcast()
        return updated.to_dict()

    async def clear_activity(self) -> None:
        self.activity.clear()
        self._log("Activity cleared.")
        await self.broadcast()

    # ------------------------------------------------------------------ local game

    async def _corporate_clash_loop(self) -> None:
        while True:
            try:
                running = await asyncio.to_thread(corporate_clash_running)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._log(f"Corporate Clash detection failed: {exc}", "warning")
                running = False
            if running and not self._corporate_clash_running:
                self._corporate_clash_running = True
                self._log("Toontown: Corporate Clash detected.", "warning")
                if self._queue_local("corporate_clash", "Corporate Clash is running"):
                    self._log("Local game: Corporate Clash reaction queued.", "action")
                else:
                    self._corporate_clash_pending = True
                await self.broadcast()
            elif not running and self._corporate_clash_running:
                self._corporate_clash_running = False
                self._corporate_clash_pending = False
                self._log("Corporate Clash closed.")
                await self.broadcast()
            await asyncio.sleep(5.0)

    async def _local_loop(self) -> None:
        while True:
            try:
                if not self.settings.local_sync:
                    if self.local_status != "disabled":
                        self.local_status = "disabled"
                        self.local_toon = None
                        self.local_error = None
                        self.local_cog_active = False
                        self._local_cog_reacted = False
                        self._local_pending_easter = None
                        self._local_easter_seen.clear()
                        self._reset_local_activity_tracking()
                        await self._disable_controller(announce=False)
                        await self.broadcast()
                else:
                    await self._poll_local()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if self.local_status != "error" or self.local_error != str(exc):
                    self.local_status = "error"
                    self.local_error = str(exc)
                    self._log(f"Local game sync error: {exc}", "warning")
                    await self.broadcast()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    self._local_wake.wait(), timeout=self.settings.local_poll_interval
                )
            self._local_wake.clear()

    def _reset_local_activity_tracking(self) -> None:
        self._local_health_last = None
        self._local_health_dead = False
        self._local_health_low = False
        self._local_health_full = False
        self._local_gags_previous = None
        self._local_rewards_previous = None
        self._local_cog_levels_previous = None

    async def _enable_controller(self, announce: bool = True) -> None:
        if not self.settings.furby_controller or not self.furby.connected:
            return
        if self._keyboard is None:
            self._keyboard = AntennaController()
            if self._keyboard.note:
                self._log(self._keyboard.note, "warning")
        if not self._keyboard.available:
            self._controller_error = self._keyboard.error
            self._controller_active = False
            if announce:
                self._log(self._controller_error or "Keyboard control unavailable.", "warning")
            return
        if not self._controller_active:
            try:
                await self.furby.start_sensor_stream()
            except Exception as exc:
                self._controller_error = f"Could not start antenna sensor stream: {exc}"
                self._controller_active = False
                if announce:
                    self._log(self._controller_error, "warning")
                return
        self._controller_active = True
        self._controller_tongue_down = True
        self._controller_error = None
        if announce:
            self._log(
                f"Antenna controller enabled using {self._keyboard.backend}. "
                "Focus the Toontown window.",
                "success",
            )

    async def _disable_controller(self, announce: bool = True) -> None:
        self._release_controller_keys()
        if self._controller_active and self.furby.connected:
            with contextlib.suppress(Exception):
                await self.furby.stop_sensor_stream()
        was_active = self._controller_active
        self._controller_active = False
        self._controller_direction = "neutral"
        if announce and was_active:
            self._log("Antenna controller disabled.")

    def _release_controller_keys(self) -> None:
        if self._keyboard is not None:
            self._keyboard.release_all()
        self._controller_direction = "neutral"
        self._controller_tongue_down = False

    def _on_sensor_state(self, state: SensorState) -> None:
        tongue_pressed = bool(state.tongue_pushed)
        keyboard = self._keyboard
        if (
            tongue_pressed
            and not self._controller_tongue_down
            and self._controller_active
            and self.settings.furby_controller
            and self.local_status == "connected"
            and self.furby.connected
            and keyboard is not None
            and not keyboard.tap_a()
        ):
            self._controller_error = keyboard.error
            self._log(self._controller_error or "Antenna jump press failed.", "warning")
        self._controller_tongue_down = tongue_pressed
        if not self._controller_active or not self.settings.furby_controller:
            return
        if self.local_status != "connected" or not self.furby.connected:
            self._release_controller_keys()
            return
        if self._keyboard is None or not self._keyboard.available:
            return
        if not self._keyboard.hold(state.directions):
            self._controller_error = self._keyboard.error
            self._log(self._controller_error or "Antenna key press failed.", "warning")
            return
        if state.label != self._controller_direction:
            self._controller_direction = state.label
            with contextlib.suppress(RuntimeError):
                asyncio.get_running_loop().create_task(self.broadcast())

    async def _poll_local(self) -> None:
        probe: LocalProbe = await self.local_game.probe()
        self.local_last_poll = time.time()
        previous_status = self.local_status
        previous_toon = self.local_toon
        changed = False
        if probe.status == "connected" and probe.toon is not None:
            toon = probe.toon
            first_link = previous_toon is None
            previous_identity = previous_toon.identity if previous_toon is not None else None
            self.local_toon = toon
            self.local_status = "connected"
            self.local_error = None
            if previous_identity != toon.identity:
                self._reset_local_activity_tracking()
            if first_link:
                where = toon.zone or toon.neighborhood or "somewhere in Toontown"
                self._log(
                    f"Local game linked: {toon.name} the {toon.species.title()} in {where}.",
                    "success",
                )
                changed = True
            if toon.is_cog_area:
                if not self.local_cog_active:
                    self.local_cog_active = True
                    self._log(f"Cog area entered: {toon.zone or toon.neighborhood}.", "warning")
                    changed = True
                if not self._local_cog_reacted:
                    if self._queue_local("cog_enter", f"entered {toon.zone or toon.neighborhood}"):
                        self._local_cog_reacted = True
                        self._log("Local game: Furby is scared.", "action")
                    elif first_link or previous_status != "connected":
                        self._log(
                            "Cog area detected. Connect a Furby for the scared reaction.",
                            "warning",
                        )
            else:
                if self.local_cog_active:
                    self.local_cog_active = False
                    self._log("Back in a safe area.", "success")
                    changed = True
                    if self._local_cog_reacted:
                        self._queue_local("cog_exit", "left the Cog area")
                    self._local_cog_reacted = False
                self._maybe_species_easter(toon)
            self._handle_local_health(toon)
            self._handle_local_gags_rewards(toon)
            self._handle_local_cog_suits(toon)
            if self.settings.furby_controller and not self._controller_active:
                await self._enable_controller(announce=False)
        else:
            if previous_toon is not None or previous_status != probe.status:
                if previous_toon is not None:
                    self._log("Local game link lost.", "warning")
                elif probe.status == "consent":
                    self._log(
                        "Local game detected. Allow the companion app in the in-game prompt.",
                        "warning",
                    )
                elif probe.status == "waiting":
                    self._log("Local game is starting its companion API.")
                elif probe.status == "error":
                    self._log(f"Local game API error: {probe.detail}", "warning")
                changed = True
            if self.local_toon is not None:
                self.local_toon = None
                self.local_cog_active = False
                self._local_cog_reacted = False
                self._local_pending_easter = None
                self._local_easter_seen.clear()
                self._reset_local_activity_tracking()
            if self.local_status == "connected" and self._controller_active:
                await self._disable_controller(announce=False)
            self.local_status = probe.status
            self.local_error = probe.detail if probe.status in {"consent", "waiting", "error"} else None
        if changed or time.time() - self._local_broadcast_at >= 10.0:
            self._local_broadcast_at = time.time()
            await self.broadcast()

    def _species_event_key(self, toon: LocalToon | None = None) -> str:
        target = toon or self.local_toon
        if target is not None and self.species_eggs_enabled():
            if target.is_mouse:
                return "species_mouse"
            if target.is_cat:
                return "species_cat"
        return "species_other"

    def _maybe_species_easter(self, toon: LocalToon) -> None:
        if toon.identity in self._local_easter_seen:
            return
        key = self._species_event_key(toon)
        if self._queue_local(key, f"{toon.species.title()} Toon detected"):
            self._local_easter_seen.add(toon.identity)
            self._local_pending_easter = None
            self._log(
                f"Species reaction: {toon.species.title()} Toon detected, queued {key.replace('species_', '')}.",
                "action",
            )
        elif self._local_pending_easter != key:
            self._local_pending_easter = key
            self._log(
                f"Species reaction waiting: {toon.species.title()} Toon detected. Connect a Furby to hear it.",
                "info",
            )

    def _handle_local_health(self, toon: LocalToon) -> None:
        maximum = max(1, toon.laff_max)
        current = toon.laff_current
        if self._local_health_last is None:
            self._local_health_last = current
            self._local_health_dead = current <= 0
            self._local_health_low = 0 < current * 4 < maximum
            self._local_health_full = current >= maximum
            if current <= 0:
                self._queue_zero_health_sequence(current, maximum)
                self._local_health_dead = True
            return

        previous = self._local_health_last
        if current <= 0:
            if not self._local_health_dead:
                self._queue_zero_health_sequence(current, maximum)
                self._local_health_dead = True
            self._local_health_low = True
            self._local_health_full = False
            self._local_health_last = current
            return

        self._local_health_dead = False
        if current * 4 < maximum:
            if not self._local_health_low:
                self._queue_local("health_low", f"laff {current}/{maximum}")
                self._local_health_low = True
        else:
            self._local_health_low = False

        became_full = current >= maximum and previous < maximum
        if current >= maximum:
            if not self._local_health_full:
                self._queue_local("health_full", f"laff {current}/{maximum}")
                self._local_health_full = True
        else:
            self._local_health_full = False

        if (
            not became_full
            and current * 4 > maximum * 3
            and previous * 4 <= maximum * 3
        ):
            self._queue_local("health_high", f"laff {current}/{maximum}")

        if current - previous >= 30:
            self._queue_local(
                "health_gain", f"laff {previous} -> {current}/{maximum}"
            )
        self._local_health_last = current

    def _queue_zero_health_sequence(self, current: int, maximum: int) -> None:
        if self._queue_local("health_zero", f"laff {current}/{maximum}", delay_after=5.0):
            self._queue_local("health_zero_followup", "five seconds later")

    def _handle_local_gags_rewards(self, toon: LocalToon) -> None:
        if self._local_gags_previous is not None:
            previous = self._local_gags_previous
            used = any(
                current > previous.get(track, 0)
                for track, current in toon.gag_experience.items()
            )
            if used:
                self._queue_local("gag_used", "Gag experience increased")
        self._local_gags_previous = dict(toon.gag_experience)

        if (
            self._local_rewards_previous is not None
            and toon.reward_units < self._local_rewards_previous
        ):
            self._queue_local("reward_used", "Reward quantity decreased")
        self._local_rewards_previous = toon.reward_units

    def _handle_local_cog_suits(self, toon: LocalToon) -> None:
        if self._local_cog_levels_previous is not None:
            previous = self._local_cog_levels_previous
            for department, level in toon.cog_suit_levels.items():
                if level > previous.get(department, level):
                    self._queue_local(
                        "cog_suit_level", f"{department} suit reached level {level}"
                    )
                    break
        self._local_cog_levels_previous = dict(toon.cog_suit_levels)

    async def _deliver_pending_local(self) -> None:
        if not self.furby.connected:
            return
        if self._corporate_clash_pending and self._queue_local(
            "corporate_clash", "Corporate Clash is running"
        ):
            self._corporate_clash_pending = False
            self._log("Local game: Corporate Clash reaction queued.", "action")
        if self.local_toon is None:
            return
        if self.local_cog_active:
            if not self._local_cog_reacted and self._queue_local(
                "cog_enter", f"entered {self.local_toon.zone or self.local_toon.neighborhood}"
            ):
                self._local_cog_reacted = True
                self._log("Local game: Furby is scared.", "action")
            return
        if self._local_pending_easter is not None:
            key = self._local_pending_easter
            if key.startswith("species_"):
                key = self._species_event_key(self.local_toon)
            if self._queue_local(key, f"{self.local_toon.species.title()} Toon detected"):
                self._local_easter_seen.add(self.local_toon.identity)
                self._local_pending_easter = None
                self._log(f"Species reaction: {key.replace('species_', '')} queued.", "action")

    def _queue_local(self, key: str, message: str, delay_after: float = 0.0) -> bool:
        if not self.settings.local_sync or not self.furby.connected:
            return False
        if self._local_queue.full():
            with contextlib.suppress(asyncio.QueueEmpty):
                self._local_queue.get_nowait()
        with contextlib.suppress(asyncio.QueueFull):
            self._local_queue.put_nowait((key, message, max(0.0, delay_after)))
            return True
        return False

    async def _local_action_worker(self) -> None:
        while True:
            key, message, delay_after = await self._local_queue.get()
            try:
                if not self.settings.local_sync or not self.furby.connected:
                    continue
                if key.startswith("species_"):
                    key = self._species_event_key(self.local_toon)
                event = reaction_event(key)
                if event is None:
                    continue
                selected = self.settings.reaction_actions.get(
                    key, event.default.action.as_list()
                )
                if key == "gag_used" and selected == event.default.action.as_list():
                    action = random.choice(GAG_RANDOM_ACTIONS)
                else:
                    action = Action(*selected)
                result = await self.furby.play_action(action, patience=8.0)
                self._log(
                    f"Local game: {event.label} — {message} [{action.label}] ({result}).",
                    "action",
                )
                self._record_event(f"local_{key}", message)
                if delay_after > 0:
                    await asyncio.sleep(delay_after)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._log(f"Local game reaction failed: {exc}", "warning")
            finally:
                self._local_queue.task_done()
                await self.broadcast()

    # ------------------------------------------------------------------ polling

    async def _poll_loop(self) -> None:
        while True:
            if not self.settings.paused:
                try:
                    await self._poll_once()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self._log(f"Polling error: {exc}", "error")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._poll_wake.wait(), timeout=self.settings.poll_interval)
            self._poll_wake.clear()

    async def _poll_once(self) -> None:
        started = time.time()
        population_result, invasion_result, silly_result = await asyncio.gather(
            self.toontown.population(),
            self.toontown.invasions(),
            self.toontown.silly_meter(),
            return_exceptions=True,
        )
        errors: list[str] = []
        population: Population | None = None
        invasions: dict[str, Invasion] | None = None
        silly: SillyMeter | None = None
        if isinstance(population_result, BaseException):
            errors.append(f"Population: {population_result}")
        else:
            population = population_result
        if isinstance(invasion_result, BaseException):
            errors.append(f"Invasions: {invasion_result}")
        else:
            invasions = invasion_result
        if isinstance(silly_result, BaseException):
            errors.append(f"Silly Meter: {silly_result}")
        else:
            silly = silly_result
        self.api_errors = errors
        self.last_poll = started

        delta: PopulationDelta | None = None
        new_invasions: list[Invasion] = []
        silly_transition: tuple[str, str] | None = None
        if population is not None:
            delta = diff_population(self.population, population)
            if self.population is not None:
                if delta.districts_offline:
                    self._log(
                        "District status changed: "
                        + ", ".join(delta.districts_offline)
                        + " went offline.",
                        "warning",
                    )
                    self._record_event("district_offline", ", ".join(delta.districts_offline))
                if delta.districts_online:
                    self._log(
                        "District status changed: "
                        + ", ".join(delta.districts_online)
                        + " came online.",
                        "success",
                    )
                    self._record_event("district_online", ", ".join(delta.districts_online))
                threshold = self.settings.population_threshold
                if abs(delta.change) >= threshold:
                    direction = "up" if delta.change > 0 else "down"
                    self._log(
                        f"Population {direction} {abs(delta.change):+,} to "
                        f"{population.total_population:,}.",
                        "success" if delta.change > 0 else "warning",
                    )
                    self._record_event(
                        f"population_{direction}",
                        f"{delta.change:+d} toons ({population.total_population:,} online)",
                    )
            self.population = population
            self.history.append(
                {"t": int(population.fetched_at), "total": population.total_population}
            )
            self.last_success = time.time()
        if invasions is not None:
            current_keys = {item.key for item in invasions.values()}
            if self._known_invasions is not None:
                new_invasions = [
                    item for item in invasions.values() if item.key not in self._known_invasions
                ]
                for invasion in new_invasions:
                    self._log(
                        f"New invasion: {invasion.cog_type} in {invasion.district} "
                        f"({invasion.progress}).",
                        "warning",
                    )
                    self._record_event(
                        "invasion",
                        f"{invasion.cog_type} in {invasion.district}",
                    )
            self._known_invasions = current_keys
            self.invasions = invasions
        if silly is not None:
            if self._known_silly_state is not None and silly.state != self._known_silly_state:
                silly_transition = (self._known_silly_state, silly.state)
                self._log(f"Silly Meter is now {silly.state}.", "success")
                self._record_event("silly_meter", silly.state)
            self._known_silly_state = silly.state
            self.silly_meter = silly
        self.last_poll = time.time()

        personality_changed = False
        if self.population is not None and self.settings.personality_follow:
            personality_changed = await self._apply_current_personality()

        candidate = self._choose_reaction(delta, new_invasions, silly_transition)
        if (
            candidate
            and not personality_changed
            and self.connection == "connected"
            and not self.settings.paused
            and time.time() - self.last_reaction_at >= self.settings.reaction_cooldown
            and (self._reaction_task is None or self._reaction_task.done())
        ):
            key, message = candidate
            event = reaction_event(key)
            if event is None:
                await self.broadcast()
                return
            action = Action(
                *self.settings.reaction_actions.get(key, event.default.action.as_list())
            )
            self._reaction_task = asyncio.create_task(
                self._perform_reaction(action, event.label, message), name="furby-reaction"
            )
            self.last_reaction_at = time.time()
            self.last_reaction_label = event.label
            self.last_reaction_message = message
        await self.broadcast()

    def _choose_reaction(
        self,
        delta: PopulationDelta | None,
        new_invasions: list[Invasion],
        silly_transition: tuple[str, str] | None,
    ) -> tuple[str, str] | None:
        candidates: list[tuple[int, str, str]] = []
        if delta is not None and self.settings.react_to_population:
            if delta.districts_offline:
                candidates.append(
                    (10, "district_offline", ", ".join(delta.districts_offline) + " went offline")
                )
            if delta.change <= -self.settings.population_threshold:
                candidates.append(
                    (
                        20,
                        "population_down",
                        f"{delta.change:+d} toons ({delta.current:,} online)",
                    )
                )
            if delta.change >= self.settings.population_threshold:
                candidates.append(
                    (
                        50,
                        "population_up",
                        f"{delta.change:+d} toons ({delta.current:,} online)",
                    )
                )
            if delta.districts_online:
                candidates.append(
                    (60, "district_online", ", ".join(delta.districts_online) + " came online")
                )
        if new_invasions and self.settings.react_to_invasions:
            invasion = new_invasions[0]
            candidates.append(
                (
                    30,
                    "invasion",
                    f"{invasion.cog_type} invaded {invasion.district}",
                )
            )
        if silly_transition and self.settings.react_to_silly_meter:
            _old, new = silly_transition
            if new == "Reward":
                candidates.append((40, "silly_reward", "Silly Meter rewards are live"))
            elif new == "Active":
                candidates.append((70, "silly_active", "Silly Meter is charging up"))
        if not candidates:
            return None
        _, key, message = min(candidates, key=lambda item: item[0])
        return key, message

    async def _perform_reaction(self, action: Action, label: str, message: str) -> None:
        if not self.furby.connected:
            return
        try:
            result = await self.furby.play_action(action)
            self._log(f"Furby reacted: {label} [{action.label}] ({result}).", "action")
        except Exception as exc:
            self._log(f"Furby reaction failed: {exc}", "error")
        await self.broadcast()

    # ------------------------------------------------------------------ state

    def snapshot(self) -> dict[str, Any]:
        swap = self.swapofwa_slot
        preview = self.personality_preview()
        applied = None
        if self.personality_last_applied is not None:
            from .protocol import PERSONALITY_BY_INDEX

            applied = PERSONALITY_BY_INDEX.get(self.personality_last_applied)
        return {
            "app": {
                "version": __version__,
                "demo": self.demo,
                "now": time.time(),
                "config_path": str(self.settings_path),
            },
            "furby": {
                "state": self.connection,
                "connected": self.furby.connected,
                "name": self.furby.name,
                "address": self.furby.address,
                "firmware": getattr(self.furby, "firmware", ""),
                "error": self.furby_error,
                "dlc_reading": self.dlc_reading,
                "slots": [slot.to_dict() for slot in self.slots],
                "swapofwa": {
                    "found": swap is not None,
                    "slot": swap.slot if swap else None,
                    "active": bool(swap and swap.active),
                    "name": swap.name if swap else None,
                },
            },
            "toontown": {
                "population": self.population.to_dict() if self.population else None,
                "history": list(self.history),
                "invasions": [item.to_dict() for item in self.invasions.values()],
                "silly_meter": self.silly_meter.to_dict() if self.silly_meter else None,
                "errors": self.api_errors,
                "last_poll": self.last_poll,
                "last_success": self.last_success,
                "paused": self.settings.paused,
            },
            "local_game": {
                "enabled": self.settings.local_sync,
                "status": self.local_status,
                "error": self.local_error,
                "last_poll": self.local_last_poll,
                "cog_active": self.local_cog_active,
                "species_eggs": self.species_eggs_enabled(),
                "toon": self.local_toon.to_dict() if self.local_toon else None,
            },
            "corporate_clash": {"running": self._corporate_clash_running},
            "controller": {
                "enabled": self.settings.furby_controller,
                "active": self._controller_active,
                "backend": self._keyboard.backend if self._keyboard else None,
                "direction": self._controller_direction,
                "error": self._controller_error,
            },
            "settings": self.settings.to_dict(),
            "personality": {
                "available": swap is not None,
                "enabled": self.settings.personality_follow,
                "mapping": self.settings.personality_mapping,
                "cycle_size": self.settings.personality_cycle_size,
                "preview": (
                    {
                        "index": preview.index,
                        "key": preview.key,
                        "name": preview.name,
                        "emoji": preview.emoji,
                        "color": preview.color,
                        "blurb": preview.blurb,
                    }
                    if preview
                    else None
                ),
                "applied": (
                    {
                        "index": applied.index,
                        "key": applied.key,
                        "name": applied.name,
                        "emoji": applied.emoji,
                        "color": applied.color,
                    }
                    if applied
                    else None
                ),
                "applied_at": self.personality_applied_at,
                "switch_slot": swap.slot if swap else None,
                "switch_active": bool(swap and swap.active),
            },
            "reaction": {
                "last_at": self.last_reaction_at or None,
                "label": self.last_reaction_label,
                "message": self.last_reaction_message,
            },
            "reactions": {
                "events": [event.to_dict() for event in REACTION_EVENTS],
                "selected": self.settings.reaction_actions,
            },
            "events": list(self.last_events),
            "activity": list(self.activity),
        }

    async def broadcast(self) -> None:
        if not self._subscribers:
            return
        payload = self.snapshot()
        for queue in list(self._subscribers):
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(payload)

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=8)
        self._subscribers.add(queue)
        queue.put_nowait(self.snapshot())
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(queue)

    # ------------------------------------------------------------------ helpers

    def _record_event(self, kind: str, message: str) -> None:
        self.last_events.append(
            {"kind": kind, "message": message, "at": time.time()}
        )

    def _log(self, message: str, level: str = "info") -> None:
        self._activity_id += 1
        self.activity.append(
            {
                "id": self._activity_id,
                "at": time.time(),
                "level": level,
                "message": message,
            }
        )

    def _on_furby_event(self, kind: str, data: dict[str, object]) -> None:
        if kind != "disconnected" or data.get("manual"):
            return
        if self.connection != "connected":
            return
        self.connection = "disconnected"
        self.slots = []
        self.personality_last_applied = None
        self._release_controller_keys()
        self._controller_active = False
        self.furby_error = "The Furby disconnected. Wake it and connect again."
        self._log(self.furby_error, "warning")
        with contextlib.suppress(RuntimeError):
            asyncio.get_running_loop().create_task(self.broadcast())
