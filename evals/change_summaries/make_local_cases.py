"""Sample eval cases from my real library (private: written to the git-ignored local.json).

Uses the folders from the app settings (.env). Consecutive versions of every set are diffed,
pairs with an LLM-sized diff (4-150 changes) are bucketed by size, and a fixed-seed sample is
drawn per bucket so the set is reproducible.

    uv run python -m evals.change_summaries.make_local_cases
"""

import hashlib
import json
import random
from itertools import pairwise
from pathlib import Path

from evals.change_summaries.cases import LOCAL_FILE, Case
from project_desk.als import AlsParseError, parse_als_file
from project_desk.changes import diff_snapshots
from project_desk.changes.llm_summary import MAX_CHANGES_FOR_LLM, MIN_CHANGES_FOR_LLM
from project_desk.config import Settings
from project_desk.importer import BACKUP_FOLDER, file_time, parse_backup_name

BUCKETS = {"4-10": (4, 10, 12), "11-30": (11, 30, 12), "31-150": (31, 150, 6)}
SEED = 20261201


def version_files(set_path: Path) -> list[Path]:
    versions = [(file_time(set_path), set_path)]
    for backup in (set_path.parent / BACKUP_FOLDER).glob("*.als"):
        parsed = parse_backup_name(backup)
        if parsed is not None and parsed[0] == set_path.stem:
            versions.append((parsed[1], backup))
    return [path for _, path in sorted(versions)]


def collect(roots: list[Path]) -> dict[str, list[Case]]:
    found: dict[str, list[Case]] = {name: [] for name in BUCKETS}
    for root in roots:
        for set_path in sorted(root.rglob("*.als")):
            if set_path.parent.name == BACKUP_FOLDER:
                continue
            try:
                snapshots = [parse_als_file(p).snapshot for p in version_files(set_path)]
            except AlsParseError:
                continue
            for index, (old, new) in enumerate(pairwise(snapshots)):
                changes = diff_snapshots(old, new)
                if not MIN_CHANGES_FOR_LLM <= len(changes) <= MAX_CHANGES_FOR_LLM:
                    continue
                bucket = next(n for n, (lo, hi, _) in BUCKETS.items() if lo <= len(changes) <= hi)
                digest = hashlib.sha256(f"{set_path}:{index}".encode()).hexdigest()[:8]
                found[bucket].append(
                    Case(
                        id=f"local-{bucket}-{digest}",
                        source="local",
                        description=f"{len(changes)} changes in a real save",
                        context={
                            "name": set_path.stem,
                            "tempo_bpm": new.tempo_bpm,
                            "track_count": len(new.tracks),
                        },
                        changes=changes,
                    )
                )
    return found


def main() -> None:
    roots = Settings().roots
    if not roots:
        raise SystemExit("No folders configured (PROJECT_DESK_ROOTS in .env).")
    found = collect(roots)
    rng = random.Random(SEED)  # noqa: S311 (reproducible sampling, not security)
    sample: list[Case] = []
    for bucket, (_, _, count) in BUCKETS.items():
        candidates = sorted(found[bucket], key=lambda case: case.id)
        sample.extend(rng.sample(candidates, min(count, len(candidates))))
        print(f"{bucket}: {len(candidates)} candidates, {min(count, len(candidates))} sampled")
    LOCAL_FILE.write_text(
        json.dumps([c.model_dump(mode="json") for c in sample], indent=2, ensure_ascii=False),
        "utf-8",
    )
    print(f"wrote {len(sample)} cases to {LOCAL_FILE} (git-ignored)")


if __name__ == "__main__":
    main()
