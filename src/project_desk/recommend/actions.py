"""The technical actions a recommendation may name, and the baseline written in code (ADR 0013).

Every action cuts or lowers something, so no recommendation can make another open issue worse.
Each action lists the rules it may fix and the kinds of target it may name; the model's answer is
checked against this table, and the baseline uses one fixed action per rule.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from project_desk.checks import Issue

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


@dataclass(frozen=True)
class Fix:
    """A recommendation written in code: one action for one issue."""

    action: Action
    #: "main", or the issue's own target (a track or a sample).
    target_kind: TargetKind
    text: str


def _clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def _db(value: float) -> str:
    return f"{value:+.1f} dB".replace("-", "−")


def baseline(issue: Issue) -> Fix | None:
    """The fixed fix for an issue's rule, or ``None`` for information and unknown rules."""
    rule, value = issue.rule, issue.value
    match rule:
        case "missing_sample":
            return Fix(
                Action.RELINK_SAMPLE,
                "sample",
                "Relink the sample: File → Manage Files → Locate, or Collect All and Save.",
            )
        case "main_above_0db":
            amount = f" by {value:.1f} dB" if value is not None else ""
            return Fix(
                Action.LOWER_MAIN_FADER,
                "main",
                f"Lower the Main fader to 0 dB{amount}; add gain before the limiter instead.",
            )
        case "no_main_limiter":
            return Fix(
                Action.ADD_MAIN_LIMITER,
                "main",
                "Add a limiter as the last device on Main, ceiling −1.0 dB.",
            )
        case "track_gain_high":
            target = issue.target or "the track"
            now = f" (now {_db(value)})" if value is not None else ""
            return Fix(
                Action.LOWER_TRACK_FADER,
                "track",
                f"Lower the fader on {target} to +1.0 dB or less{now}; "
                "add gain before its devices if it needs to be louder.",
            )
        case "clipping":
            return Fix(
                Action.LOWER_MAIN_FADER,
                "main",
                "Lower the level into Main until no samples reach 0 dBFS, or limit before the "
                "output.",
            )
        case "true_peak":
            now = f" (now {value:+.1f} dBTP)".replace("-", "−") if value is not None else ""
            return Fix(
                Action.LOWER_LIMITER_CEILING,
                "main",
                f"Set the limiter ceiling on Main to −1.0 dBTP or lower{now}.",
            )
        case "low_mid_buildup":
            return Fix(
                Action.EQ_CUT_LOW_MID,
                "main",
                "Find the tracks with the most energy at 200–500 Hz and cut there with an EQ.",
            )
        case "harshness":
            return Fix(
                Action.EQ_CUT_HIGH_MID,
                "main",
                "Find the tracks with the most energy at 2–5 kHz and cut there with an EQ.",
            )
        case "low_end_stereo":
            return Fix(
                Action.MONO_LOW_END,
                "main",
                "Make the low end mono below 150 Hz, e.g. Utility's Bass Mono on Main or on "
                "the bass tracks.",
            )
        case "phase":
            where = ""
            if issue.time_ranges:
                first = issue.time_ranges[0]
                where = f" around {_clock(first.start_s)}–{_clock(first.end_s)}"
            return Fix(
                Action.CHECK_POLARITY,
                "track",
                f"Check polarity and stereo effects on the tracks playing{where}.",
            )
    return None
