from __future__ import annotations

import asyncio

import pytest

from furby_toontown.furby import FurbyError
from furby_toontown.localgame import LocalProbe, LocalToon
from furby_toontown.protocol import Action, DlcSlot, SensorState
from furby_toontown.service import BridgeService, ServiceError
from furby_toontown.toontown import Invasion, Population, PopulationDelta, SillyMeter


class FakeLocalGame:
    def __init__(self, probes: list[LocalProbe]) -> None:
        self.probes = list(probes)
        self.last = probes[-1]
        self.closed = False

    async def probe(self) -> LocalProbe:
        if self.probes:
            self.last = self.probes.pop(0)
        return self.last

    async def close(self) -> None:
        self.closed = True


def local_toon(
    species: str = "Cat",
    zone: str = "Toontown Central",
    *,
    laff_current: int = 30,
    laff_max: int = 40,
    gag_experience: dict[str, int] | None = None,
    reward_units: int = 0,
    cog_suit_levels: dict[str, int] | None = None,
) -> LocalToon:
    return LocalToon(
        name="Silly Whiskers",
        species=species,
        zone=zone,
        neighborhood="Toontown Central" if zone == "Toontown Central" else "Sellbot Headquarters",
        district="Zapwood",
        laff_current=laff_current,
        laff_max=laff_max,
        gag_experience=gag_experience or {},
        reward_units=reward_units,
        cog_suit_levels=cog_suit_levels or {},
    )


class FakeToontown:
    def __init__(self) -> None:
        self.population_value = Population(
            total_population=1000,
            population_by_district={"Zapwood": 500, "Splat Summit": 300},
            status_by_district={"Zapwood": "online", "Splat Summit": "online"},
            last_updated=1,
        )
        self.invasions_value: dict[str, Invasion] = {}
        self.silly_value = SillyMeter("Active", 1000, None, 2, 1)
        self.closed = False

    async def population(self) -> Population:
        return self.population_value

    async def invasions(self) -> dict[str, Invasion]:
        return self.invasions_value

    async def silly_meter(self) -> SillyMeter:
        return self.silly_value

    async def close(self) -> None:
        self.closed = True


@pytest.fixture
async def service(tmp_path):
    fake = FakeToontown()
    bridge = BridgeService(demo=True, settings_path=tmp_path / "config.json", toontown=fake)
    await bridge.connect("DEMO-FURBY")
    yield bridge
    await bridge.stop()


@pytest.mark.asyncio
async def test_connect_reads_dlc_and_finds_swapofwa(service) -> None:
    assert service.connection == "connected"
    assert service.swapofwa_slot is not None
    assert service.swapofwa_slot.slot == 2
    assert service.snapshot()["furby"]["swapofwa"]["found"] is True


@pytest.mark.asyncio
async def test_personality_preview_uses_population(service) -> None:
    service.population = Population(
        total_population=1407,
        population_by_district={"Zapwood": 300},
        status_by_district={"Zapwood": "online"},
        last_updated=1,
    )
    info = service.personality_preview()
    assert info is not None
    assert info.name == "Base"
    service.settings = service.settings.patched({"personality_mapping": "bands"})
    assert service.personality_preview().name == "Princess"


@pytest.mark.asyncio
async def test_manual_personality_sends_packet(service) -> None:
    await service.test_personality(4)
    assert service.personality_last_applied == 4
    assert service.snapshot()["personality"]["applied"]["name"] == "Pirate"
    assert any("73/0/0/4" in entry["message"] for entry in service.activity)


@pytest.mark.asyncio
async def test_reaction_choice_can_be_changed_and_tested(service) -> None:
    await service.update_settings({"reaction_actions": {"population_up": [41, 0, 0, 0]}})
    assert service.settings.reaction_actions["population_up"] == [41, 0, 0, 0]
    result = await service.test_reaction("population_up")
    assert result == "played"
    assert service.snapshot()["reactions"]["selected"]["population_up"] == [41, 0, 0, 0]


@pytest.mark.asyncio
async def test_unknown_reaction_is_rejected(service) -> None:
    with pytest.raises(ServiceError):
        await service.test_reaction("not_an_event")


@pytest.mark.asyncio
async def test_reaction_priority_prefers_district_offline(service) -> None:
    service.settings = service.settings.patched(
        {"react_to_population": True, "react_to_invasions": True, "population_threshold": 10}
    )
    delta = PopulationDelta(
        previous=1000,
        current=1100,
        change=100,
        districts_offline=["Splat Summit"],
    )
    invasion = Invasion("Zapwood", "Downsizer", "100/200", 10)
    candidate = service._choose_reaction(delta, [invasion], None)
    assert candidate is not None
    assert candidate[0] == "district_offline"


@pytest.mark.asyncio
async def test_reaction_respects_threshold_and_toggles(service) -> None:
    service.settings = service.settings.patched({"population_threshold": 50})
    small = PopulationDelta(previous=1000, current=1020, change=20)
    assert service._choose_reaction(small, [], None) is None
    service.settings = service.settings.patched({"react_to_population": False})
    big = PopulationDelta(previous=1000, current=1100, change=100)
    assert service._choose_reaction(big, [], None) is None


@pytest.mark.asyncio
async def test_poll_detects_population_and_schedules_a_reaction(service) -> None:
    fake = service.toontown
    await service._poll_once()
    assert service.population is not None
    assert service.population.total_population == 1000
    fake.population_value = Population(
        total_population=1075,
        population_by_district={"Zapwood": 550, "Splat Summit": 320},
        status_by_district={"Zapwood": "online", "Splat Summit": "online"},
        last_updated=2,
    )
    service.settings = service.settings.patched({"reaction_cooldown": 0})
    await service._poll_once()
    assert service.population.total_population == 1075
    assert any(item["kind"] == "population_up" for item in service.last_events)
    await asyncio.sleep(0.25)
    assert any("Furby reacted" in entry["message"] for entry in service.activity)


@pytest.mark.asyncio
async def test_all_dlc_slots_are_preserved(service) -> None:
    service.slots = [
        DlcSlot(0, "TU003410", 100, 1, False),
        DlcSlot(2, "SWAPOFWA", 200, 2, True),
    ]
    snapshot = service.snapshot()
    assert len(snapshot["furby"]["slots"]) == 2
    assert snapshot["furby"]["slots"][1]["swapofwa"] is True


@pytest.mark.asyncio
async def test_action_requires_connection(service) -> None:
    await service.disconnect()
    with pytest.raises(ServiceError):
        await service.test_action(Action(34, 0, 0, 0))

def drain(queue) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    while not queue.empty():
        key, message, _delay = queue.get_nowait()
        items.append((key, message))
        queue.task_done()
    return items


@pytest.mark.asyncio
async def test_local_cat_easter_egg_and_cog_fear_once(tmp_path) -> None:
    fake = FakeLocalGame(
        [
            LocalProbe("connected", local_toon("Cat"), port=1547),
            LocalProbe("connected", local_toon("Cat", "Sellbot HQ Courtyard"), port=1547),
            LocalProbe("connected", local_toon("Cat", "Sellbot HQ Courtyard"), port=1547),
            LocalProbe("connected", local_toon("Cat"), port=1547),
        ]
    )
    bridge = BridgeService(
        demo=True,
        settings_path=tmp_path / "local.json",
        toontown=FakeToontown(),
        local_game=fake,
    )
    try:
        await bridge.connect("DEMO-FURBY")
        await bridge._poll_local()
        assert bridge.local_status == "connected"
        assert bridge.local_toon is not None
        assert drain(bridge._local_queue) == [("species_cat", "Cat Toon detected")]
        assert "silly whiskers|cat" in bridge._local_easter_seen

        await bridge._poll_local()
        assert bridge.local_cog_active is True
        assert bridge._local_cog_reacted is True
        assert drain(bridge._local_queue) == [("cog_enter", "entered Sellbot HQ Courtyard")]

        await bridge._poll_local()
        assert drain(bridge._local_queue) == []

        await bridge._poll_local()
        assert bridge.local_cog_active is False
        assert bridge._local_cog_reacted is False
        assert drain(bridge._local_queue) == [("cog_exit", "left the Cog area")]
    finally:
        await bridge.stop()


@pytest.mark.asyncio
async def test_local_easter_egg_waits_for_furby(tmp_path) -> None:
    fake = FakeLocalGame([LocalProbe("connected", local_toon("Mouse"), port=1547)])
    bridge = BridgeService(
        demo=True,
        settings_path=tmp_path / "local.json",
        toontown=FakeToontown(),
        local_game=fake,
    )
    try:
        await bridge._poll_local()
        assert bridge._local_pending_easter == "species_mouse"
        assert drain(bridge._local_queue) == []
        await bridge.connect("DEMO-FURBY")
        assert drain(bridge._local_queue) == [("species_mouse", "Mouse Toon detected")]
    finally:
        await bridge.stop()


@pytest.mark.asyncio
async def test_local_cog_fear_waits_for_furby(tmp_path) -> None:
    fake = FakeLocalGame(
        [LocalProbe("connected", local_toon("Dog", "Field Office"), port=1547)]
    )
    bridge = BridgeService(
        demo=True,
        settings_path=tmp_path / "local.json",
        toontown=FakeToontown(),
        local_game=fake,
    )
    try:
        await bridge._poll_local()
        assert bridge.local_cog_active is True
        assert bridge._local_cog_reacted is False
        assert drain(bridge._local_queue) == []
        await bridge.connect("DEMO-FURBY")
        assert drain(bridge._local_queue) == [("cog_enter", "entered Field Office")]
        assert bridge._local_cog_reacted is True
    finally:
        await bridge.stop()


@pytest.mark.asyncio
async def test_species_reactions_use_generic_outside_base_personality(service) -> None:
    await service.test_personality(4)
    assert service.species_eggs_enabled() is False
    service._maybe_species_easter(local_toon("Mouse"))
    assert drain(service._local_queue) == [("species_other", "Mouse Toon detected")]
    assert service.snapshot()["local_game"]["species_eggs"] is False

    await service.test_personality(0)
    assert service.species_eggs_enabled() is True
    assert service.snapshot()["local_game"]["species_eggs"] is True
    service._maybe_species_easter(local_toon("Cat"))
    assert drain(service._local_queue) == [("species_cat", "Cat Toon detected")]




@pytest.mark.asyncio
async def test_other_species_reaction(service) -> None:
    service._maybe_species_easter(local_toon("Dog"))
    assert drain(service._local_queue) == [("species_other", "Dog Toon detected")]


@pytest.mark.asyncio
async def test_health_thresholds_and_delayed_sad_sequence(service) -> None:
    service._handle_local_health(local_toon(laff_current=40, laff_max=100))
    assert drain(service._local_queue) == []

    service._handle_local_health(local_toon(laff_current=10, laff_max=100))
    assert drain(service._local_queue) == [("health_low", "laff 10/100")]

    service._handle_local_health(local_toon(laff_current=0, laff_max=100))
    first = service._local_queue.get_nowait()
    second = service._local_queue.get_nowait()
    service._local_queue.task_done()
    service._local_queue.task_done()
    assert first[0] == "health_zero"
    assert first[1] == "laff 0/100"
    assert first[2] == 5.0
    assert second[:2] == ("health_zero_followup", "five seconds later")

    service._handle_local_health(local_toon(laff_current=100, laff_max=100))
    keys = [item[0] for item in drain(service._local_queue)]
    assert "health_full" in keys
    assert "health_gain" in keys
    assert "health_high" not in keys


@pytest.mark.asyncio
async def test_health_high_and_gain(service) -> None:
    service._handle_local_health(local_toon(laff_current=50, laff_max=100))
    assert drain(service._local_queue) == []
    service._handle_local_health(local_toon(laff_current=80, laff_max=100))
    assert drain(service._local_queue) == [
        ("health_high", "laff 80/100"),
        ("health_gain", "laff 50 -> 80/100"),
    ]


@pytest.mark.asyncio
async def test_gag_reward_and_cog_suit_activity(service) -> None:
    service._handle_local_gags_rewards(
        local_toon(gag_experience={"throw": 10}, reward_units=5)
    )
    service._handle_local_cog_suits(local_toon(cog_suit_levels={"s": 7}))
    assert drain(service._local_queue) == []

    service._handle_local_gags_rewards(
        local_toon(gag_experience={"throw": 25}, reward_units=4)
    )
    service._handle_local_cog_suits(local_toon(cog_suit_levels={"s": 8}))
    assert drain(service._local_queue) == [
        ("gag_used", "Gag experience increased"),
        ("reward_used", "Reward quantity decreased"),
        ("cog_suit_level", "s suit reached level 8"),
    ]




class FakeKeyboard:
    available = True
    error = None
    backend = "fake"

    def __init__(self) -> None:
        self.held: set[str] = set()
        self.taps = 0

    def hold(self, directions: tuple[str, ...]) -> bool:
        keys = {
            "forward": "down",
            "back": "up",
            "left": "left",
            "right": "right",
        }
        self.held = {keys[item] for item in directions if item in keys}
        return True

    def tap_a(self) -> bool:
        self.taps += 1
        return True

    def release_all(self) -> None:
        self.held.clear()

    def close(self) -> None:
        self.release_all()


@pytest.mark.asyncio
async def test_antenna_controller_presses_arrow_keys(service) -> None:
    fake = FakeKeyboard()
    service._keyboard = fake
    service._controller_active = True
    service.local_status = "connected"
    service.settings = service.settings.patched({"furby_controller": True})

    service._on_sensor_state(SensorState(forward=True))
    assert fake.held == {"down"}
    assert service._controller_direction == "forward"

    service._on_sensor_state(SensorState(forward=True, left=True))
    assert fake.held == {"down", "left"}
    assert service._controller_direction == "forward-left"

    service._on_sensor_state(SensorState())
    assert fake.held == set()
    assert service._controller_direction == "neutral"

    service._on_sensor_state(SensorState(right=True))
    assert fake.held == {"right"}

    service._on_sensor_state(SensorState(tongue_pushed=True))
    assert fake.taps == 1
    service._on_sensor_state(SensorState(tongue_pushed=True))
    assert fake.taps == 1
    service._on_sensor_state(SensorState())
    service._on_sensor_state(SensorState(tongue_pushed=True))
    assert fake.taps == 2

    service.local_status = "offline"
    service._on_sensor_state(SensorState(right=True))
    assert fake.held == set()


@pytest.mark.asyncio
async def test_corporate_clash_reaction_is_queued_on_connect(service) -> None:
    service._corporate_clash_pending = True
    service.local_toon = None
    await service._deliver_pending_local()
    assert drain(service._local_queue) == [
        ("corporate_clash", "Corporate Clash is running")
    ]


@pytest.mark.asyncio
async def test_local_state_is_exposed(tmp_path) -> None:
    fake = FakeLocalGame([LocalProbe("connected", local_toon("Mouse"), port=1547)])
    bridge = BridgeService(
        demo=True,
        settings_path=tmp_path / "local.json",
        toontown=FakeToontown(),
        local_game=fake,
    )
    try:
        await bridge.connect("DEMO-FURBY")
        await bridge._poll_local()
        local = bridge.snapshot()["local_game"]
        assert local["status"] == "connected"
        assert local["toon"]["species"] == "Mouse"
        assert local["cog_active"] is False
    finally:
        await bridge.stop()



@pytest.mark.asyncio
async def test_scan_failure_is_a_friendly_error(service, monkeypatch) -> None:
    async def fail(*_args, **_kwargs):
        raise FurbyError("Bluetooth device is turned off")

    monkeypatch.setattr(service.furby, "scan", fail)
    await service.disconnect()
    with pytest.raises(ServiceError, match="turned off"):
        await service.scan()
    assert service.furby_error == "Bluetooth device is turned off"
