"""Suggest tags for a project from the tags on similar projects (ADR 0014).

Code only, no model. Each project is a bag of features (``features.py``) weighted by TF-IDF, so
features every set has (a "bass" role) count little and rare shared ones (a pack, a device)
count a lot. The tags of the most similar tagged projects are voted on by similarity, and a tag
is suggested when it is clearly more common among them than in the whole library (its *lift*).
Only tags I already use are suggested; a tag I rejected for a project is never suggested for it
again.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from project_desk.tagging.features import Features

#: How many similar tagged projects vote.
NEIGHBOURS = 10
#: A tag is suggested when its share among the similar projects is at least this much higher
#: than its share in the whole library (0.2: 40 % of similar projects vs 20 % overall).
MIN_LIFT = 0.2
MAX_SUGGESTIONS = 3
#: A tag needs this many other tagged projects before it can be learned.
MIN_TAG_PROJECTS = 3


@dataclass(frozen=True)
class LibraryProject:
    id: int
    features: Features
    tag_ids: frozenset[int]


@dataclass(frozen=True)
class Suggestion:
    tag_id: int
    #: Share among the similar projects minus share in the library.
    lift: float
    #: Similar tagged projects that have the tag, most similar first.
    similar_with_tag: tuple[int, ...]
    #: How many similar projects voted, and how many tagged projects there are in all.
    similar_count: int
    library_with_tag: int
    library_count: int


Vectors = dict[int, dict[str, float]]


def tfidf(features: Mapping[int, Features]) -> Vectors:
    """Unit-length TF-IDF vectors: ``(1 + log count) * log((n + 1) / (df + 1))``.

    Counts below 1 (the half-weight tempo neighbours) give a smaller, still positive weight.
    A feature every project has gets weight 0 and is dropped.
    """
    df: Counter[str] = Counter(name for bag in features.values() for name in bag)
    n = len(features)
    vectors: Vectors = {}
    for project_id, bag in features.items():
        weights = {
            name: (1 + math.log(count)) * math.log((n + 1) / (df[name] + 1))
            for name, count in bag.items()
            if count > 0
        }
        weights = {name: weight for name, weight in weights.items() if weight > 0}
        norm = math.sqrt(sum(w * w for w in weights.values())) or 1.0
        vectors[project_id] = {name: weight / norm for name, weight in weights.items()}
    return vectors


def similarity(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    if len(b) < len(a):
        a, b = b, a
    return sum(weight * b.get(name, 0.0) for name, weight in a.items())


def suggest(
    project_id: int,
    library: Iterable[LibraryProject],
    *,
    rejected: frozenset[int] = frozenset(),
    vectors: Vectors | None = None,
) -> list[Suggestion]:
    """Up to ``MAX_SUGGESTIONS`` tags for one project, highest lift first.

    ``library`` holds every project (tagged or not; untagged ones only shape the weights) and
    must include ``project_id``. ``vectors`` can be passed when suggesting for many projects.
    """
    projects = {p.id: p for p in library}
    target = projects[project_id]
    vectors = (
        vectors if vectors is not None else tfidf({p.id: p.features for p in projects.values()})
    )
    others = [p for p in projects.values() if p.id != project_id and p.tag_ids]
    if not others:
        return []
    overall: Counter[int] = Counter(tag for p in others for tag in p.tag_ids)
    ranked = sorted(
        ((similarity(vectors[project_id], vectors[p.id]), p.id) for p in others),
        key=lambda item: (-item[0], item[1]),
    )[:NEIGHBOURS]
    total = sum(score for score, _ in ranked)
    if total <= 0:
        return []
    votes: defaultdict[int, float] = defaultdict(float)
    for score, other_id in ranked:
        for tag in projects[other_id].tag_ids:
            votes[tag] += score / total
    candidates = []
    for tag, share in votes.items():
        if tag in target.tag_ids or tag in rejected or overall[tag] < MIN_TAG_PROJECTS:
            continue
        lift = share - overall[tag] / len(others)
        if lift >= MIN_LIFT:
            candidates.append((lift, tag))
    candidates.sort(key=lambda item: (-item[0], item[1]))
    return [
        Suggestion(
            tag_id=tag,
            lift=round(lift, 3),
            similar_with_tag=tuple(i for _, i in ranked if tag in projects[i].tag_ids),
            similar_count=len(ranked),
            library_with_tag=overall[tag],
            library_count=len(others),
        )
        for lift, tag in candidates[:MAX_SUGGESTIONS]
    ]
