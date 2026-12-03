"""The technical actions a recommendation may name (ADR 0013).

Every action cuts or lowers something, so no recommendation can make another open issue worse.
Each action lists the rules it may fix and the kinds of target it may name; ``plan.py`` only
recommends actions from this table, and a test holds it to it.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

TargetKind = Literal["main", "track", "sample"]


class Action(StrEnum):
    RELINK_SAMPLE = "relink_sample"
    LOWER_MAIN_FADER = "lower_main_fader"
    ADD_MAIN_LIMITER = "add_main_limiter"
    LOWER_LIMITER_CEILING = "lower_limiter_ceiling"
    LOWER_TRACK_FADER = "lower_track_fader"
    EQ_CUT_LOW_MID = "eq_cut_low_mid"
    HIGH_PASS = "high_pass"  # noqa: S105 (an action, not a password)
    EQ_CUT_HIGH_MID = "eq_cut_high_mid"
    REDUCE_SATURATION = "reduce_saturation"
    MONO_LOW_END = "mono_low_end"
    CHECK_POLARITY = "check_polarity"
    REDUCE_STEREO_WIDTH = "reduce_stereo_width"


@dataclass(frozen=True)
class ActionSpec:
    label: str
    rules: frozenset[str]
    targets: frozenset[TargetKind]


TARGET_KINDS: dict[str, TargetKind] = {"main": "main", "track": "track", "sample": "sample"}


def _spec(label: str, rules: str, targets: str) -> ActionSpec:
    kinds = frozenset(TARGET_KINDS[t] for t in targets.split())
    return ActionSpec(label, frozenset(rules.split()), kinds)


ACTIONS: dict[Action, ActionSpec] = {
    Action.RELINK_SAMPLE: _spec("Relink the sample", "missing_sample", "sample"),
    Action.LOWER_MAIN_FADER: _spec(
        "Lower the Main fader", "main_above_0db clipping true_peak", "main"
    ),
    Action.ADD_MAIN_LIMITER: _spec(
        "Add a limiter to Main", "no_main_limiter clipping true_peak", "main"
    ),
    Action.LOWER_LIMITER_CEILING: _spec(
        "Lower the limiter ceiling on Main", "clipping true_peak", "main"
    ),
    Action.LOWER_TRACK_FADER: _spec(
        "Lower the track fader",
        "track_gain_high clipping true_peak low_mid_buildup harshness",
        "track",
    ),
    Action.EQ_CUT_LOW_MID: _spec("Cut 200–500 Hz with an EQ", "low_mid_buildup", "track main"),
    Action.HIGH_PASS: _spec("High-pass the track", "low_mid_buildup low_end_stereo", "track"),
    Action.EQ_CUT_HIGH_MID: _spec("Cut 2–5 kHz with an EQ", "harshness", "track main"),
    Action.REDUCE_SATURATION: _spec("Reduce saturation or distortion", "harshness", "track"),
    Action.MONO_LOW_END: _spec(
        "Make the low end mono below 150 Hz", "low_end_stereo phase", "track main"
    ),
    Action.CHECK_POLARITY: _spec("Check the polarity", "phase low_end_stereo", "track"),
    Action.REDUCE_STEREO_WIDTH: _spec(
        "Reduce stereo width or stereo effects", "phase low_end_stereo", "track"
    ),
}

#: Rules whose issues are information, not problems to fix: no recommendation.
INFO_RULES = frozenset({"loudness", "track_off", "empty_track", "track_nearly_silent"})
