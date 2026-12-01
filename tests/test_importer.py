import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from project_desk.db.models import Project, ProjectVersion, VersionSource
from project_desk.importer import (
    Importer,
    ImportStatus,
    parse_backup_name,
)
from tests import als_builder as b


def write_set(
    path: Path, *, tempo: float = 120, tracks: int = 1, mtime: float | None = None
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    xml = b.live_set(
        "".join(b.track(track_id=str(i), name=f"T{i}") for i in range(tracks)),
        main=b.main_track(tempo=tempo, time_signature=302),
    )
    path.write_bytes(b.compress(xml))
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def versions(session_factory: sessionmaker[Session], project_id: int) -> list[ProjectVersion]:
    with session_factory() as session:
        return list(
            session.scalars(
                select(ProjectVersion)
                .where(ProjectVersion.project_id == project_id)
                .order_by(ProjectVersion.saved_at)
            )
        )


def project(session_factory: sessionmaker[Session], project_id: int) -> Project:
    with session_factory() as session:
        return session.get_one(Project, project_id)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "music"
    folder.mkdir()
    return folder


@pytest.fixture
def importer(session_factory: sessionmaker[Session], root: Path) -> Importer:
    return Importer(session_factory, [root])


# Backup names


def test_parse_backup_name_reads_local_time() -> None:
    parsed = parse_backup_name(Path("Backup/dub techno [2026-11-30 233353].als"))

    assert parsed is not None
    name, saved_at = parsed
    assert name == "dub techno"
    local = datetime(2026, 11, 30, 23, 33, 53).astimezone()
    assert saved_at == local.astimezone(UTC)


@pytest.mark.parametrize(
    "name",
    [
        "song.als",
        "song [2026-11-30].als",
        "song [2026-13-40 999999].als",
        "[2026-11-30 233353].als",
    ],
)
def test_parse_backup_name_rejects_other_names(name: str) -> None:
    assert parse_backup_name(Path(name)) is None


# Registering sets


def test_new_set_is_registered_with_metadata(
    importer: Importer, root: Path, session_factory: sessionmaker[Session]
) -> None:
    path = write_set(root / "Dub Project" / "deep.als", tempo=124, tracks=3)

    result = importer.import_set(path)

    assert result.status == ImportStatus.CREATED
    assert result.project_id is not None
    stored = project(session_factory, result.project_id)
    assert stored.name == "deep"
    assert stored.folder == str((root / "Dub Project").resolve())
    assert stored.tempo_bpm == 124
    assert stored.time_signature == "6/8"
    assert stored.track_count == 3
    assert stored.live_version == "Ableton Live 12.4.6"
    assert stored.file_size_bytes == path.stat().st_size
    [version] = versions(session_factory, result.project_id)
    assert version.source == VersionSource.SAVE
    assert version.snapshot["tempo_bpm"] == 124


def test_unchanged_file_adds_no_version(importer: Importer, root: Path) -> None:
    path = write_set(root / "a.als")
    importer.import_set(path)

    assert importer.import_set(path).status == ImportStatus.UNCHANGED


def test_changed_file_adds_a_version_and_updates_metadata(
    importer: Importer, root: Path, session_factory: sessionmaker[Session]
) -> None:
    path = write_set(root / "a.als", tempo=120, mtime=1_000_000)
    project_id = importer.import_set(path).project_id
    assert project_id is not None

    write_set(path, tempo=126, mtime=2_000_000)
    result = importer.import_set(path)

    assert result.status == ImportStatus.UPDATED
    assert [v.snapshot["tempo_bpm"] for v in versions(session_factory, project_id)] == [120, 126]
    assert project(session_factory, project_id).tempo_bpm == 126


def test_backups_are_imported_on_registration(
    importer: Importer, root: Path, session_factory: sessionmaker[Session]
) -> None:
    folder = root / "Project"
    write_set(folder / "Backup" / "song [2026-11-01 120000].als", tempo=100)
    write_set(folder / "Backup" / "song [2026-11-02 120000].als", tempo=110)
    write_set(folder / "Backup" / "other [2026-11-02 120000].als", tempo=90)  # other set
    write_set(folder / "Backup" / "song.als")  # not a backup name
    (folder / "Backup" / "song [2026-11-03 120000].als").write_bytes(b"broken")
    path = write_set(folder / "song.als", tempo=120)

    result = importer.import_set(path)

    assert result.backups_imported == 2
    assert result.project_id is not None
    stored = versions(session_factory, result.project_id)
    assert [(v.source, v.snapshot["tempo_bpm"]) for v in stored] == [
        (VersionSource.BACKUP, 100),
        (VersionSource.BACKUP, 110),
        (VersionSource.SAVE, 120),
    ]
    # Metadata comes from the newest version, not from the last imported backup.
    assert project(session_factory, result.project_id).tempo_bpm == 120


def test_identical_backup_and_save_are_stored_once(
    importer: Importer, root: Path, session_factory: sessionmaker[Session]
) -> None:
    path = write_set(root / "song.als", tempo=120)
    backup = root / "Backup" / "song [2026-11-01 120000].als"
    backup.parent.mkdir()
    backup.write_bytes(path.read_bytes())

    result = importer.import_set(path)

    assert result.backups_imported == 0
    assert result.project_id is not None
    assert len(versions(session_factory, result.project_id)) == 1


def test_new_backup_file_is_added_to_its_set(
    importer: Importer, root: Path, session_factory: sessionmaker[Session]
) -> None:
    path = write_set(root / "song.als", tempo=120)
    project_id = importer.import_set(path).project_id
    assert project_id is not None
    backup = write_set(root / "Backup" / "song [2026-11-01 120000].als", tempo=118)

    result = importer.handle_change(backup)

    assert result.status == ImportStatus.UPDATED
    assert len(versions(session_factory, project_id)) == 2
    assert importer.handle_change(backup).status == ImportStatus.UNCHANGED


def test_backup_of_unknown_set_is_rejected(importer: Importer, root: Path) -> None:
    backup = write_set(root / "Backup" / "ghost [2026-11-01 120000].als")

    result = importer.import_backup(backup)

    assert result.status == ImportStatus.REJECTED
    assert result.message == "set is not registered"


def test_backup_with_bad_name_or_content_is_not_imported(importer: Importer, root: Path) -> None:
    importer.import_set(write_set(root / "song.als"))
    oddly_named = write_set(root / "Backup" / "song copy.als")
    broken = root / "Backup" / "song [2026-11-01 120000].als"
    broken.write_bytes(b"broken")

    assert importer.import_backup(oddly_named).status == ImportStatus.REJECTED
    assert importer.import_backup(broken).status == ImportStatus.FAILED
    assert importer.import_backup(root / "notes.txt").status == ImportStatus.REJECTED


def test_backup_passed_as_a_set_is_rejected(importer: Importer, root: Path) -> None:
    backup = write_set(root / "Backup" / "song [2026-11-01 120000].als")

    assert importer.import_set(backup).status == ImportStatus.REJECTED


def test_broken_set_fails_without_registering(
    importer: Importer, root: Path, session_factory: sessionmaker[Session]
) -> None:
    path = root / "broken.als"
    path.write_bytes(b"not a live set")

    result = importer.import_set(path)

    assert result.status == ImportStatus.FAILED
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Project)) == 0


# Path checks (threat model T3)


def test_sets_outside_the_roots_are_rejected(importer: Importer, tmp_path: Path) -> None:
    outside = write_set(tmp_path / "elsewhere" / "song.als")

    result = importer.import_set(outside)

    assert result.status == ImportStatus.REJECTED
    assert result.message == "outside the configured folders"


def test_path_traversal_out_of_the_root_is_rejected(
    importer: Importer, root: Path, tmp_path: Path
) -> None:
    write_set(tmp_path / "secret.als")

    result = importer.import_set(root / ".." / "secret.als")

    assert result.message == "outside the configured folders"


def test_symlinks_are_rejected(importer: Importer, root: Path, tmp_path: Path) -> None:
    target = write_set(tmp_path / "elsewhere" / "song.als")
    link = root / "link.als"
    link.symlink_to(target)

    assert importer.import_set(link).message == "symlink"


def test_symlinked_folder_pointing_outside_is_rejected(
    importer: Importer, root: Path, tmp_path: Path
) -> None:
    write_set(tmp_path / "elsewhere" / "song.als")
    (root / "linked").symlink_to(tmp_path / "elsewhere")

    assert importer.import_set(root / "linked" / "song.als").message == (
        "outside the configured folders"
    )


@pytest.mark.parametrize(
    ("name", "reason"), [("song.txt", "not a .als file"), (".song.als", "hidden file")]
)
def test_other_files_are_rejected(importer: Importer, root: Path, name: str, reason: str) -> None:
    path = root / name
    path.write_bytes(b"x")

    assert importer.import_set(path).message == reason


def test_directories_named_like_sets_are_rejected(importer: Importer, root: Path) -> None:
    (root / "folder.als").mkdir()

    assert importer.import_set(root / "folder.als").message == "not a file"


# Scanning and removal


def test_scan_imports_sets_and_skips_backups_and_hidden_folders(
    importer: Importer, root: Path
) -> None:
    write_set(root / "A Project" / "one.als")
    write_set(root / "A Project" / "two.als")
    write_set(root / "A Project" / "Backup" / "one [2026-11-01 120000].als")
    write_set(root / ".trash" / "old.als")

    summary = importer.scan()

    assert summary.count(ImportStatus.CREATED) == 2
    assert len(summary.results) == 2
    assert importer.scan().count(ImportStatus.UNCHANGED) == 2


def test_scan_marks_vanished_sets_as_missing_and_back(
    importer: Importer, root: Path, session_factory: sessionmaker[Session]
) -> None:
    path = write_set(root / "song.als")
    project_id = importer.import_set(path).project_id
    assert project_id is not None
    content = path.read_bytes()
    path.unlink()

    assert importer.scan().marked_missing == 1
    assert project(session_factory, project_id).missing is True

    path.write_bytes(content)
    importer.scan()
    assert project(session_factory, project_id).missing is False


def test_scan_skips_root_folders_that_do_not_exist(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    importer = Importer(session_factory, [tmp_path / "missing"])

    assert importer.scan().results == []


def test_removal_marks_the_project_missing(
    importer: Importer, root: Path, session_factory: sessionmaker[Session]
) -> None:
    path = write_set(root / "song.als")
    project_id = importer.import_set(path).project_id
    assert project_id is not None
    path.unlink()

    importer.handle_removal(path)
    importer.handle_removal(path)  # repeated events are harmless
    importer.handle_removal(root / "unknown.als")

    assert project(session_factory, project_id).missing is True


def test_removal_ignores_files_that_still_exist_and_backups(
    importer: Importer, root: Path, session_factory: sessionmaker[Session]
) -> None:
    path = write_set(root / "song.als")
    project_id = importer.import_set(path).project_id
    assert project_id is not None

    importer.handle_removal(path)
    importer.handle_removal(root / "Backup" / "song [2026-11-01 120000].als")

    assert project(session_factory, project_id).missing is False
