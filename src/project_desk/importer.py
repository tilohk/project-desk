"""Registers Live Sets and their versions in the database (docs/adr/0005).

The importer is the only place that writes projects and versions. Both the initial scan and the
watcher go through it, so the path checks below apply to every file that gets in.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from project_desk.als import SNAPSHOT_SCHEMA_VERSION, AlsParseError, ParsedSet, parse_als_file
from project_desk.db.models import Project, ProjectVersion, VersionSource
from project_desk.db.session import transaction

logger = logging.getLogger(__name__)

BACKUP_FOLDER = "Backup"
#: Ableton names backups ``<set name> [YYYY-MM-DD HHMMSS].als``, in local time.
_BACKUP_NAME = re.compile(r"^(?P<name>.+) \[(?P<stamp>\d{4}-\d{2}-\d{2} \d{6})\]\.als$")


class ImportStatus(StrEnum):
    CREATED = "created"  # new project registered
    UPDATED = "updated"  # new version of a known project
    UNCHANGED = "unchanged"  # content already stored
    REJECTED = "rejected"  # path not allowed (outside roots, symlink, not a set)
    FAILED = "failed"  # file could not be parsed


@dataclass(frozen=True)
class ImportResult:
    status: ImportStatus
    path: Path
    message: str = ""
    project_id: int | None = None
    backups_imported: int = 0


@dataclass
class ScanSummary:
    results: list[ImportResult] = field(default_factory=list)
    marked_missing: int = 0

    def count(self, status: ImportStatus) -> int:
        return sum(1 for result in self.results if result.status == status)


def parse_backup_name(path: Path) -> tuple[str, datetime] | None:
    """Return the set name and save time encoded in a backup file name."""
    match = _BACKUP_NAME.match(path.name)
    if match is None:
        return None
    try:
        local = datetime.strptime(match["stamp"], "%Y-%m-%d %H%M%S")  # noqa: DTZ007
    except ValueError:
        return None
    # Ableton writes local time; astimezone() on a naive datetime assumes local time.
    return match["name"], local.astimezone(UTC)


def is_backup(path: Path) -> bool:
    return path.parent.name == BACKUP_FOLDER


def file_time(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)


class Importer:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        roots: list[Path],
        *,
        on_new_save: Callable[[int], None] | None = None,
    ) -> None:
        self._sessions = session_factory
        self._roots = [root.resolve() for root in roots]
        #: Called with the version id when a known set gets a new save (not on first import).
        self._on_new_save = on_new_save

    # Path checks (threat model T3)

    def check_path(self, path: Path) -> str | None:
        """Return why a path must not be imported, or ``None`` if it is allowed."""
        if path.suffix != ".als":
            return "not a .als file"
        if path.name.startswith("."):
            return "hidden file"
        if path.is_symlink():
            return "symlink"
        resolved = path.resolve()
        if not any(resolved.is_relative_to(root) for root in self._roots):
            return "outside the configured folders"
        if not resolved.is_file():
            return "not a file"
        return None

    # Public operations

    def scan(self) -> ScanSummary:
        """Import every set under the roots and mark vanished sets as missing."""
        summary = ScanSummary()
        seen: set[str] = set()
        for root in self._roots:
            if not root.is_dir():
                logger.warning("root folder %s does not exist", root)
                continue
            for path in sorted(root.rglob("*.als")):
                if is_backup(path) or any(part.startswith(".") for part in path.parts):
                    continue
                result = self.import_set(path)
                summary.results.append(result)
                seen.add(str(path.resolve()))
        summary.marked_missing = self._mark_missing_except(seen)
        return summary

    def handle_change(self, path: Path) -> ImportResult:
        """Entry point for the watcher: a ``.als`` file was created, changed or moved here."""
        if is_backup(path):
            return self.import_backup(path)
        return self.import_set(path)

    def handle_removal(self, path: Path) -> None:
        """Entry point for the watcher: a file was deleted or moved away."""
        if path.exists() or is_backup(path):
            return
        with transaction(self._sessions) as session:
            project = session.scalars(
                select(Project).where(Project.path == str(path.resolve()))
            ).one_or_none()
            if project is not None and not project.missing:
                project.missing = True
                logger.info("set %s is missing", path.name)

    def import_set(self, path: Path) -> ImportResult:
        if is_backup(path):
            return ImportResult(ImportStatus.REJECTED, path, "backups are imported with their set")
        reason = self.check_path(path)
        if reason is not None:
            return ImportResult(ImportStatus.REJECTED, path, reason)
        try:
            parsed = parse_als_file(path)
            saved_at = file_time(path)
        except (AlsParseError, OSError) as error:
            logger.warning("cannot import %s: %s", path.name, error)
            return ImportResult(ImportStatus.FAILED, path, str(error))

        resolved = path.resolve()
        with transaction(self._sessions) as session:
            project = session.scalars(
                select(Project).where(Project.path == str(resolved))
            ).one_or_none()
            created = project is None
            if project is None:
                project = Project(
                    path=str(resolved), name=resolved.stem, folder=str(resolved.parent)
                )
                session.add(project)
                session.flush()  # assigns the id
            project.missing = False
            version_id = _add_version(session, project, parsed, saved_at, VersionSource.SAVE)
            added = version_id is not None
            backups = self._import_backups(session, project, resolved) if created else 0
            session.flush()
            project_id = project.id

        if added and not created and self._on_new_save is not None and version_id is not None:
            self._on_new_save(version_id)

        if created:
            status = ImportStatus.CREATED
        else:
            status = ImportStatus.UPDATED if added else ImportStatus.UNCHANGED
        if status != ImportStatus.UNCHANGED:
            logger.info("%s %s (%d backups)", status.value, path.name, backups)
        return ImportResult(status, path, project_id=project_id, backups_imported=backups)

    def import_backup(self, path: Path) -> ImportResult:
        """Import one backup file as a version of its (already registered) set."""
        reason = self.check_path(path)
        if reason is not None:
            return ImportResult(ImportStatus.REJECTED, path, reason)
        parsed_name = parse_backup_name(path)
        if parsed_name is None:
            return ImportResult(ImportStatus.REJECTED, path, "not an Ableton backup file name")
        set_name, saved_at = parsed_name
        set_path = (path.parent.parent / f"{set_name}.als").resolve()
        try:
            parsed = parse_als_file(path)
        except AlsParseError as error:
            return ImportResult(ImportStatus.FAILED, path, str(error))
        with transaction(self._sessions) as session:
            project = session.scalars(
                select(Project).where(Project.path == str(set_path))
            ).one_or_none()
            if project is None:
                return ImportResult(ImportStatus.REJECTED, path, "set is not registered")
            added = _add_version(session, project, parsed, saved_at, VersionSource.BACKUP)
            project_id = project.id
        status = ImportStatus.UPDATED if added is not None else ImportStatus.UNCHANGED
        return ImportResult(status, path, project_id=project_id)

    # Internals

    def _import_backups(self, session: Session, project: Project, set_path: Path) -> int:
        folder = set_path.parent / BACKUP_FOLDER
        if not folder.is_dir():
            return 0
        imported = 0
        for path in sorted(folder.glob("*.als")):
            parsed_name = parse_backup_name(path)
            if parsed_name is None or parsed_name[0] != set_path.stem:
                continue
            if self.check_path(path) is not None:
                continue
            try:
                parsed = parse_als_file(path)
            except AlsParseError as error:
                logger.warning("skipping backup %s: %s", path.name, error)
                continue
            if _add_version(session, project, parsed, parsed_name[1], VersionSource.BACKUP):
                imported += 1
        return imported

    def _mark_missing_except(self, present: set[str]) -> int:
        marked = 0
        with transaction(self._sessions) as session:
            for project in session.scalars(select(Project).where(Project.missing.is_(False))):
                inside_roots = any(Path(project.path).is_relative_to(r) for r in self._roots)
                if inside_roots and project.path not in present:
                    project.missing = True
                    marked += 1
        return marked


def _add_version(
    session: Session,
    project: Project,
    parsed: ParsedSet,
    saved_at: datetime,
    source: VersionSource,
) -> int | None:
    """Add a version unless the same content is already stored. Returns its id if added.

    Versions are added by id rather than through ``project.versions``, which would load every
    stored snapshot of the project.
    """
    exists = session.scalars(
        select(ProjectVersion.id).where(
            ProjectVersion.project_id == project.id,
            ProjectVersion.content_hash == parsed.content_hash,
        )
    ).first()
    if exists is not None:
        return None
    version = ProjectVersion(
        project_id=project.id,
        content_hash=parsed.content_hash,
        saved_at=saved_at,
        source=source,
        file_size_bytes=parsed.file_size_bytes,
        snapshot_schema_version=SNAPSHOT_SCHEMA_VERSION,
        snapshot=parsed.snapshot.model_dump(mode="json"),
    )
    session.add(version)
    session.flush()
    if project.last_saved_at is None or saved_at >= project.last_saved_at:
        _copy_latest_metadata(project, parsed, saved_at)
    return version.id


def _copy_latest_metadata(project: Project, parsed: ParsedSet, saved_at: datetime) -> None:
    snapshot = parsed.snapshot
    signature = snapshot.time_signature
    project.last_saved_at = saved_at
    project.tempo_bpm = snapshot.tempo_bpm
    project.time_signature = (
        None if signature is None else f"{signature.numerator}/{signature.denominator}"
    )
    project.track_count = len(snapshot.tracks)
    project.file_size_bytes = parsed.file_size_bytes
    project.live_version = snapshot.creator
