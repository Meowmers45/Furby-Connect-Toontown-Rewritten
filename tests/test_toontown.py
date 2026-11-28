from __future__ import annotations

import httpx
import pytest

from furby_toontown.toontown import (
    Invasion,
    Population,
    ToontownAPIError,
    ToontownClient,
    diff_population,
    parse_invasions,
    parse_population,
    parse_silly_meter,
)

POPULATION = {
    "error": None,
    "totalPopulation": 1164,
    "populationByDistrict": {"Zapwood": 353, "Splat Summit": 291},
    "statusByDistrict": {"Zapwood": "online", "Splat Summit": "online"},
    "lastUpdated": 1778702505,
}


def test_parse_population() -> None:
    population = parse_population(POPULATION)
    assert population.total_population == 1164
    assert population.population_by_district["Zapwood"] == 353
    assert population.status_by_district["Splat Summit"] == "online"
    assert population.last_updated == 1778702505


def test_parse_population_rejects_missing_total() -> None:
    with pytest.raises(ToontownAPIError):
        parse_population({"populationByDistrict": {}})


def test_parse_invasions() -> None:
    invasions = parse_invasions(
        {
            "invasions": {
                "Hiccup Hills": {
                    "type": "Downsizer",
                    "progress": "3153/4000",
                    "startTimestamp": 1778700207,
                }
            }
        }
    )
    assert invasions["Hiccup Hills"].cog_type == "Downsizer"
    assert invasions["Hiccup Hills"].progress_percent == 78.8


def test_parse_silly_meter() -> None:
    meter = parse_silly_meter(
        {
            "state": "Reward",
            "hp": 4212472,
            "winner": "Double Jellybeans",
            "nextUpdateTimestamp": 1778703300,
            "asOf": 1778702541,
            "rewards": ["Double Jellybeans"],
        }
    )
    assert meter.state == "Reward"
    assert meter.winner == "Double Jellybeans"
    assert meter.rewards == ["Double Jellybeans"]


def test_diff_population() -> None:
    previous = Population(
        total_population=1100,
        population_by_district={"Zapwood": 300, "Splat Summit": 200},
        status_by_district={"Zapwood": "online", "Splat Summit": "online"},
        last_updated=1,
    )
    current = Population(
        total_population=1164,
        population_by_district={"Zapwood": 353, "Splat Summit": 190},
        status_by_district={"Zapwood": "online", "Splat Summit": "offline"},
        last_updated=2,
    )
    delta = diff_population(previous, current)
    assert delta.change == 64
    assert delta.districts_up == ["Zapwood"]
    assert delta.districts_down == ["Splat Summit"]
    assert delta.districts_offline == ["Splat Summit"]
    assert delta.meaningful


@pytest.mark.asyncio
async def test_client_uses_the_public_endpoints() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/api/population":
            return httpx.Response(200, json=POPULATION)
        if request.url.path == "/api/invasions":
            return httpx.Response(200, json={"invasions": {}, "lastUpdated": 1})
        if request.url.path == "/api/sillymeter":
            return httpx.Response(
                200,
                json={
                    "state": "Active",
                    "hp": 100,
                    "rewards": [],
                    "rewardDescriptions": [],
                    "rewardPoints": [None, None, None],
                    "nextUpdateTimestamp": 1,
                    "asOf": 1,
                },
            )
        return httpx.Response(404)

    client = ToontownClient(transport=httpx.MockTransport(handler))
    try:
        assert (await client.population()).total_population == 1164
        assert await client.invasions() == {}
        assert (await client.silly_meter()).state == "Active"
    finally:
        await client.close()
    assert seen == ["/api/population", "/api/invasions", "/api/sillymeter"]


@pytest.mark.asyncio
async def test_client_reports_server_errors() -> None:
    client = ToontownClient(
        transport=httpx.MockTransport(lambda _request: httpx.Response(500, text="nope"))
    )
    try:
        with pytest.raises(ToontownAPIError, match="busy or the game server"):
            await client.population()
    finally:
        await client.close()


def test_invasion_key_includes_start_time() -> None:
    a = Invasion("Zapwood", "Downsizer", "1/2", 10)
    b = Invasion("Zapwood", "Downsizer", "1/2", 11)
    assert a.key != b.key
