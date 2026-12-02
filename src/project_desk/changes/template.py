"""Deterministic summaries: one sentence per kind of change. Always available; used for small
and large diffs and as the LLM fallback."""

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


def _int(value: FactValue) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _quoted(changes: list[Change]) -> str:
    """Track names, with tracks that share a name merged ("'Violin' (6 tracks)")."""
    counts: dict[str, int] = {}
    for change in changes:
        counts[change.track or ""] = counts.get(change.track or "", 0) + 1
    return _join([f"'{name}'" + (f" ({n} tracks)" if n > 1 else "") for name, n in counts.items()])


def _by(changes: list[Change], key: str | None) -> dict[str, list[Change]]:
    """Changes split by a fact (or by track when ``key`` is None), in order of appearance."""
    groups: dict[str, list[Change]] = {}
    for change in changes:
        value = change.track if key is None else change.facts.get(key)
        groups.setdefault(str(value or ""), []).append(change)
    return groups


def _by_move(changes: list[Change]) -> dict[tuple[str, str], list[Change]]:
    groups: dict[tuple[str, str], list[Change]] = {}
    for change in changes:
        key = (str(change.facts["from_group"] or ""), str(change.facts["to_group"] or ""))
        groups.setdefault(key, []).append(change)
    return groups


def _tracks(verb: str, changes: list[Change]) -> str:
    parts = [
        f"{_plural(len(group), f'{kind} track')}: {_quoted(group)}"
        for kind, group in _by(changes, "track_kind").items()
    ]
    return f"{verb} {'; '.join(parts)}."


def _devices(verb: str, preposition: str, changes: list[Change]) -> str:
    total = sum(_int(change.facts["count"]) for change in changes)
    parts = []
    for track, group in _by(changes, None).items():
        names = [
            f"{c.facts['device']}" + (f" ({c.facts['count']}x)" if c.facts["count"] != 1 else "")
            for c in group
        ]
        parts.append(f"{preposition} '{track}' {_join(names)}")
    return f"{verb} {_plural(total, 'device')}: {'; '.join(parts)}."


def _clips(changes: list[Change]) -> str:
    added = sum(_int(c.facts["added"]) for c in changes)
    removed = sum(_int(c.facts["removed"]) for c in changes)
    totals = [f"{n} {word}" for n, word in ((added, "added"), (removed, "removed")) if n]
    parts = []
    for track, group in _by(changes, None).items():
        sums = {word: sum(_int(c.facts[word]) for c in group) for word in ("added", "removed")}
        counts = [f"{n} {word}" for word, n in sums.items() if n]
        shared = f" ({len(group)} tracks)" if len(group) > 1 else ""
        parts.append(f"'{track}'{shared} {' and '.join(counts)}")
    return (
        f"Arrangement clips on {len(changes)} tracks, {' and '.join(totals)}: {', '.join(parts)}."
    )


def _group_sentence(kind: ChangeKind, changes: list[Change]) -> str:
    """One sentence for several changes of the same kind, listing every one of them."""
    n = len(changes)
    if kind is ChangeKind.TRACK_ADDED:
        return _tracks("Added", changes)
    if kind is ChangeKind.TRACK_REMOVED:
        return _tracks("Removed", changes)
    if kind is ChangeKind.TRACK_ENABLED:
        return f"Turned {n} tracks on: {_quoted(changes)}."
    if kind is ChangeKind.TRACK_DISABLED:
        return f"Turned {n} tracks off: {_quoted(changes)}."
    if kind is ChangeKind.TRACK_FROZEN:
        return f"Froze {n} tracks: {_quoted(changes)}."
    if kind is ChangeKind.TRACK_UNFROZEN:
        return f"Unfroze {n} tracks: {_quoted(changes)}."
    if kind is ChangeKind.TRACK_RENAMED:
        names = [f"'{c.facts['from']}' to '{c.facts['to']}'" for c in changes]
        return f"Renamed {n} tracks: {_join(names)}."
    if kind is ChangeKind.TRACK_VOLUME_CHANGED:
        moves = [
            f"'{c.track}' {_db(c.facts['from_db'])} to {_db(c.facts['to_db'])}" for c in changes
        ]
        return f"Faders moved on {n} tracks: {', '.join(moves)}."
    if kind is ChangeKind.TRACK_REGROUPED:
        moves = []
        for (before, after), group in _by_move(changes).items():
            source = f"group '{before}'" if before else "the top level"
            target = f"group '{after}'" if after else "the top level"
            moves.append(
                f"{_plural(len(group), 'track')} from {source} to {target}: {_quoted(group)}"
            )
        return f"Moved {'; '.join(moves)}."
    if kind is ChangeKind.DEVICE_ADDED:
        return _devices("Added", "on", changes)
    if kind is ChangeKind.DEVICE_REMOVED:
        return _devices("Removed", "from", changes)
    if kind is ChangeKind.DEVICE_ENABLED:
        names = [f"{c.facts['device']} on '{c.track}'" for c in changes]
        return f"Turned {n} devices on: {_join(names)}."
    if kind is ChangeKind.DEVICE_DISABLED:
        names = [f"{c.facts['device']} on '{c.track}'" for c in changes]
        return f"Turned {n} devices off: {_join(names)}."
    if kind is ChangeKind.ARRANGEMENT_CLIPS_CHANGED:
        return _clips(changes)
    if kind is ChangeKind.SESSION_CLIPS_CHANGED:
        moves = [f"'{c.track}' {c.facts['from']} to {c.facts['to']}" for c in changes]
        return f"Session clips changed on {n} tracks: {', '.join(moves)}."
    if kind in (ChangeKind.LOCATOR_ADDED, ChangeKind.LOCATOR_REMOVED):
        verb = "Added" if kind is ChangeKind.LOCATOR_ADDED else "Removed"
        names = [f"'{c.facts['name']}' at beat {_num(c.facts['time_beats'])}" for c in changes]
        return f"{verb} {n} locators: {_join(names)}."
    # Kinds that occur once per diff (tempo, key, main fader, ...) or rarely repeat.
    return " ".join(sentence(change) for change in changes)


def grouped_sentences(changes: list[Change]) -> list[tuple[str, list[str]]]:
    """One sentence per kind of change, in order of first appearance, with the change ids it
    covers. Lossless: every change is in exactly one sentence, with all its names and numbers,
    and every total is computed here, so long diffs read well without an LLM."""
    groups: dict[ChangeKind, list[Change]] = {}
    for change in changes:
        groups.setdefault(change.kind, []).append(change)
    return [
        (
            sentence(group[0]) if len(group) == 1 else _group_sentence(kind, group),
            [change.id for change in group],
        )
        for kind, group in groups.items()
    ]


def template_summary(changes: list[Change]) -> list[str]:
    """The change list as grouped sentences; an empty diff says so."""
    if not changes:
        return ["No structural changes (only things the parser does not read, e.g. automation)."]
    return [text for text, _ids in grouped_sentences(changes)]
