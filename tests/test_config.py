from __future__ import annotations

from furby_toontown.config import Settings
from furby_toontown.reactions import REACTION_KEYS, default_reaction_actions


def test_defaults_have_every_reaction() -> None:
    settings = Settings()
    assert set(settings.reaction_actions) == set(REACTION_KEYS)
    assert settings.reaction_actions == default_reaction_actions()
    assert settings.reaction_actions["species_mouse"] == [5, 3, 0, 2]
    assert settings.reaction_actions["species_cat"] == [1, 3, 0, 12]
    assert settings.reaction_actions["cog_exit"] == [11, 0, 0, 1]


def test_default_user_agent_and_legacy_migration() -> None:
    assert Settings().ttr_user_agent == "Furby Connect Tooniverse Info Reciever"
    old = Settings(ttr_user_agent="FurbyToontownBridge/1.0 (local desktop app)")
    assert old.sanitized().ttr_user_agent == "Furby Connect Tooniverse Info Reciever"


def test_sanitized_clamps_values() -> None:
    settings = Settings(
        poll_interval=1,
        population_threshold=0,
        reaction_cooldown=999,
        local_poll_interval=1,
        local_sync="no",
    ).sanitized()
    assert settings.poll_interval == 15
    assert settings.population_threshold == 1
    assert settings.reaction_cooldown == 600
    assert settings.local_poll_interval == 2
    assert settings.local_sync is False
    assert Settings(personality_cycle_size=0).sanitized().personality_cycle_size == 1
    assert Settings(personality_cycle_size=5000).sanitized().personality_cycle_size == 1000


def test_reaction_patch_merges_instead_of_replacing() -> None:
    settings = Settings().patched({"reaction_actions": {"population_up": [41, 0, 0, 0]}})
    assert settings.reaction_actions["population_up"] == [41, 0, 0, 0]
    assert settings.reaction_actions["population_down"] == [37, 1, 0, 0]


def test_old_mouse_and_cat_defaults_are_migrated() -> None:
    settings = Settings().patched(
        {
            "reaction_actions": {
                "cog_exit": [20, 0, 0, 1],
                "species_mouse": [51, 0, 0, 0],
                "species_cat": [74, 0, 5, 0],
            }
        }
    )
    assert settings.reaction_actions["cog_exit"] == [11, 0, 0, 1]
    assert settings.reaction_actions["species_mouse"] == [5, 3, 0, 2]
    assert settings.reaction_actions["species_cat"] == [1, 3, 0, 12]


def test_invalid_reaction_falls_back_to_default() -> None:
    settings = Settings().patched(
        {"reaction_actions": {"population_up": [999, 0, 0, 0], "not_an_event": [1, 2, 3, 4]}}
    )
    assert settings.reaction_actions["population_up"] == [32, 0, 0, 0]
    assert "not_an_event" not in settings.reaction_actions


def test_save_and_load_round_trip(tmp_path) -> None:
    path = tmp_path / "config.json"
    original = Settings(
        poll_interval=90,
        personality_follow=True,
        reaction_actions={**default_reaction_actions(), "population_up": [30, 1, 1, 10]},
    )
    original.save(path)
    loaded = Settings.load(path)
    assert loaded.poll_interval == 90
    assert loaded.personality_follow is True
    assert loaded.reaction_actions["population_up"] == [30, 1, 1, 10]
    assert path.read_text(encoding="utf-8").startswith("{\n")


def test_load_accepts_a_string_path(tmp_path) -> None:
    path = tmp_path / "config.json"
    Settings(poll_interval=45).save(path)
    assert Settings.load(str(path)).poll_interval == 45
