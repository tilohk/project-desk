"""The facts a recommendation is made from: issues, the take and the set (ADR 0013).

Tracks get a **role** that code derives from the name and instruments, and devices a
**category** (Ableton's own devices from a fixed list, plugins and Max for Live devices from
their names). ``plan.py`` picks targets by role and category, never by reading names.

Tracks and samples are placeholders (``{t1}``, ``{s1}``) with the real names kept beside them,
so the facts hold no untrusted text. They were built that way for the model (ADR 0007), which
was removed; the names are put back only when a fix is shown.
"""

import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict

from project_desk.als import Device, DeviceKind, LiveSetSnapshot, Track, TrackKind
from project_desk.als.device_names import display_name
from project_desk.analysis.models import AudioMeasurements
from project_desk.analysis.rules import AUDIO_RULES
from project_desk.checks import RULES, Severity
from project_desk.recommend.actions import INFO_RULES
from project_desk.review import OpenIssue, Source

PLACEHOLDER = re.compile(r"\{[ts]\d+\}")
RULE_TITLES = {r.id: r.title for r in RULES} | {r.id: r.title for r in AUDIO_RULES}
#: Limits on what is described of a set.
MAX_TRACKS = 48
MAX_DEVICES_PER_TRACK = 12
MAX_RANGES = 3

Role = Literal[
    "kick",
    "snare",
    "hats",
    "percussion",
    "drums",
    "bass",
    "pad",
    "lead",
    "keys",
    "vocal",
    "fx",
    "group",
    "return",
    "other",
]
Category = Literal[
    "eq",
    "filter",
    "compressor",
    "limiter",
    "saturation",
    "reverb",
    "delay",
    "stereo",
    "utility",
    "instrument",
    "drum_rack",
    "rack",
    "midi_effect",
    "plugin",
    "other",
]

#: Name keywords per role, checked in this order (so "bass drum" is a kick, "sub bass" a bass).
_ROLE_WORDS: list[tuple[Role, str]] = [
    ("kick", r"kick|kik|bd|bassdrum|bass drum"),
    ("snare", r"snare|sn|clap|rim"),
    ("hats", r"hat|hats|hh|hihat|hi-hat|cymbal|ride|crash|shaker|tamb"),
    ("percussion", r"perc|percussion|tom|toms|conga|bongo|clave|cowbell|wood"),
    ("drums", r"drum|drums|beat|break|breaks|loop|top|tops|groove"),
    ("bass", r"bass|sub|808|reese"),
    ("vocal", r"vox|vocal|vocals|voice|choir|acapella|vx"),
    ("pad", r"pad|pads|drone|atmo|atmos|ambient|ambience|texture|strings|string"),
    ("keys", r"piano|keys|rhodes|organ|bell|bells|chord|chords|ep"),
    ("lead", r"lead|synth|arp|pluck|melody|seq|hook|stab"),
    ("fx", r"fx|sfx|riser|sweep|impact|noise|downlifter|uplifter|whoosh|foley|birds|rain"),
]
_ROLE_PATTERNS = [
    (role, re.compile(rf"(?<![a-z])(?:{words})(?![a-z])")) for role, words in _ROLE_WORDS
]
#: Drum devices that tell the role when the name doesn't (Max for Live names).
_INSTRUMENT_ROLES: list[tuple[Role, re.Pattern[str]]] = [
    ("kick", re.compile(r"^ds kick", re.IGNORECASE)),
    ("snare", re.compile(r"^ds (snare|clap)", re.IGNORECASE)),
    ("hats", re.compile(r"^ds (hh|cymbal)", re.IGNORECASE)),
    ("percussion", re.compile(r"^ds ", re.IGNORECASE)),
]

#: Ableton's own devices, by category.
NATIVE_CATEGORIES: dict[str, Category] = {
    **dict.fromkeys(["Eq8", "ChannelEq", "FilterEQ3"], "eq"),
    **dict.fromkeys(["AutoFilter", "AutoFilter2", "Spectral"], "filter"),
    **dict.fromkeys(["Compressor2", "GlueCompressor", "MultibandDynamics", "Gate"], "compressor"),
    "Limiter": "limiter",
    **dict.fromkeys(
        [
            "Saturator",
            "Overdrive",
            "Pedal",
            "Tube",
            "Erosion",
            "Erosion2",
            "Redux",
            "Redux2",
            "Roar",
            "Amp",
            "Cabinet",
            "DrumBuss",
            "Vinyl",
        ],
        "saturation",
    ),
    **dict.fromkeys(["Reverb", "Hybrid", "Corpus", "Resonator"], "reverb"),
    **dict.fromkeys(
        ["Delay", "Echo", "FilterDelay", "GrainDelay", "PingPongDelay", "SimpleDelay"], "delay"
    ),
    **dict.fromkeys(["Chorus2", "PhaserNew", "AutoPan", "Shifter"], "stereo"),
    **dict.fromkeys(["StereoGain", "SpectrumAnalyzer", "Tuner"], "utility"),
    **dict.fromkeys(
        [
            "Operator",
            "InstrumentVector",
            "UltraAnalog",
            "Collision",
            "LoungeLizard",
            "StringStudio",
            "OriginalSimpler",
            "MultiSampler",
            "DrumCell",
            "InstrumentMeld",
            "Drift",
            "InstrumentImpulse",
            "Impulse",
        ],
        "instrument",
    ),
    "DrumGroupDevice": "drum_rack",
    **dict.fromkeys(["AudioEffectGroupDevice", "InstrumentGroupDevice"], "rack"),
    "MidiEffectGroupDevice": "midi_effect",
}
#: Categories of plugins and Max for Live devices, from their (untrusted) names.
_PLUGIN_CATEGORIES: list[tuple[Category, re.Pattern[str]]] = [
    ("limiter", re.compile(r"limit|maxim|pro-l|\bl[1-3]\b|clipper", re.IGNORECASE)),
    ("eq", re.compile(r"\beq|pro-q|equali", re.IGNORECASE)),
    ("compressor", re.compile(r"comp|pro-c|glue|1176|la-?2a|dynamic", re.IGNORECASE)),
    ("reverb", re.compile(r"reverb|verb|room|hall|plate|supermassive|shimmer", re.IGNORECASE)),
    ("delay", re.compile(r"delay|echo", re.IGNORECASE)),
    ("saturation", re.compile(r"satur|distort|drive|decapitator|trash|tape|tube|crush", re.I)),
    ("stereo", re.compile(r"wide|width|stereo|imager|chorus|doubler", re.IGNORECASE)),
    ("filter", re.compile(r"filter", re.IGNORECASE)),
]


class FactDevice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Ableton's device name, or ``None`` for plugins and Max for Live devices.
    name: str | None
    category: Category
    on: bool


class FactTrack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: str
    role: Role
    group: str | None
    volume_db: float | None
    devices: list[FactDevice]


class FactMain(BaseModel):
    model_config = ConfigDict(extra="forbid")

    volume_db: float | None
    devices: list[FactDevice]


class FactIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    source: Source
    rule: str
    title: str
    severity: Severity
    #: ``main``, a track or sample placeholder, or a label written in code (a frequency band).
    target: str | None
    value: float | None
    threshold: float | None
    unit: str | None
    ranges: list[tuple[float, float]] = []
    #: Set when the issue was accepted before and is now clearly worse.
    accepted_value: float | None = None


class FactTake(BaseModel):
    model_config = ConfigDict(extra="forbid")

    integrated_lufs: float | None
    true_peak_dbtp: float | None
    clipped_samples: int


class RecommendFacts(BaseModel):
    """Everything a recommendation is made from."""

    model_config = ConfigDict(extra="forbid")

    status: str
    issues: list[FactIssue]
    take: FactTake | None
    main: FactMain | None
    tracks: list[FactTrack]


@dataclass
class RecommendInput:
    facts: RecommendFacts
    #: Issue id -> the issue, in report order.
    issues: dict[str, OpenIssue]
    #: Placeholder -> real name (tracks and samples).
    names: dict[str, str] = field(default_factory=dict)
    #: Track id in the set -> placeholder.
    track_placeholders: dict[str, str] = field(default_factory=dict)

    def unmask(self, text: str) -> str:
        return PLACEHOLDER.sub(lambda m: self.names.get(m.group(0), m.group(0)), text)


def track_role(track: Track) -> Role:
    """The role of a track, from its name and then its instruments."""
    if track.kind is TrackKind.RETURN:
        return "return"
    name = track.name.lower().replace("_", " ")
    for role, pattern in _ROLE_PATTERNS:
        if pattern.search(name):
            return role
    for device in _flat(track.devices):
        if device.kind is DeviceKind.NATIVE and device.name == "DrumGroupDevice":
            return "drums"
        for role, instrument in _INSTRUMENT_ROLES:
            if instrument.search(device.name):
                return role
    return "group" if track.kind is TrackKind.GROUP else "other"


def _flat(devices: tuple[Device, ...]) -> list[Device]:
    out: list[Device] = []
    for device in devices:
        out.append(device)
        out.extend(_flat(device.children))
    return out


def device_category(device: Device, *, first_on_midi: bool = False) -> Category:
    if device.kind is DeviceKind.NATIVE:
        if device.name.startswith("Midi") and device.name != "MidiEffectGroupDevice":
            return "midi_effect"
        return NATIVE_CATEGORIES.get(device.name, "other")
    if device.kind is DeviceKind.RACK:
        return "rack"
    for category, pattern in _PLUGIN_CATEGORIES:
        if pattern.search(device.name):
            return category
    # The first device on a MIDI track that isn't a MIDI effect plays the notes.
    return "instrument" if first_on_midi else "plugin"


def fact_devices(devices: tuple[Device, ...], *, midi: bool = False) -> list[FactDevice]:
    out: list[FactDevice] = []
    instrument_found = not midi
    for device in _flat(devices)[:MAX_DEVICES_PER_TRACK]:
        category = device_category(device, first_on_midi=not instrument_found)
        if category not in ("midi_effect", "rack"):
            instrument_found = True
        native = device.kind is DeviceKind.NATIVE and device.name in NATIVE_CATEGORIES
        out.append(
            FactDevice(
                name=display_name(device.name) if native else None,
                category=category,
                on=device.enabled is not False,
            )
        )
    return out


def _has_clips(track: Track) -> bool:
    return bool(track.arrangement_clips) or track.session_clip_count > 0


def _sent(track: Track) -> bool:
    """Tracks that can make sound: switched on, and with clips (or a group or return)."""
    if not track.enabled:
        return False
    return track.kind in (TrackKind.GROUP, TrackKind.RETURN) or _has_clips(track)


def _rounded(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


def build_input(
    open_issues: list[OpenIssue],
    *,
    status: str,
    snapshot: LiveSetSnapshot | None,
    take: AudioMeasurements | None,
) -> RecommendInput:
    """Number the open problems (not information) and describe the set without names."""
    names: dict[str, str] = {}
    tracks: dict[str, str] = {}

    def track_token(track: Track) -> str:
        if track.id not in tracks:
            token = f"{{t{len(tracks) + 1}}}"
            tracks[track.id] = token
            names[token] = track.name
        return tracks[track.id]

    samples: dict[str, str] = {}

    def sample_token(path: str, shown: str) -> str:
        if path not in samples:
            token = f"{{s{len(samples) + 1}}}"
            samples[path] = token
            names[token] = shown
        return samples[path]

    by_track_id = {t.id: t for t in snapshot.tracks} if snapshot else {}
    # Issue targets first, so their tracks get the low numbers.
    issues: dict[str, OpenIssue] = {}
    fact_issues: list[FactIssue] = []
    problems = [o for o in open_issues if o.issue.rule not in INFO_RULES]
    for index, item in enumerate(problems, start=1):
        issue = item.issue
        issue_id = f"i{index}"
        issues[issue_id] = item
        target: str | None = issue.target
        if issue.target_id == "main":
            target = "main"
        elif issue.rule == "missing_sample":
            target = sample_token(issue.target_id or "", issue.target or "")
        elif item.source == "set" and issue.target_id in by_track_id:
            target = track_token(by_track_id[issue.target_id])
        elif item.source == "set":
            target = None
        fact_issues.append(
            FactIssue(
                id=issue_id,
                source=item.source,
                rule=issue.rule,
                title=RULE_TITLES.get(issue.rule, issue.rule),
                severity=issue.severity,
                target=target,
                value=_rounded(issue.value),
                threshold=_rounded(issue.threshold),
                unit=issue.unit,
                ranges=[(round(r.start_s, 1), round(r.end_s, 1)) for r in issue.time_ranges][
                    :MAX_RANGES
                ],
                accepted_value=None if item.came_back is None else item.came_back.accepted_value,
            )
        )

    fact_tracks: list[FactTrack] = []
    main: FactMain | None = None
    if snapshot is not None:
        # Tracks an issue is about come first, whatever their state, then the ones that play.
        named = [t for t in snapshot.tracks if t.id in tracks]
        playing = [t for t in snapshot.tracks if _sent(t) and t.id not in tracks]
        for track in sorted([*named, *playing][:MAX_TRACKS], key=snapshot.tracks.index):
            group = by_track_id.get(track.group_id or "")
            fact_tracks.append(
                FactTrack(
                    id=track_token(track),
                    kind=track.kind.value,
                    role=track_role(track),
                    group=None if group is None else track_token(group),
                    volume_db=_rounded(track.volume_db, 1),
                    devices=fact_devices(track.devices, midi=track.kind is TrackKind.MIDI),
                )
            )
        main = FactMain(
            volume_db=_rounded(snapshot.main.volume_db, 1),
            devices=fact_devices(snapshot.main.devices),
        )
    fact_take = (
        None
        if take is None
        else FactTake(
            integrated_lufs=_rounded(take.integrated_lufs, 1),
            true_peak_dbtp=_rounded(take.true_peak_dbtp, 1),
            clipped_samples=take.clipped_samples,
        )
    )
    return RecommendInput(
        facts=RecommendFacts(
            status=status, issues=fact_issues, take=fact_take, main=main, tracks=fact_tracks
        ),
        issues=issues,
        names=names,
        track_placeholders=tracks,
    )
