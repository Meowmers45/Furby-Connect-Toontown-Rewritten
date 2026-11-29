"""Configuration and platform-specific data paths."""

from __future__ import annotations

import json
import os
import platform
import tempfile
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from .reactions import clean_reaction_actions, default_reaction_actions

APP_NAME = "FurbyToontown"
DEFAULT_USER_AGENT = "Furby Connect Tooniverse Info Reciever"
LEGACY_USER_AGENTS = {
    "FurbyToontownBridge/1.0 (local desktop app)",
    "FurbyToontownBridge/1.0 (local companion integration)",
    "FurbyToontownBridge/1.0 (you@example.com)",
}


def config_dir() -> Path:
    override = os.environ.get("FURBY_TOONTOWN_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    system = platform.system()
    if system == "Windows":
        root = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(root) / APP_NAME
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    root = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(root) / "furby-toontown"


def config_file() -> Path:
    override = os.environ.get("FURBY_TOONTOWN_CONFIG")
    if override:
        return Path(override).expanduser()
    return config_dir() / "config.json"


def _as_bool(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
    return default


@dataclass(slots=True)
class Settings:
    poll_interval: int = 60
    population_threshold: int = 25
    reaction_cooldown: int = 30
    react_to_population: bool = True
    react_to_invasions: bool = True
    react_to_silly_meter: bool = True
    personality_follow: bool = False
    personality_mapping: str = "cycle"
    personality_cycle_size: int = 25
    paused: bool = False
    local_sync: bool = True
    local_poll_interval: int = 4
    furby_controller: bool = False
    auto_connect_address: str = ""
    ttr_user_agent: str = DEFAULT_USER_AGENT
    reaction_actions: dict[str, list[int]] = field(default_factory=default_reaction_actions)

    def sanitized(self) -> Settings:
        mapping = self.personality_mapping if self.personality_mapping in {"cycle", "bands"} else "cycle"
        agent = (self.ttr_user_agent or DEFAULT_USER_AGENT).strip()[:200] or DEFAULT_USER_AGENT
        if agent in LEGACY_USER_AGENTS:
            agent = DEFAULT_USER_AGENT
        address = (self.auto_connect_address or "").strip()[:120]
        return replace(
            self,
            poll_interval=max(15, min(600, int(self.poll_interval))),
            population_threshold=max(1, min(1000, int(self.population_threshold))),
            reaction_cooldown=max(0, min(600, int(self.reaction_cooldown))),
            personality_cycle_size=max(1, min(1000, int(self.personality_cycle_size))),
            local_poll_interval=max(2, min(30, int(self.local_poll_interval))),
            local_sync=_as_bool(self.local_sync, True),
            furby_controller=_as_bool(self.furby_controller, False),
            react_to_population=_as_bool(self.react_to_population, True),
            react_to_invasions=_as_bool(self.react_to_invasions, True),
            react_to_silly_meter=_as_bool(self.react_to_silly_meter, True),
            personality_follow=_as_bool(self.personality_follow, False),
            paused=_as_bool(self.paused, False),
            personality_mapping=mapping,
            ttr_user_agent=agent,
            auto_connect_address=address,
            reaction_actions=clean_reaction_actions(self.reaction_actions),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Settings:
        known = {item.name for item in fields(cls)}
        clean = {key: value for key, value in data.items() if key in known}
        try:
            return cls(**clean).sanitized()
        except (TypeError, ValueError):
            return cls()

    def patched(self, patch: dict[str, Any]) -> Settings:
        allowed = set(self.to_dict())
        clean = {key: value for key, value in patch.items() if key in allowed}
        if isinstance(clean.get("reaction_actions"), dict):
            clean["reaction_actions"] = {
                **self.reaction_actions,
                **clean["reaction_actions"],
            }
        candidate = replace(self, **clean)
        return candidate.sanitized()

    def save(self, path: Path | None = None) -> Path:
        destination = Path(path) if path else config_file()
        destination.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_dict(), indent=2) + "\n"
        handle, temporary = tempfile.mkstemp(
            prefix=".config-", suffix=".json", dir=destination.parent
        )
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(payload)
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return destination

    @classmethod
    def load(cls, path: Path | None = None) -> Settings:
        source = Path(path) if path else config_file()
        try:
            raw = json.loads(source.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        settings = cls.from_dict(raw)
        env_agent = os.environ.get("TTR_USER_AGENT")
        if env_agent:
            settings = replace(settings, ttr_user_agent=env_agent.strip()[:200])
        return settings
