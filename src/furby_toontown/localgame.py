"""Client for Toontown Rewritten's local Companion App API."""

from __future__ import annotations

import asyncio
import re
import secrets
from dataclasses import dataclass
from typing import Any

import httpx

LOCAL_PORTS: tuple[int, ...] = (1547, 1548, 1549, 1550, 1551, 1552)
DEFAULT_LOCAL_USER_AGENT = "FurbyToontownBridge/1.0 (local companion integration)"

COG_KEYWORDS = (
    "cog",
    "sellbot",
    "lawbot",
    "cashbot",
    "bossbot",
    "field office",
    "factory",
    "mint",
    "district attorney",
    "golf course",
    "courtyard",
    "executive office",
    "cog building",
    "cog nation",
    "cog tower",
    "cog battle",
)
COG_BOSS_RE = re.compile(r"\b(ceo|cfo|cj|vp)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class LocalToon:
    name: str
    species: str
    zone: str
    neighborhood: str
    district: str
    laff_current: int
    laff_max: int

    @property
    def species_key(self) -> str:
        return self.species.strip().lower()

    @property
    def is_mouse(self) -> bool:
        return self.species_key == "mouse"

    @property
    def is_cat(self) -> bool:
        return self.species_key == "cat"

    @property
    def is_cog_area(self) -> bool:
        return is_cog_area(self.zone, self.neighborhood)

    @property
    def identity(self) -> str:
        return f"{self.name.strip().lower()}|{self.species_key}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "species": self.species,
            "zone": self.zone,
            "neighborhood": self.neighborhood,
            "district": self.district,
            "laff_current": self.laff_current,
            "laff_max": self.laff_max,
            "cog_area": self.is_cog_area,
        }


@dataclass(frozen=True, slots=True)
class LocalProbe:
    status: str
    toon: LocalToon | None = None
    detail: str = ""
    port: int | None = None


def is_cog_area(zone: str, neighborhood: str = "") -> bool:
    text = f"{zone} {neighborhood}".strip().casefold()
    if not text:
        return False
    if any(keyword in text for keyword in COG_KEYWORDS):
        return True
    return bool(COG_BOSS_RE.search(text))


def parse_local_info(payload: dict[str, Any], port: int | None = None) -> LocalProbe:
    toon = payload.get("toon")
    location = payload.get("location")
    if not isinstance(toon, dict) or not toon.get("species"):
        return LocalProbe("waiting", detail="The local API is up, but no Toon is loaded yet.", port=port)
    location = location if isinstance(location, dict) else {}
    laff = payload.get("laff")
    laff = laff if isinstance(laff, dict) else {}
    current = _as_int(laff.get("current"))
    maximum = _as_int(laff.get("max"))
    return LocalProbe(
        "connected",
        LocalToon(
            name=str(toon.get("name") or "Unnamed Toon"),
            species=str(toon.get("species") or "Unknown"),
            zone=str(location.get("zone") or ""),
            neighborhood=str(location.get("neighborhood") or ""),
            district=str(location.get("district") or ""),
            laff_current=current,
            laff_max=maximum,
        ),
        port=port,
    )


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class LocalGameClient:
    """Probe localhost:1547-1552 and read the current Toon from /info.json."""

    def __init__(
        self,
        user_agent: str = DEFAULT_LOCAL_USER_AGENT,
        *,
        authorization: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 1.2,
    ) -> None:
        self.user_agent = user_agent or DEFAULT_LOCAL_USER_AGENT
        self.authorization = authorization or secrets.token_urlsafe(24)
        self.port: int | None = None
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout, connect=min(0.5, timeout)),
            trust_env=False,
            transport=transport,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def probe(self) -> LocalProbe:
        first: LocalProbe | None = None
        if self.port is not None:
            first = await self._probe_port(self.port)
            if first.status == "connected":
                return first
            if first.status == "consent":
                return first
            self.port = None

        saw_consent = False
        saw_waiting = False
        saw_error = False
        details: list[str] = []
        for port in LOCAL_PORTS:
            if first is not None and port == first.port:
                continue
            result = await self._probe_port(port)
            if result.status == "connected":
                self.port = port
                return result
            if result.status == "consent":
                saw_consent = True
                details.append(result.detail)
            elif result.status == "waiting":
                saw_waiting = True
                details.append(result.detail)
            elif result.status == "error":
                saw_error = True
                details.append(result.detail)

        if saw_consent:
            return LocalProbe("consent", detail="Allow the companion app in-game.", port=first.port if first else None)
        if saw_waiting:
            return LocalProbe("waiting", detail="The game is starting its local API.", port=first.port if first else None)
        if saw_error:
            return LocalProbe("error", detail=details[0])
        if first is not None and first.status == "error":
            return first
        return LocalProbe("offline")

    async def _probe_port(self, port: int) -> LocalProbe:
        headers = {
            "Host": f"localhost:{port}",
            "Authorization": self.authorization,
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }
        try:
            response = await self._client.get(
                f"http://localhost:{port}/info.json", headers=headers
            )
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return LocalProbe("offline", port=port)
        except httpx.ReadTimeout:
            return LocalProbe("waiting", detail="Waiting for the in-game companion prompt.", port=port)
        except httpx.HTTPError as exc:
            return LocalProbe("error", detail=f"Local API error: {exc}", port=port)
        if response.status_code in (401, 403):
            return LocalProbe(
                "consent",
                detail="Allow the companion app in-game.",
                port=port,
            )
        if response.status_code == 404:
            return LocalProbe("waiting", detail="The local API did not recognise /info.json.", port=port)
        if response.status_code >= 500:
            return LocalProbe("waiting", detail="The game is still starting its local API.", port=port)
        if response.status_code != 200:
            return LocalProbe("error", detail=f"Local API returned HTTP {response.status_code}.", port=port)
        try:
            payload = response.json()
        except ValueError:
            return LocalProbe("error", detail="The local API returned non-JSON data.", port=port)
        if not isinstance(payload, dict):
            return LocalProbe("error", detail="The local API returned an unexpected response.", port=port)
        return parse_local_info(payload, port=port)

    async def probe_many(self) -> LocalProbe:
        """Compatibility alias for callers that want an explicit probe."""

        return await self.probe()

    async def wait_until_ready(self, timeout: float = 15.0) -> LocalProbe:
        """Poll until the game answers or timeout, without blocking the caller."""

        deadline = asyncio.get_running_loop().time() + timeout
        last = LocalProbe("offline")
        while asyncio.get_running_loop().time() < deadline:
            last = await self.probe()
            if last.status == "connected":
                return last
            await asyncio.sleep(1.0)
        return last
