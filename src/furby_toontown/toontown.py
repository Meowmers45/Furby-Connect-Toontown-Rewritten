"""Small async client for the public Toontown Rewritten game-data API."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from .config import DEFAULT_USER_AGENT

BASE_URL = "https://www.toontownrewritten.com"


class ToontownAPIError(RuntimeError):
    """The public API did not return usable data."""


@dataclass(slots=True)
class Population:
    total_population: int
    population_by_district: dict[str, int]
    status_by_district: dict[str, str]
    last_updated: int
    fetched_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_population": self.total_population,
            "population_by_district": self.population_by_district,
            "status_by_district": self.status_by_district,
            "last_updated": self.last_updated,
            "fetched_at": self.fetched_at,
        }


@dataclass(slots=True)
class Invasion:
    district: str
    cog_type: str
    progress: str
    start_timestamp: int

    @property
    def key(self) -> tuple[str, str, int]:
        return (self.district, self.cog_type, self.start_timestamp)

    @property
    def progress_percent(self) -> float | None:
        try:
            done, total = self.progress.split("/", 1)
            return round(int(done) / int(total) * 100, 1)
        except (ValueError, ZeroDivisionError):
            return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "district": self.district,
            "cog_type": self.cog_type,
            "progress": self.progress,
            "progress_percent": self.progress_percent,
            "start_timestamp": self.start_timestamp,
        }


@dataclass(slots=True)
class SillyMeter:
    state: str
    hp: int
    winner: str | None
    next_update: int
    as_of: int
    rewards: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "hp": self.hp,
            "winner": self.winner,
            "next_update": self.next_update,
            "as_of": self.as_of,
            "rewards": self.rewards,
        }


@dataclass(slots=True)
class PopulationDelta:
    previous: int | None
    current: int
    change: int
    districts_up: list[str] = field(default_factory=list)
    districts_down: list[str] = field(default_factory=list)
    districts_offline: list[str] = field(default_factory=list)
    districts_online: list[str] = field(default_factory=list)

    @property
    def meaningful(self) -> bool:
        return self.change != 0 or bool(self.districts_up or self.districts_down or self.districts_offline or self.districts_online)


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def parse_population(payload: dict[str, Any]) -> Population:
    if not isinstance(payload, dict):
        raise ToontownAPIError("population response was not an object")
    if payload.get("error"):
        raise ToontownAPIError(str(payload["error"]))
    total = _as_int(payload.get("totalPopulation"), -1)
    if total < 0:
        raise ToontownAPIError("population response has no totalPopulation")
    by_district = {
        str(name): max(0, _as_int(value))
        for name, value in _as_dict(payload.get("populationByDistrict")).items()
    }
    status_by_district = {
        str(name): str(value).lower()
        for name, value in _as_dict(payload.get("statusByDistrict")).items()
    }
    return Population(
        total_population=total,
        population_by_district=by_district,
        status_by_district=status_by_district,
        last_updated=_as_int(payload.get("lastUpdated"), int(time.time())),
    )


def parse_invasions(payload: dict[str, Any]) -> dict[str, Invasion]:
    raw = _as_dict(payload.get("invasions")) if isinstance(payload, dict) else {}
    result: dict[str, Invasion] = {}
    for district, item in raw.items():
        if not isinstance(item, dict):
            continue
        result[str(district)] = Invasion(
            district=str(district),
            cog_type=str(item.get("type") or "Unknown Cog"),
            progress=str(item.get("progress") or "?/?"),
            start_timestamp=_as_int(item.get("startTimestamp")),
        )
    return result


def parse_silly_meter(payload: dict[str, Any]) -> SillyMeter:
    if not isinstance(payload, dict):
        raise ToontownAPIError("silly meter response was not an object")
    if payload.get("error"):
        raise ToontownAPIError(str(payload["error"]))
    rewards = payload.get("rewards")
    return SillyMeter(
        state=str(payload.get("state") or "Unknown"),
        hp=max(0, _as_int(payload.get("hp"))),
        winner=str(payload["winner"]) if payload.get("winner") else None,
        next_update=_as_int(payload.get("nextUpdateTimestamp")),
        as_of=_as_int(payload.get("asOf")),
        rewards=[str(item) for item in rewards] if isinstance(rewards, list) else [],
    )


def diff_population(previous: Population | None, current: Population) -> PopulationDelta:
    if previous is None:
        return PopulationDelta(None, current.total_population, 0)
    delta = PopulationDelta(
        previous=previous.total_population,
        current=current.total_population,
        change=current.total_population - previous.total_population,
    )
    for district, population in current.population_by_district.items():
        before = previous.population_by_district.get(district)
        if before is None:
            continue
        if population > before:
            delta.districts_up.append(district)
        elif population < before:
            delta.districts_down.append(district)
    before_status = previous.status_by_district
    for district, status in current.status_by_district.items():
        old = before_status.get(district)
        if old is None or old == status:
            continue
        if status.lower() == "online":
            delta.districts_online.append(district)
        else:
            delta.districts_offline.append(district)
    return delta


class ToontownClient:
    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.user_agent = user_agent or DEFAULT_USER_AGENT
        self._client = httpx.AsyncClient(
            base_url=BASE_URL,
            timeout=httpx.Timeout(timeout),
            headers={"User-Agent": self.user_agent, "Accept": "application/json"},
            follow_redirects=True,
            transport=transport,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str) -> Any:
        try:
            response = await self._client.get(path)
        except httpx.HTTPError as exc:
            raise ToontownAPIError(f"could not reach Toontown Rewritten: {exc}") from exc
        if response.status_code >= 500:
            raise ToontownAPIError(
                "Toontown Rewritten is busy or the game server is unavailable "
                f"(HTTP {response.status_code})"
            )
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ToontownAPIError(f"Toontown Rewritten returned HTTP {response.status_code}") from exc
        try:
            return response.json()
        except ValueError as exc:
            raise ToontownAPIError("Toontown Rewritten returned non-JSON data") from exc

    async def population(self) -> Population:
        return parse_population(await self._get("/api/population"))

    async def invasions(self) -> dict[str, Invasion]:
        return parse_invasions(await self._get("/api/invasions"))

    async def silly_meter(self) -> SillyMeter:
        return parse_silly_meter(await self._get("/api/sillymeter"))
