"""Technical fixes for the open problems, written in code (ADR 0013).

Each fix is an action from ``actions.py``, for the problems it fixes, on targets chosen from the
facts in ``facts.py``:

- **Shared causes.** The Main fader above 0 dB comes after any limiter, so lowering it also
  fixes the clipping and true peak of the take. Without a limiter on Main, adding one fixes them
  too. With a limiter and the Main fader at 0 dB or below, its ceiling lets the peaks through.
- **Likely tracks.** Only the main output is measured, so a problem in a band is put on the
  tracks whose role and devices make them the likely source: low mids on pad, keys and vocal
  tracks without an EQ; harshness on tracks with saturation, then on hats; a wide low end on bass
  and kick tracks with stereo effects; phase problems on tracks with stereo effects. Main is the
  target only when no track fits.

Every open problem gets at least one fix. An LLM wrote these recommendations in an earlier
version and did not beat this code (ADR 0013), so there is none.
"""

from collections import defaultdict

from pydantic import BaseModel

from project_desk.recommend.actions import ACTIONS, Action
from project_desk.recommend.facts import Category, FactIssue, FactTrack, RecommendInput, Role

#: Tracks that usually carry the low mids (200–500 Hz) apart from kick and bass.
LOW_MID_ROLES: frozenset[Role] = frozenset({"pad", "keys", "vocal"})
#: Tracks whose low end should be mono.
LOW_END_ROLES: frozenset[Role] = frozenset({"bass", "kick"})
LEVEL_RULES = ("clipping", "true_peak")
_MINUS = chr(0x2212)


class Recommendation(BaseModel):
    """One fix as shown: real names, a label from the action list."""

    action: Action
    label: str
    text: str
    #: The open problems it fixes, by id (``i1``, ``i2``, …).
    issue_ids: list[str]
    #: "Main", track names or sample names; empty when no single target fits.
    targets: list[str]


def _db(value: float, unit: str = "dB") -> str:
    return f"{value:+.1f} {unit}".replace("-", _MINUS)


def _clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def _names(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def _has(track: FactTrack, category: Category) -> bool:
    return any(d.category == category and d.on for d in track.devices)


def _playing(tracks: list[FactTrack]) -> list[FactTrack]:
    """Tracks that make sound themselves: not groups or returns."""
    return [t for t in tracks if t.kind not in ("group", "return")]


def _issue_order(rec: Recommendation) -> int:
    return min(int(i.removeprefix("i")) for i in rec.issue_ids)


class _Plan:
    def __init__(self, data: RecommendInput) -> None:
        self.data = data
        self.facts = data.facts
        self.by_rule: dict[str, list[FactIssue]] = defaultdict(list)
        for issue in self.facts.issues:
            self.by_rule[issue.rule].append(issue)
        self.items: list[Recommendation] = []

    def add(self, action: Action, issues: list[FactIssue], targets: list[str], text: str) -> None:
        self.items.append(
            Recommendation(
                action=action,
                label=ACTIONS[action].label,
                text=text,
                issue_ids=[i.id for i in issues],
                targets=targets,
            )
        )

    def name(self, placeholder: str) -> str:
        return self.data.names.get(placeholder, placeholder)

    def track_names(self, tracks: list[FactTrack]) -> list[str]:
        return [self.name(t.id) for t in tracks]

    def main_has_limiter(self) -> bool:
        main = self.facts.main
        return main is not None and any(d.category == "limiter" and d.on for d in main.devices)

    def build(self) -> list[Recommendation]:
        self.levels()
        self.samples()
        self.low_mids()
        self.harshness()
        self.low_end_stereo()
        self.phase()
        return sorted(self.items, key=_issue_order)

    def samples(self) -> None:
        for issue in self.by_rule["missing_sample"]:
            self.add(
                Action.RELINK_SAMPLE,
                [issue],
                [self.name(issue.target or "")],
                "Relink the sample: File → Manage Files → Locate, or Collect All and Save.",
            )

    def levels(self) -> None:
        peaks = [i for rule in LEVEL_RULES for i in self.by_rule[rule]]
        peaks.sort(key=lambda i: int(i.id.removeprefix("i")))
        what = self._peaks_text(peaks)
        fixed = False
        for issue in self.by_rule["main_above_0db"]:
            amount = f" by {issue.value:.1f} dB" if issue.value is not None else ""
            cause = f" It comes after the limiter, so it causes the {what}." if what else ""
            self.add(
                Action.LOWER_MAIN_FADER,
                [issue, *peaks],
                ["Main"],
                f"Lower the Main fader to 0 dB{amount}; add gain before the limiter instead."
                + cause,
            )
            fixed = True
        for issue in self.by_rule["no_main_limiter"]:
            catches = f"; it catches the {what}" if what else ""
            self.add(
                Action.ADD_MAIN_LIMITER,
                [issue, *peaks],
                ["Main"],
                f"Add a limiter as the last device on Main, ceiling {_db(-1.0)}{catches}.",
            )
            fixed = True
        for issue in self.by_rule["track_gain_high"]:
            # Without the set the track has no placeholder: the issue's own label names it.
            shown = self.data.issues[issue.id].issue.target or "the track"
            target = self.name(issue.target) if issue.target else shown.strip("'")
            now = f" (now {_db(issue.value)})" if issue.value is not None else ""
            self.add(
                Action.LOWER_TRACK_FADER,
                [issue],
                [target],
                f"Lower the fader on {target} to {_db(1.0)} or less{now}; add gain before its "
                "devices if it needs to be louder.",
            )
        if fixed or not peaks:
            return
        if self.main_has_limiter():
            self.add(
                Action.LOWER_LIMITER_CEILING,
                peaks,
                ["Main"],
                f"The Main fader is fine, so the limiter on Main lets the {what} through: set "
                f"its ceiling to {_db(-1.0)} or lower.",
            )
        else:
            self.add(
                Action.LOWER_MAIN_FADER,
                peaks,
                ["Main"],
                f"Lower the level into Main until the {what} is gone, or limit before the output.",
            )

    def _peaks_text(self, peaks: list[FactIssue]) -> str:
        parts = []
        for issue in peaks:
            if issue.rule == "clipping" and issue.value is not None:
                parts.append(f"clipping ({issue.value:.0f} samples)")
            elif issue.rule == "true_peak" and issue.value is not None:
                parts.append(f"true peak of {_db(issue.value, 'dBTP')}")
            else:
                parts.append(issue.rule.replace("_", " "))
        return _names(parts)

    def _band_text(self, issue: FactIssue) -> str:
        band = issue.target or "the band"
        if issue.value is None:
            return band
        return f"{band} is {issue.value:.1f} dB above the references"

    def low_mids(self) -> None:
        for issue in self.by_rule["low_mid_buildup"]:
            band = self._band_text(issue)
            likely = [t for t in _playing(self.facts.tracks) if t.role in LOW_MID_ROLES]
            without_eq = [t for t in likely if not _has(t, "eq")]
            if without_eq:
                names = self.track_names(without_eq)
                text = (
                    f"{band}. {_names(names)} play in that range and have no EQ: cut "
                    "200–500 Hz on them first."
                )
                self.add(Action.EQ_CUT_LOW_MID, [issue], names, text)
            elif likely:
                names = self.track_names(likely)
                text = f"{band}. Cut 200–500 Hz further with the EQ on {_names(names)}."
                self.add(Action.EQ_CUT_LOW_MID, [issue], names, text)
            else:
                text = f"{band}. No track is a likely source: cut 200–500 Hz with an EQ on Main."
                self.add(Action.EQ_CUT_LOW_MID, [issue], ["Main"], text)

    def harshness(self) -> None:
        for issue in self.by_rule["harshness"]:
            band = self._band_text(issue)
            saturated = [t for t in self.facts.tracks if _has(t, "saturation")]
            hats = [t for t in _playing(self.facts.tracks) if t.role == "hats"]
            if saturated:
                names = self.track_names(saturated)
                text = (
                    f"{band}. Saturation and distortion add content there: lower the drive on "
                    f"{_names(names)}, or cut 2–5 kHz after it."
                )
                self.add(Action.REDUCE_SATURATION, [issue], names, text)
            elif hats:
                names = self.track_names(hats)
                text = f"{band}. Cut 2–5 kHz on the hats and cymbals: {_names(names)}."
                self.add(Action.EQ_CUT_HIGH_MID, [issue], names, text)
            else:
                text = f"{band}. No track is a likely source: cut 2–5 kHz with an EQ on Main."
                self.add(Action.EQ_CUT_HIGH_MID, [issue], ["Main"], text)

    def low_end_stereo(self) -> None:
        for issue in self.by_rule["low_end_stereo"]:
            wide = [
                t
                for t in _playing(self.facts.tracks)
                if t.role in LOW_END_ROLES and _has(t, "stereo")
            ]
            if wide:
                names = self.track_names(wide)
                self.add(
                    Action.REDUCE_STEREO_WIDTH,
                    [issue],
                    names,
                    f"{_names(names)} run through stereo effects: remove them or set them to "
                    "mono below 150 Hz.",
                )
            self.add(
                Action.MONO_LOW_END,
                [issue],
                ["Main"],
                "Make everything below 150 Hz mono with Utility's Bass Mono on Main.",
            )

    def phase(self) -> None:
        for issue in self.by_rule["phase"]:
            where = ""
            if issue.ranges:
                start, end = issue.ranges[0]
                where = f" around {_clock(start)}–{_clock(end)}"
            wide = [t for t in _playing(self.facts.tracks) if _has(t, "stereo")]
            if wide:
                names = self.track_names(wide)
                self.add(
                    Action.REDUCE_STEREO_WIDTH,
                    [issue],
                    names,
                    f"The left and right channels cancel{where}. {_names(names)} run through "
                    "stereo effects: reduce their width, then check their polarity.",
                )
            else:
                self.add(
                    Action.CHECK_POLARITY,
                    [issue],
                    [],
                    f"Check polarity and stereo effects on the tracks playing{where}.",
                )


def recommendations(data: RecommendInput) -> list[Recommendation]:
    """The fixes for every open problem, in the order of the problems."""
    return _Plan(data).build()
