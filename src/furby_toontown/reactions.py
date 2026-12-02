"""Reaction events and the action choices the user can assign to each one."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .protocol import Action


@dataclass(frozen=True, slots=True)
class ReactionChoice:
    label: str
    action: Action

    def to_dict(self) -> dict[str, Any]:
        return {"label": self.label, "action": self.action.as_list()}


@dataclass(frozen=True, slots=True)
class ReactionEvent:
    key: str
    label: str
    description: str
    default: ReactionChoice
    choices: tuple[ReactionChoice, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "description": self.description,
            "default": self.default.action.as_list(),
            "choices": [choice.to_dict() for choice in self.choices],
        }


def choice(label: str, code: tuple[int, int, int, int]) -> ReactionChoice:
    return ReactionChoice(label, Action(*code))


REACTION_EVENTS: tuple[ReactionEvent, ...] = (
    ReactionEvent(
        "population_up",
        "Population rises",
        "The total number of Toons online grows past your threshold.",
        choice("Love it!", (32, 0, 0, 0)),
        (
            choice("Love it!", (32, 0, 0, 0)),
            choice("We did it!", (41, 0, 0, 0)),
            choice("Yaaaas", (30, 1, 1, 10)),
            choice("Success! Kah has it!", (55, 2, 7, 2)),
            choice("Woo! Laughing", (17, 0, 0, 2)),
            choice("A big laugh", (45, 0, 2, 0)),
        ),
    ),
    ReactionEvent(
        "population_down",
        "Population falls",
        "The total number of Toons online drops past your threshold.",
        choice("But, noooooooo", (37, 1, 0, 0)),
        (
            choice("But, noooooooo", (37, 1, 0, 0)),
            choice("Lah... kah no likey", (20, 0, 0, 4)),
            choice("Hold me!", (12, 1, 0, 5)),
            choice("Kah miss friends", (36, 0, 1, 0)),
            choice("Ho-old me!", (25, 0, 0, 4)),
            choice("Whimpering", (37, 1, 0, 4)),
        ),
    ),
    ReactionEvent(
        "district_offline",
        "District goes offline",
        "A Toontown district changes status and is no longer online.",
        choice("Huh! What was that?", (20, 0, 0, 0)),
        (
            choice("Huh! What was that?", (20, 0, 0, 0)),
            choice("Throwing a fit", (37, 1, 0, 2)),
            choice("Why oo-nye scared?", (43, 0, 3, 0)),
            choice("Kah be back", (28, 0, 0, 0)),
            choice("A worried whine", (25, 0, 0, 4)),
            choice("Hold me!", (12, 1, 0, 5)),
        ),
    ),
    ReactionEvent(
        "district_online",
        "District comes back",
        "A Toontown district returns to online status.",
        choice("Connected!", (34, 0, 0, 0)),
        (
            choice("Connected!", (34, 0, 0, 0)),
            choice("Woooh, kah back!", (29, 0, 0, 0)),
            choice("Hey, hey!", (40, 0, 0, 0)),
            choice("Success, kah has it", (39, 2, 5, 3)),
            choice("Team Furby for the win!", (41, 0, 0, 4)),
            choice("Cartoonival is ready", (39, 2, 0, 0)),
        ),
    ),
    ReactionEvent(
        "invasion",
        "New Cog invasion",
        "A new invasion appears in one of the districts.",
        choice("Challenge accepted", (54, 0, 0, 1)),
        (
            choice("Challenge accepted", (54, 0, 0, 1)),
            choice("Let us get this party started", (37, 0, 2, 2)),
            choice("Hey, old pal", (30, 0, 1, 0)),
            choice("Waugh!", (21, 0, 0, 0)),
            choice("Hey! Stop it", (43, 0, 5, 0)),
            choice("A trumpet fart", (19, 0, 0, 0)),
        ),
    ),
    ReactionEvent(
        "silly_reward",
        "Silly Meter rewards",
        "The Silly Meter enters its Reward state and all Toons get a boost.",
        choice("Success! Kah has it!", (55, 2, 7, 2)),
        (
            choice("Success! Kah has it!", (55, 2, 7, 2)),
            choice("We did it!", (41, 0, 0, 0)),
            choice("Legendary!", (48, 0, 3, 1)),
            choice("Woo! Laughing", (17, 0, 0, 2)),
            choice("A big laugh", (45, 0, 2, 0)),
            choice("Kah love it", (44, 5, 0, 0)),
        ),
    ),
    ReactionEvent(
        "silly_active",
        "Silly Meter starts",
        "The Silly Meter becomes active and starts collecting particles.",
        choice("Let us do this!", (37, 0, 2, 0)),
        (
            choice("Let us do this!", (37, 0, 2, 0)),
            choice("Connected!", (34, 0, 0, 0)),
            choice("Beatboxing", (17, 0, 0, 5)),
            choice("Do (a musical note)", (71, 0, 0, 0)),
            choice("Ooh, new stuff", (42, 0, 1, 0)),
            choice("Ding ding, egg ready", (39, 2, 0, 0)),
        ),
    ),
    ReactionEvent(
        "corporate_clash",
        "Corporate Clash opened",
        "Toontown: Corporate Clash is detected instead of Toontown Rewritten.",
        choice("Corporate Clash reaction", (55, 2, 1, 0)),
        (
            choice("Corporate Clash reaction", (55, 2, 1, 0)),
            choice("Yaaaas", (30, 1, 1, 10)),
            choice("We did it!", (41, 0, 0, 0)),
            choice("Success! Kah has it!", (55, 2, 7, 2)),
            choice("Woo! Laughing", (17, 0, 0, 2)),
            choice("A big laugh", (45, 0, 2, 0)),
        ),
    ),
    ReactionEvent(
        "cog_enter",
        "Enter a Cog area",
        "Your Toon enters a Cog HQ, Cog building, Field Office, factory, mint, or boss area.",
        choice("Waugh! (scared)", (21, 0, 0, 0)),
        (
            choice("Waugh! (scared)", (21, 0, 0, 0)),
            choice("Gah, careful mo", (21, 0, 0, 3)),
            choice("Throwing a fit", (37, 1, 0, 2)),
            choice("Whimpering", (37, 1, 0, 4)),
            choice("Why oo-nye scared?", (43, 0, 3, 0)),
            choice("Huh! What was that?", (20, 0, 0, 0)),
        ),
    ),
    ReactionEvent(
        "cog_exit",
        "Leave a Cog area",
        "Your Toon is back in a safe area after a Cog-related zone.",
        choice("A big sigh", (11, 0, 0, 1)),
        (
            choice("A big sigh", (11, 0, 0, 1)),
            choice("Phew! Relieved giggle", (20, 0, 0, 1)),
            choice("Phew, never again", (11, 0, 0, 0)),
            choice("We did it!", (41, 0, 0, 0)),
            choice("A sleepy sigh", (25, 0, 0, 1)),
            choice("Kah be back", (28, 0, 0, 0)),
        ),
    ),
    ReactionEvent(
        "species_mouse",
        "Your Toon is a mouse",
        "Easter egg: a mouse Toon makes the Furby squeak.",
        choice("Squeak!", (5, 3, 0, 2)),
        (
            choice("Squeak!", (5, 3, 0, 2)),
            choice("Squeak + giggle", (51, 0, 0, 0)),
            choice("Excited squee", (55, 2, 7, 7)),
            choice("Haaa, squish", (39, 1, 8, 1)),
            choice("Wah do do (sing)", (17, 0, 0, 3)),
            choice("A big laugh", (45, 0, 2, 0)),
        ),
    ),
    ReactionEvent(
        "species_cat",
        "Your Toon is a cat",
        "Easter egg: a cat Toon makes the Furby meow.",
        choice("Meow, meow", (1, 3, 0, 12)),
        (
            choice("Meow, meow", (1, 3, 0, 12)),
            choice("Mew mew meew", (1, 3, 0, 10)),
            choice("Meow, meow, meow", (74, 0, 5, 0)),
            choice("Got to be kitten kah", (74, 0, 5, 1)),
            choice("Purring", (74, 0, 5, 2)),
            choice("Think me cute?", (30, 1, 0, 6)),
        ),
    ),
    ReactionEvent(
        "species_other",
        "Your Toon is another species",
        "Any other species, and Mouse/Cat Toons outside the Base personality, use this reaction.",
        choice("Other species hello", (39, 3, 10, 0)),
        (
            choice("Other species hello", (39, 3, 10, 0)),
            choice("Hey, hey!", (40, 0, 0, 0)),
            choice("Connected!", (34, 0, 0, 0)),
            choice("Woo! Laughing", (17, 0, 0, 2)),
            choice("Love it!", (32, 0, 0, 0)),
            choice("A big laugh", (45, 0, 2, 0)),
        ),
    ),
    ReactionEvent(
        "cog_suit_level",
        "Cog disguise level up",
        "A Cog suit gains a level.",
        choice("Cog suit level up", (39, 1, 9, 0)),
        (
            choice("Cog suit level up", (39, 1, 9, 0)),
            choice("We did it!", (41, 0, 0, 0)),
            choice("Success! Kah has it!", (55, 2, 7, 2)),
            choice("Yaaaas", (30, 1, 1, 10)),
            choice("Legendary!", (48, 0, 3, 1)),
            choice("A big laugh", (45, 0, 2, 0)),
        ),
    ),
    ReactionEvent(
        "health_zero",
        "Toon goes sad",
        "Current laff reaches 0 or -1.",
        choice("Scared and sad", (43, 0, 10, 0)),
        (
            choice("Scared and sad", (43, 0, 10, 0)),
            choice("Waugh!", (21, 0, 0, 0)),
            choice("Unhappy crying", (21, 0, 0, 1)),
            choice("Throwing a fit", (37, 1, 0, 2)),
            choice("Whimpering", (37, 1, 0, 4)),
            choice("Kah be back", (28, 0, 0, 0)),
        ),
    ),
    ReactionEvent(
        "health_zero_followup",
        "Sad reaction follow-up",
        "Played five seconds after the Toon goes sad.",
        choice("Recovery line", (68, 0, 1, 0)),
        (
            choice("Recovery line", (68, 0, 1, 0)),
            choice("Phew, never again", (11, 0, 0, 0)),
            choice("A big sigh", (11, 0, 0, 1)),
            choice("We did it!", (41, 0, 0, 0)),
            choice("Kah be back", (28, 0, 0, 0)),
            choice("Connected!", (34, 0, 0, 0)),
        ),
    ),
    ReactionEvent(
        "health_low",
        "Health below 25%",
        "Current laff drops below one quarter of maximum. The supplied action was blank, so this default is a placeholder you can change.",
        choice("Unhappy crying (placeholder)", (21, 0, 0, 1)),
        (
            choice("Unhappy crying (placeholder)", (21, 0, 0, 1)),
            choice("Whimpering", (37, 1, 0, 4)),
            choice("Hold me!", (12, 1, 0, 5)),
            choice("Why oo-nye scared?", (43, 0, 3, 0)),
            choice("A worried whine", (25, 0, 0, 4)),
            choice("Lah... kah no likey", (20, 0, 0, 4)),
        ),
    ),
    ReactionEvent(
        "health_high",
        "Health above 75%",
        "Current laff climbs back above three quarters of maximum.",
        choice("Cheer!", (34, 0, 0, 3)),
        (
            choice("Cheer!", (34, 0, 0, 3)),
            choice("Singing cheer", (17, 3, 0, 6)),
            choice("We did it!", (41, 0, 0, 0)),
            choice("Woo! Laughing", (17, 0, 0, 2)),
            choice("Love it!", (32, 0, 0, 0)),
            choice("A big laugh", (45, 0, 2, 0)),
        ),
    ),
    ReactionEvent(
        "health_full",
        "Health reaches 100%",
        "Current laff reaches maximum.",
        choice("Full health celebration", (55, 2, 15, 0)),
        (
            choice("Full health celebration", (55, 2, 15, 0)),
            choice("We did it!", (41, 0, 0, 0)),
            choice("Success! Kah has it!", (55, 2, 7, 2)),
            choice("Legendary!", (48, 0, 3, 1)),
            choice("Cheer!", (34, 0, 0, 3)),
            choice("Singing cheer", (17, 3, 0, 6)),
        ),
    ),
    ReactionEvent(
        "health_gain",
        "Health increase of 30+",
        "Current laff increases by at least 30 points.",
        choice("Big heal", (39, 2, 3, 4)),
        (
            choice("Big heal", (39, 2, 3, 4)),
            choice("Yaaaas", (30, 1, 1, 10)),
            choice("We did it!", (41, 0, 0, 0)),
            choice("Woo! Laughing", (17, 0, 0, 2)),
            choice("Cheer!", (34, 0, 0, 3)),
            choice("Love it!", (32, 0, 0, 0)),
        ),
    ),
    ReactionEvent(
        "reward_used",
        "Reward used",
        "A reward quantity decreases in the local API.",
        choice("Reward used", (42, 0, 4, 0)),
        (
            choice("Reward used", (42, 0, 4, 0)),
            choice("Yaaaas", (30, 1, 1, 10)),
            choice("Success! Kah has it!", (55, 2, 7, 2)),
            choice("We did it!", (41, 0, 0, 0)),
            choice("Woo! Laughing", (17, 0, 0, 2)),
            choice("Cheer!", (34, 0, 0, 3)),
        ),
    ),
    ReactionEvent(
        "gag_used",
        "Gag used",
        "A Gag track gains experience. The default picks one of the five requested reactions at random.",
        choice("Random Gag reaction", (39, 0, 0, 2)),
        (
            choice("Random Gag reaction", (39, 0, 0, 2)),
            choice("Gag reaction 2", (39, 0, 0, 1)),
            choice("Gag reaction 3", (39, 2, 4, 2)),
            choice("Gag reaction 4", (39, 2, 5, 4)),
            choice("Gag reaction 5", (39, 4, 1, 0)),
        ),
    ),
)

REACTION_BY_KEY: dict[str, ReactionEvent] = {event.key: event for event in REACTION_EVENTS}
REACTION_KEYS: tuple[str, ...] = tuple(event.key for event in REACTION_EVENTS)
GAG_RANDOM_ACTIONS: tuple[Action, ...] = (
    Action(39, 0, 0, 2),
    Action(39, 0, 0, 1),
    Action(39, 2, 4, 2),
    Action(39, 2, 5, 4),
    Action(39, 4, 1, 0),
)


def _valid_action(value: Any) -> bool:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return False
    return all(isinstance(part, int) and not isinstance(part, bool) and 0 <= part <= 255 for part in value)


def default_reaction_actions() -> dict[str, list[int]]:
    return {event.key: event.default.action.as_list() for event in REACTION_EVENTS}


LEGACY_DEFAULTS: dict[str, list[int]] = {
    "cog_exit": [20, 0, 0, 1],
    "species_mouse": [51, 0, 0, 0],
    "species_cat": [74, 0, 5, 0],
}


def clean_reaction_actions(value: Any) -> dict[str, list[int]]:
    """Merge user choices over defaults, rejecting malformed action codes."""

    cleaned = default_reaction_actions()
    if not isinstance(value, dict):
        return cleaned
    for key, action in value.items():
        if key in REACTION_BY_KEY and _valid_action(action):
            chosen = [int(part) for part in action]
            # Migrate the original built-in mouse/cat sounds to the new
            # squeak/meow defaults without disturbing any other custom choice.
            if LEGACY_DEFAULTS.get(key) == chosen and cleaned.get(key) != chosen:
                chosen = cleaned[key]
            cleaned[key] = chosen
    return cleaned


def reaction_event(key: str) -> ReactionEvent | None:
    return REACTION_BY_KEY.get(key)
