"""Deterministic one-sentence-per-change summaries. Always available; the LLM fallback."""

from project_desk.changes.diff import Change, ChangeKind, FactValue


def _num(value: FactValue) -> str:
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def _db(value: FactValue) -> str:
    if value is None:
        return "-inf dB"
    assert isinstance(value, int | float)  # noqa: S101 (volume facts are numbers or None)
    return f"{value:+.1f} dB" if value else "0 dB"


def _plural(count: FactValue, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def sentence(change: Change) -> str:
    f = change.facts
    track = change.track or ""
    kind = change.kind
    if kind is ChangeKind.TEMPO_CHANGED:
        return f"Tempo changed from {_num(f['from_bpm'])} to {_num(f['to_bpm'])} BPM."
    if kind is ChangeKind.TIME_SIGNATURE_CHANGED:
        return f"Time signature changed from {f['from']} to {f['to']}."
    if kind is ChangeKind.SCALE_CHANGED:
        return f"Key changed from {f['from'] or 'none'} to {f['to'] or 'none'}."
    if kind is ChangeKind.ARRANGEMENT_LENGTH_CHANGED:
        return (
            f"Arrangement length changed from {_num(f['from_beats'])} "
            f"to {_num(f['to_beats'])} beats."
        )
    if kind is ChangeKind.TRACK_ADDED:
        return f"Added {f['track_kind']} track '{track}'."
    if kind is ChangeKind.TRACK_REMOVED:
        return f"Removed {f['track_kind']} track '{track}'."
    if kind is ChangeKind.TRACK_RENAMED:
        return f"Renamed track '{f['from']}' to '{f['to']}'."
    if kind is ChangeKind.TRACK_ENABLED:
        return f"Turned track '{track}' on."
    if kind is ChangeKind.TRACK_DISABLED:
        return f"Turned track '{track}' off."
    if kind is ChangeKind.TRACK_FROZEN:
        return f"Froze track '{track}'."
    if kind is ChangeKind.TRACK_UNFROZEN:
        return f"Unfroze track '{track}'."
    if kind is ChangeKind.TRACK_VOLUME_CHANGED:
        return f"Fader on '{track}' moved from {_db(f['from_db'])} to {_db(f['to_db'])}."
    if kind is ChangeKind.MAIN_VOLUME_CHANGED:
        return f"Main fader moved from {_db(f['from_db'])} to {_db(f['to_db'])}."
    if kind is ChangeKind.TRACK_REGROUPED:
        before = f"group '{f['from_group']}'" if f["from_group"] else "the top level"
        after = f"group '{f['to_group']}'" if f["to_group"] else "the top level"
        return f"Moved track '{track}' from {before} to {after}."
    if kind is ChangeKind.DEVICE_ADDED:
        times = f" ({f['count']}x)" if f["count"] != 1 else ""
        return f"Added {f['device']}{times} on '{track}'."
    if kind is ChangeKind.DEVICE_REMOVED:
        times = f" ({f['count']}x)" if f["count"] != 1 else ""
        return f"Removed {f['device']}{times} from '{track}'."
    if kind is ChangeKind.DEVICE_ENABLED:
        return f"Turned {f['device']} on '{track}' on."
    if kind is ChangeKind.DEVICE_DISABLED:
        return f"Turned {f['device']} on '{track}' off."
    if kind is ChangeKind.ARRANGEMENT_CLIPS_CHANGED:
        parts = []
        if f["added"]:
            parts.append(f"{_plural(f['added'], 'clip')} added")
        if f["removed"]:
            parts.append(f"{_plural(f['removed'], 'clip')} removed")
        return f"Arrangement on '{track}': {', '.join(parts)}."
    if kind is ChangeKind.SESSION_CLIPS_CHANGED:
        return f"Session clips on '{track}' went from {f['from']} to {f['to']}."
    if kind is ChangeKind.SAMPLES_ADDED:
        return f"{_plural(f['count'], 'sample')} added."
    if kind is ChangeKind.SAMPLES_REMOVED:
        return f"{_plural(f['count'], 'sample')} removed."
    if kind is ChangeKind.LOCATOR_ADDED:
        return f"Added locator '{f['name']}' at beat {_num(f['time_beats'])}."
    return f"Removed locator '{f['name']}' at beat {_num(f['time_beats'])}."


def template_summary(changes: list[Change]) -> list[str]:
    """One sentence per change; an empty diff says so."""
    if not changes:
        return ["No structural changes (only things the parser does not read, e.g. automation)."]
    return [sentence(change) for change in changes]
