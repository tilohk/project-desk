"""Structural diff between two snapshots of the same Live Set (docs/adr/0006)."""

import re
from collections import Counter
from collections.abc import Iterable
from enum import StrEnum
from pathlib import PurePosixPath

from pydantic import BaseModel, ConfigDict

from project_desk.als import Device, DeviceKind, LiveSetSnapshot, Track
from project_desk.als.device_names import display_name

#: Fader moves smaller than this are not reported (automation-free nudges are noise).
VOLUME_THRESHOLD_DB = 0.5
MAIN = "Main"
#: Ableton prefixes auto-named tracks with their position ("22-Around The Corner Kit") and
#: renumbers them when tracks before them are added or deleted.
_AUTO_NUMBER = re.compile(r"^\d+-(?P<rest>.+)$")
_PITCH_CLASSES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")

FactValue = str | int | float | bool | None | list[str]


class ChangeKind(StrEnum):
    TEMPO_CHANGED = "tempo_changed"
    TIME_SIGNATURE_CHANGED = "time_signature_changed"
    SCALE_CHANGED = "scale_changed"
    TRACK_ADDED = "track_added"
    TRACK_REMOVED = "track_removed"
    TRACK_RENAMED = "track_renamed"
    TRACK_ENABLED = "track_enabled"
    TRACK_DISABLED = "track_disabled"
    TRACK_FROZEN = "track_frozen"
    TRACK_UNFROZEN = "track_unfrozen"
    TRACK_VOLUME_CHANGED = "track_volume_changed"
    TRACK_REGROUPED = "track_regrouped"
    DEVICE_ADDED = "device_added"
    DEVICE_REMOVED = "device_removed"
    DEVICE_ENABLED = "device_enabled"
    DEVICE_DISABLED = "device_disabled"
    ARRANGEMENT_CLIPS_CHANGED = "arrangement_clips_changed"
    SESSION_CLIPS_CHANGED = "session_clips_changed"
    ARRANGEMENT_LENGTH_CHANGED = "arrangement_length_changed"
    MAIN_VOLUME_CHANGED = "main_volume_changed"
    SAMPLES_ADDED = "samples_added"
    SAMPLES_REMOVED = "samples_removed"
    LOCATOR_ADDED = "locator_added"
    LOCATOR_REMOVED = "locator_removed"


class Change(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    kind: ChangeKind
    #: Name of the affected track ("Main" for the main track), if any.
    track: str | None = None
    facts: dict[str, FactValue] = {}


def diff_snapshots(old: LiveSetSnapshot, new: LiveSetSnapshot) -> list[Change]:
    """All structural changes from ``old`` to ``new``, in a stable, readable order."""
    builder = _Builder()
    _set_level(builder, old, new)
    _tracks(builder, old, new)
    _main(builder, old, new)
    _samples(builder, old, new)
    _locators(builder, old, new)
    return builder.changes


class _Builder:
    def __init__(self) -> None:
        self.changes: list[Change] = []

    def add(self, kind: ChangeKind, track: str | None = None, /, **facts: FactValue) -> None:
        self.changes.append(
            Change(id=f"c{len(self.changes) + 1}", kind=kind, track=track, facts=facts)
        )


def _scale(snapshot: LiveSetSnapshot) -> str | None:
    if snapshot.scale_root is None:
        return None
    root = _PITCH_CLASSES[snapshot.scale_root]
    if snapshot.scale_name is not None:
        return f"{root} {snapshot.scale_name}"
    if snapshot.scale_index is not None:
        return f"{root} (scale {snapshot.scale_index})"
    return root


def _signature(snapshot: LiveSetSnapshot) -> str | None:
    sig = snapshot.time_signature
    return None if sig is None else f"{sig.numerator}/{sig.denominator}"


def _set_level(builder: _Builder, old: LiveSetSnapshot, new: LiveSetSnapshot) -> None:
    if old.tempo_bpm != new.tempo_bpm:
        builder.add(ChangeKind.TEMPO_CHANGED, from_bpm=old.tempo_bpm, to_bpm=new.tempo_bpm)
    if _signature(old) != _signature(new):
        builder.add(
            ChangeKind.TIME_SIGNATURE_CHANGED, **{"from": _signature(old)}, to=_signature(new)
        )
    if _scale(old) != _scale(new):
        builder.add(ChangeKind.SCALE_CHANGED, **{"from": _scale(old)}, to=_scale(new))
    if old.arrangement_end_beats != new.arrangement_end_beats:
        builder.add(
            ChangeKind.ARRANGEMENT_LENGTH_CHANGED,
            from_beats=old.arrangement_end_beats,
            to_beats=new.arrangement_end_beats,
        )


def _tracks(builder: _Builder, old: LiveSetSnapshot, new: LiveSetSnapshot) -> None:
    old_tracks = {track.id: track for track in old.tracks}
    new_tracks = {track.id: track for track in new.tracks}
    old_names = {track.id: track.name for track in old.tracks}
    new_names = {track.id: track.name for track in new.tracks}

    for track in old.tracks:
        if track.id not in new_tracks:
            builder.add(ChangeKind.TRACK_REMOVED, track.name, track_kind=track.kind.value)
    for track in new.tracks:
        before = old_tracks.get(track.id)
        if before is None:
            builder.add(
                ChangeKind.TRACK_ADDED,
                track.name,
                track_kind=track.kind.value,
                devices=[device.name for device in _flatten(track.devices)],
            )
            continue
        _track(builder, before, track, old_names, new_names)


def _track(
    builder: _Builder,
    old: Track,
    new: Track,
    old_names: dict[str, str],
    new_names: dict[str, str],
) -> None:
    name = new.name
    if old.name != new.name and not _only_renumbered(old.name, new.name):
        builder.add(ChangeKind.TRACK_RENAMED, name, **{"from": old.name}, to=new.name)
    if old.enabled != new.enabled:
        builder.add(ChangeKind.TRACK_ENABLED if new.enabled else ChangeKind.TRACK_DISABLED, name)
    if old.frozen != new.frozen:
        builder.add(ChangeKind.TRACK_FROZEN if new.frozen else ChangeKind.TRACK_UNFROZEN, name)
    if _volume_changed(old.volume_db, new.volume_db):
        builder.add(
            ChangeKind.TRACK_VOLUME_CHANGED, name, from_db=old.volume_db, to_db=new.volume_db
        )
    old_group = None if old.group_id is None else old_names.get(old.group_id, old.group_id)
    new_group = None if new.group_id is None else new_names.get(new.group_id, new.group_id)
    if old_group != new_group:
        builder.add(ChangeKind.TRACK_REGROUPED, name, from_group=old_group, to_group=new_group)
    _devices(builder, name, old.devices, new.devices)
    _clips(builder, old, new)


def _only_renumbered(old: str, new: str) -> bool:
    """True when only Ableton's automatic number prefix changed, e.g. "22-Kit" -> "17-Kit"."""
    before, after = _AUTO_NUMBER.match(old), _AUTO_NUMBER.match(new)
    return before is not None and after is not None and before["rest"] == after["rest"]


def _volume_changed(old: float | None, new: float | None) -> bool:
    if old is None or new is None:
        return old != new
    return abs(old - new) >= VOLUME_THRESHOLD_DB


def _flatten(devices: Iterable[Device]) -> list[Device]:
    """Devices including those inside racks, with Ableton's display names."""
    flat: list[Device] = []
    for device in devices:
        name = device.name
        if device.kind in (DeviceKind.NATIVE, DeviceKind.RACK):
            name = display_name(name)
        flat.append(device.model_copy(update={"name": name}))
        flat.extend(_flatten(device.children))
    return flat


def _devices(builder: _Builder, track: str, old: Iterable[Device], new: Iterable[Device]) -> None:
    old_flat, new_flat = _flatten(old), _flatten(new)
    old_count = Counter(device.name for device in old_flat)
    new_count = Counter(device.name for device in new_flat)
    kinds = {device.name: device.kind.value for device in [*old_flat, *new_flat]}
    for name in sorted(new_count - old_count):
        count = (new_count - old_count)[name]
        builder.add(
            ChangeKind.DEVICE_ADDED, track, device=name, device_kind=kinds[name], count=count
        )
    for name in sorted(old_count - new_count):
        count = (old_count - new_count)[name]
        builder.add(
            ChangeKind.DEVICE_REMOVED, track, device=name, device_kind=kinds[name], count=count
        )
    # On/off changes for devices present the same number of times before and after.
    for name in sorted(set(old_count) & set(new_count)):
        if old_count[name] != new_count[name]:
            continue
        before = [d.enabled for d in old_flat if d.name == name]
        after = [d.enabled for d in new_flat if d.name == name]
        for was, now in zip(before, after, strict=True):
            if was is not None and now is not None and was != now:
                kind = ChangeKind.DEVICE_ENABLED if now else ChangeKind.DEVICE_DISABLED
                builder.add(kind, track, device=name)


def _clips(builder: _Builder, old: Track, new: Track) -> None:
    def key(track: Track) -> Counter[tuple[str, float, float]]:
        return Counter((c.name, c.start_beats, c.end_beats) for c in track.arrangement_clips)

    before, after = key(old), key(new)
    added = sum((after - before).values())
    removed = sum((before - after).values())
    if added or removed:
        builder.add(ChangeKind.ARRANGEMENT_CLIPS_CHANGED, new.name, added=added, removed=removed)
    if old.session_clip_count != new.session_clip_count:
        builder.add(
            ChangeKind.SESSION_CLIPS_CHANGED,
            new.name,
            **{"from": old.session_clip_count},
            to=new.session_clip_count,
        )


def _main(builder: _Builder, old: LiveSetSnapshot, new: LiveSetSnapshot) -> None:
    if _volume_changed(old.main.volume_db, new.main.volume_db):
        builder.add(
            ChangeKind.MAIN_VOLUME_CHANGED,
            MAIN,
            from_db=old.main.volume_db,
            to_db=new.main.volume_db,
        )
    _devices(builder, MAIN, old.main.devices, new.main.devices)


def _samples(builder: _Builder, old: LiveSetSnapshot, new: LiveSetSnapshot) -> None:
    before = {sample.path for sample in old.samples}
    after = {sample.path for sample in new.samples}
    for kind, paths in (
        (ChangeKind.SAMPLES_ADDED, sorted(after - before)),
        (ChangeKind.SAMPLES_REMOVED, sorted(before - after)),
    ):
        if paths:
            names = [PurePosixPath(path).name for path in paths]
            builder.add(kind, count=len(paths), names=names[:5])


def _locators(builder: _Builder, old: LiveSetSnapshot, new: LiveSetSnapshot) -> None:
    before = Counter((loc.name, loc.time_beats) for loc in old.locators)
    after = Counter((loc.name, loc.time_beats) for loc in new.locators)
    for (name, time), _ in sorted((after - before).items()):
        builder.add(ChangeKind.LOCATOR_ADDED, name=name, time_beats=time)
    for (name, time), _ in sorted((before - after).items()):
        builder.add(ChangeKind.LOCATOR_REMOVED, name=name, time_beats=time)
