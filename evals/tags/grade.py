"""Score tag suggestions on my own tags (ADR 0014).

Two measures:

- **Leave-one-out on my tags:** hide one tagged project's tags, suggest for it from the rest,
  and compare with the tags I gave it. Precision is the share of suggestions I had given;
  recall the share of my tags that were suggested. Tags used on fewer than
  ``MIN_TAG_PROJECTS`` other projects cannot be suggested, so they count as misses.
- **My answers:** accepted / (accepted + rejected) for the suggestions I answered in the UI.

The baseline suggests the ``MAX_SUGGESTIONS`` most common tags to every project; the code has
to beat it.
"""

from collections import Counter
from dataclasses import dataclass, replace

from project_desk.db.models import TagDecision
from project_desk.tagging.suggest import (
    MAX_SUGGESTIONS,
    LibraryProject,
    suggest,
    tfidf,
)


@dataclass(frozen=True)
class Scores:
    precision: float
    recall: float
    #: Suggestions per tagged project.
    per_project: float
    projects: int
    suggested: int


def _scores(hits: int, suggested: int, wanted: int, projects: int) -> Scores:
    return Scores(
        precision=hits / suggested if suggested else 0.0,
        recall=hits / wanted if wanted else 0.0,
        per_project=suggested / projects if projects else 0.0,
        projects=projects,
        suggested=suggested,
    )


def leave_one_out(library: list[LibraryProject]) -> Scores:
    vectors = tfidf({p.id: p.features for p in library})
    tagged = [p for p in library if p.tag_ids]
    hits = suggested = wanted = 0
    for held_out in tagged:
        hidden = [replace(p, tag_ids=frozenset()) if p.id == held_out.id else p for p in library]
        got = {s.tag_id for s in suggest(held_out.id, hidden, vectors=vectors)}
        hits += len(got & held_out.tag_ids)
        suggested += len(got)
        wanted += len(held_out.tag_ids)
    return _scores(hits, suggested, wanted, len(tagged))


def most_common_baseline(library: list[LibraryProject]) -> Scores:
    tagged = [p for p in library if p.tag_ids]
    hits = suggested = wanted = 0
    for held_out in tagged:
        counts = Counter(t for p in tagged if p.id != held_out.id for t in p.tag_ids)
        got = {tag for tag, _ in sorted(counts.items(), key=lambda i: (-i[1], i[0]))}
        got = set(sorted(got, key=lambda t: (-counts[t], t))[:MAX_SUGGESTIONS])
        hits += len(got & held_out.tag_ids)
        suggested += len(got)
        wanted += len(held_out.tag_ids)
    return _scores(hits, suggested, wanted, len(tagged))


def per_tag(library: list[LibraryProject]) -> dict[int, tuple[int, int, int]]:
    """For each tag: (projects with it, suggested right, suggested wrong), leave-one-out."""
    vectors = tfidf({p.id: p.features for p in library})
    out: dict[int, list[int]] = {}
    for p in library:
        for tag in p.tag_ids:
            out.setdefault(tag, [0, 0, 0])[0] += 1
    for held_out in (p for p in library if p.tag_ids):
        hidden = [replace(p, tag_ids=frozenset()) if p.id == held_out.id else p for p in library]
        for s in suggest(held_out.id, hidden, vectors=vectors):
            out.setdefault(s.tag_id, [0, 0, 0])[1 if s.tag_id in held_out.tag_ids else 2] += 1
    return {tag: (a, b, c) for tag, (a, b, c) in out.items()}


def answer_precision(decisions: list[TagDecision]) -> float | None:
    if not decisions:
        return None
    return sum(d is TagDecision.ACCEPTED for d in decisions) / len(decisions)
