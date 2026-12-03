"""Score the tag suggestions on my real tags and answers (ADR 0014).

    uv run python -m evals.tags.run

Opens the app's database read-only (``PROJECT_DESK_DATA_DIR`` or the default) and prints
leave-one-out precision and recall next to the most-common-tags baseline, each tag's hits and
misses, and the precision of the suggestions I answered in the UI. It names tags, never
projects; the output stays on this machine, and only aggregate results go into ADR 0014.
"""

from pathlib import Path

from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from evals.tags.grade import Scores, answer_precision, leave_one_out, most_common_baseline, per_tag
from project_desk.config import Settings
from project_desk.db.models import Tag, TagSuggestionDecision
from project_desk.tagging.service import library


def _line(name: str, s: Scores) -> str:
    return (
        f"  {name:<12} precision {s.precision:.2f}  recall {s.recall:.2f}  "
        f"{s.per_project:.1f} per project"
    )


def report(session: Session) -> str:
    projects = library(session)
    tagged = [p for p in projects if p.tag_ids]
    if not tagged:
        return "no tagged projects yet"
    names = {t.id: f"{t.category.value}:{t.name}" for t in session.scalars(select(Tag))}
    lines = [
        f"{len(tagged)} tagged projects of {len(projects)}, "
        f"{sum(len(p.tag_ids) for p in tagged)} tags given",
        "leave-one-out on my tags:",
        _line("code", leave_one_out(projects)),
        _line("most common", most_common_baseline(projects)),
        "per tag (projects, suggested right, suggested wrong):",
    ]
    for tag, (n, right, wrong) in sorted(per_tag(projects).items(), key=lambda i: -i[1][0]):
        lines.append(f"  {names.get(tag, str(tag)):<28} {n:3d} {right:3d} {wrong:3d}")
    # Before the app's next start the database may not have the table yet (read-only here).
    has_answers = inspect(session.connection()).has_table(TagSuggestionDecision.__tablename__)
    decisions = list(session.scalars(select(TagSuggestionDecision.decision))) if has_answers else []
    precision = answer_precision(decisions)
    lines.append(
        "my answers: none yet"
        if precision is None
        else f"my answers: precision {precision:.2f} (n={len(decisions)})"
    )
    return "\n".join(lines)


def read_only_url(data_dir: Path) -> str:
    return f"sqlite:///file:{data_dir / 'project-desk.db'}?mode=ro&uri=true"


def main() -> None:
    engine = create_engine(read_only_url(Settings().data_dir))
    with Session(engine) as session:
        print(report(session))
    engine.dispose()


if __name__ == "__main__":
    main()
