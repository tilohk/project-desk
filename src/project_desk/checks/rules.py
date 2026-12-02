"""The rules. Each is a small function from a check context to issues, with its own tests.

Thresholds were chosen against my library (77 sets, docs/adr/0009): they should flag real
problems, not rounding (a fader at +0.02 dB) or my normal way of working (tracks switched off
to keep alternatives are only "info").
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from project_desk.als import Device, DeviceKind, Track, TrackKind
from project_desk.checks.issues import Issue, Severity

if TYPE_CHECKING:
    from project_desk.checks.engine import CheckContext

#: The main fader above this is a gain stage problem (0.05 dB of rounding is allowed).
MAIN_MAX_DB = 0.05
#: A track fader above this pushes the mix into the main bus (Ableton's maximum is +6 dB).
TRACK_MAX_DB = 1.0
#: A track fader below this, with clips on it, is practically inaudible.
TRACK_NEARLY_SILENT_DB = -40.0
#: Statuses where a missing limiter on the main track matters.
FINISHING_STATUSES = frozenset({"mixing", "done"})
#: Native devices and plugin names that limit or clip the main output.
NATIVE_LIMITERS = frozenset({"Limiter"})
_PLUGIN_LIMITER = re.compile(r"limit|clip|maxim|pro-l|ozone|\bl[1-3]\b", re.IGNORECASE)

Check = Callable[["CheckContext"], list[Issue]]


@dataclass(frozen=True)
class Rule:
    id: str
    severity: Severity
    title: str
    description: str
    check: Check


RULES: list[Rule] = []


def rule(id: str, severity: Severity, title: str, description: str) -> Callable[[Check], Check]:
    def register(check: Check) -> Check:
        RULES.append(Rule(id, severity, title, description, check))
        return check

    return register


def _quoted(track: Track) -> str:
    return f"'{track.name}'"


def _has_clips(track: Track) -> bool:
    return bool(track.arrangement_clips) or track.session_clip_count > 0


def _all_devices(devices: tuple[Device, ...]) -> Iterator[Device]:
    for device in devices:
        yield device
        yield from _all_devices(device.children)


def _is_limiter(device: Device) -> bool:
    if device.enabled is False:
        return False
    if device.kind is DeviceKind.NATIVE:
        return device.name in NATIVE_LIMITERS
    return bool(_PLUGIN_LIMITER.search(device.name))


@rule(
    "missing_sample",
    Severity.ERROR,
    "Missing samples",
    "A sample used in the set is not on disk, neither at its saved path nor relative to the "
    "project folder. Live will play silence for it.",
)
def missing_sample(ctx: "CheckContext") -> list[Issue]:
    issues = []
    seen: set[str] = set()
    for sample in ctx.snapshot.samples:
        if sample.path in seen:
            continue
        seen.add(sample.path)
        candidates = []
        if sample.path:
            # Older sets can store a path relative to the project instead of an absolute one.
            absolute = PurePosixPath(sample.path).is_absolute()
            candidates.append(sample.path if absolute else str(ctx.project_folder / sample.path))
        if sample.relative_path:
            candidates.append(str(ctx.project_folder / sample.relative_path))
        if any(ctx.file_exists(path) for path in candidates):
            continue
        name = PurePosixPath(sample.path or sample.relative_path or "?").name
        issues.append(
            Issue(
                rule="missing_sample",
                severity=Severity.ERROR,
                message=f"Sample file not found: {name}",
                target=name,
                target_id=sample.path or sample.relative_path,
            )
        )
    return issues


@rule(
    "main_above_0db",
    Severity.WARNING,
    "Main fader above 0 dB",
    "Gain on the main fader comes after every device on the main track, so it can clip the "
    "output even with a limiter in place.",
)
def main_above_0db(ctx: "CheckContext") -> list[Issue]:
    volume = ctx.snapshot.main.volume_db
    if volume is None or volume <= MAIN_MAX_DB:
        return []
    return [
        Issue(
            rule="main_above_0db",
            severity=Severity.WARNING,
            message=f"Main fader is at {volume:+.1f} dB.",
            target="main",
            target_id="main",
            value=volume,
            threshold=0.0,
            unit="dB",
        )
    ]


@rule(
    "no_main_limiter",
    Severity.WARNING,
    "No limiter on the main track",
    "Only checked for projects in mixing or done: nothing on the main track stops the "
    "output from clipping (native Limiter, or a limiter, clipper or maximizer plugin).",
)
def no_main_limiter(ctx: "CheckContext") -> list[Issue]:
    if ctx.status not in FINISHING_STATUSES:
        return []
    if any(_is_limiter(device) for device in _all_devices(ctx.snapshot.main.devices)):
        return []
    return [
        Issue(
            rule="no_main_limiter",
            severity=Severity.WARNING,
            message="No active limiter, clipper or maximizer on the main track.",
            target="main",
            target_id="main",
        )
    ]


@rule(
    "track_gain_high",
    Severity.WARNING,
    "Track fader above +1 dB",
    "A fader above unity raises the level into the next bus; gain is usually better added "
    "before the devices.",
)
def track_gain_high(ctx: "CheckContext") -> list[Issue]:
    return [
        Issue(
            rule="track_gain_high",
            severity=Severity.WARNING,
            message=f"Fader on {_quoted(track)} is at {track.volume_db:+.1f} dB.",
            target=_quoted(track),
            target_id=track.id,
            value=track.volume_db,
            threshold=TRACK_MAX_DB,
            unit="dB",
        )
        for track in ctx.snapshot.tracks
        if track.volume_db is not None and track.volume_db > TRACK_MAX_DB
    ]


@rule(
    "track_nearly_silent",
    Severity.INFO,
    "Track fader nearly down",
    "The track has clips and is switched on, but its fader is below -40 dB.",
)
def track_nearly_silent(ctx: "CheckContext") -> list[Issue]:
    return [
        Issue(
            rule="track_nearly_silent",
            severity=Severity.INFO,
            message=f"Fader on {_quoted(track)} is at {track.volume_db:.1f} dB.",
            target=_quoted(track),
            target_id=track.id,
            value=track.volume_db,
            threshold=TRACK_NEARLY_SILENT_DB,
            unit="dB",
        )
        for track in ctx.snapshot.tracks
        if track.enabled
        and _has_clips(track)
        and track.volume_db is not None
        and track.volume_db < TRACK_NEARLY_SILENT_DB
    ]


@rule(
    "track_off",
    Severity.INFO,
    "Tracks switched off",
    "Tracks with clips whose activator is off. Fine for alternatives you keep around; worth a "
    "look before the final mix.",
)
def track_off(ctx: "CheckContext") -> list[Issue]:
    return [
        Issue(
            rule="track_off",
            severity=Severity.INFO,
            message=f"{_quoted(track)} is switched off.",
            target=_quoted(track),
            target_id=track.id,
        )
        for track in ctx.snapshot.tracks
        if not track.enabled and _has_clips(track)
    ]


@rule(
    "empty_track",
    Severity.INFO,
    "Tracks without clips",
    "Audio or MIDI tracks with no clips in the arrangement or in session view.",
)
def empty_track(ctx: "CheckContext") -> list[Issue]:
    return [
        Issue(
            rule="empty_track",
            severity=Severity.INFO,
            message=f"{_quoted(track)} has no clips.",
            target=_quoted(track),
            target_id=track.id,
        )
        for track in ctx.snapshot.tracks
        if track.kind in (TrackKind.AUDIO, TrackKind.MIDI) and not _has_clips(track)
    ]
