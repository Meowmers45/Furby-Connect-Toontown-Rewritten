from __future__ import annotations

import httpx

from furby_toontown.localgame import (
    LocalGameClient,
    LocalToon,
    is_cog_area,
    parse_local_info,
)


def toon(
    species: str = "Cat",
    zone: str = "Toontown Central",
    laff_current: int = 34,
    laff_max: int = 40,
) -> LocalToon:
    return LocalToon(
        name="Silly Whiskers",
        species=species,
        zone=zone,
        neighborhood="Toontown Central",
        district="Zapwood",
        laff_current=laff_current,
        laff_max=laff_max,
    )


def test_cog_area_detection() -> None:
    assert is_cog_area("Sellbot HQ Courtyard", "Sellbot Headquarters")
    assert is_cog_area("Cashbot Mint", "Cashbot Headquarters")
    assert is_cog_area("Field Office", "Toontown Central")
    assert is_cog_area("Cog Building", "Silly Street")
    assert is_cog_area("Bossbot HQ", "Bossbot Headquarters")
    assert is_cog_area("CEO Battle", "Bossbot Headquarters")
    assert not is_cog_area("Toontown Central", "Toontown Central")
    assert not is_cog_area("Silly Street", "Toontown Central")
    assert not is_cog_area("", "")


def test_species_easter_helpers() -> None:
    assert toon("Mouse").is_mouse
    assert toon("Cat").is_cat
    assert not toon("Dog").is_cat
    assert toon("Cat").identity == "silly whiskers|cat"


def test_parse_local_info() -> None:
    probe = parse_local_info(
        {
            "toon": {"name": "Silly Whiskers", "species": "Cat"},
            "location": {
                "zone": "Sellbot HQ Courtyard",
                "neighborhood": "Sellbot Headquarters",
                "district": "Zapwood",
            },
            "laff": {"current": 34, "max": 40},
            "gags": {"throw": {"experience": {"current": 123, "next": 200}}},
            "rewards": {
                "sos": {"Doctor": 2},
                "pinkslips": 3,
                "summons": {"flunky": {"single": True}},
            },
            "cogsuits": {"s": {"hasDisguise": True, "level": 7}},
        },
        port=1547,
    )
    assert probe.status == "connected"
    assert probe.port == 1547
    assert probe.toon is not None
    assert probe.toon.is_cat
    assert probe.toon.is_cog_area
    assert probe.toon.to_dict()["laff_current"] == 34
    assert probe.toon.gag_experience == {"throw": 123}
    assert probe.toon.reward_units == 6
    assert probe.toon.cog_suit_levels == {"s": 7}


def test_parse_local_info_waits_for_toon() -> None:
    probe = parse_local_info({"toon": None, "location": {}})
    assert probe.status == "waiting"
    assert probe.toon is None


async def test_client_reads_local_api_with_required_headers() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["host"] = request.headers.get("host", "")
        seen["authorization"] = request.headers.get("authorization", "")
        seen["user_agent"] = request.headers.get("user-agent", "")
        assert request.url.path == "/all.json"
        return httpx.Response(
            200,
            json={
                "toon": {"name": "Silly Whiskers", "species": "Mouse"},
                "location": {
                    "zone": "Toontown Central",
                    "neighborhood": "Toontown Central",
                    "district": "Zapwood",
                },
                "laff": {"current": 20, "max": 20},
            },
        )

    client = LocalGameClient(
        authorization="test-token",
        transport=httpx.MockTransport(handler),
    )
    try:
        probe = await client.probe()
    finally:
        await client.close()
    assert probe.status == "connected"
    assert probe.toon is not None
    assert probe.toon.is_mouse
    assert seen["host"] == "localhost:1547"
    assert seen["authorization"] == "test-token"
    assert seen["user_agent"] == "Furby Connect Tooniverse Info Reciever"


async def test_client_reports_consent() -> None:
    client = LocalGameClient(
        transport=httpx.MockTransport(lambda _request: httpx.Response(403)),
    )
    try:
        probe = await client.probe()
    finally:
        await client.close()
    assert probe.status == "consent"


async def test_client_reports_offline_when_ports_are_closed() -> None:
    def offline(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client = LocalGameClient(transport=httpx.MockTransport(offline))
    try:
        probe = await client.probe()
    finally:
        await client.close()
    assert probe.status == "offline"


async def test_client_does_not_cache_an_incomplete_toon() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"toon": None})

    client = LocalGameClient(transport=httpx.MockTransport(handler))
    try:
        first = await client.probe()
        second = await client.probe()
    finally:
        await client.close()
    assert first.status == "waiting"
    assert second.status == "waiting"
    assert calls == 12  # no cache is kept until a Toon is loaded
