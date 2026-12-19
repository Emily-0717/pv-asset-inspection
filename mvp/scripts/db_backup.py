#!/usr/bin/env python3
"""Create, verify, and restore consistent SQLite backups for the MVP.

Run from the mvp directory:
  python scripts/db_backup.py backup --source ./data/mvp.db --output ./backups/mvp-20261219.sqlite3
  python scripts/db_backup.py verify --source ./backups/mvp-20261219.sqlite3
  # Stop the application before restore:
  python scripts/db_backup.py restore --source ./backups/mvp-20261219.sqlite3 --target ./data/mvp.db --confirm-restore
"""
from __future__ import annotations

import argparse
import os
from contextlib import closing
import sqlite3
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path


REQUIRED_TABLES = {
    "tenants", "users", "knowledge_docs", "knowledge_chunks", "knowledge_fts",
    "wiki_nodes", "wiki_edges", "agent_runs", "audit", "assets", "inspections",
    "defects", "decisions", "sessions", "auth_login_attempts",
}


class BackupError(RuntimeError):
    """Raised when a backup cannot be safely created, checked, or restored."""


def _regular_file(path: Path, label: str) -> Path:
    if path.is_symlink():
        raise BackupError(f"{label} must not be a symbolic link: {path}")
    if not path.is_file():
        raise BackupError(f"{label} is not a regular file: {path}")
    return path.resolve()


def _readonly_connection(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=10)


def verify_database(path: str | Path) -> None:
    """Reject truncated, corrupt, or unrelated SQLite files."""
    db_path = _regular_file(Path(path), "Database")
    if db_path.stat().st_size == 0:
        raise BackupError(f"Database is empty: {db_path}")
    try:
        with closing(_readonly_connection(db_path)) as conn:
            result = conn.execute("PRAGMA integrity_check").fetchone()
            if not result or result[0] != "ok":
                raise BackupError(f"SQLite integrity_check failed: {result!r}")
            names = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
                )
            }
            missing = sorted(REQUIRED_TABLES - names)
            if missing:
                raise BackupError("Database schema is incomplete; missing: " + ", ".join(missing))
    except sqlite3.DatabaseError as exc:
        raise BackupError(f"Not a valid readable SQLite database: {db_path}") from exc


def _fsync_file(path: Path) -> None:
    with path.open("rb") as handle:
        os.fsync(handle.fileno())


def _fsync_directory(path: Path) -> None:
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def backup_database(source: str | Path, destination: str | Path) -> Path:
    """Create an online-consistent snapshot without copying live WAL files."""
    source_path = _regular_file(Path(source), "Source database")
    destination_path = Path(destination).expanduser().absolute()
    if source_path == destination_path.resolve():
        raise BackupError("Backup destination must differ from the source database")
    if destination_path.exists() or destination_path.is_symlink():
        raise BackupError(f"Refusing to overwrite existing backup: {destination_path}")
    destination_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    fd, temp_name = tempfile.mkstemp(
        prefix=".sqlite-backup-", suffix=".tmp", dir=destination_path.parent
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        os.chmod(temp_path, 0o600)
        with closing(_readonly_connection(source_path)) as source_conn:
            with closing(sqlite3.connect(temp_path, timeout=10)) as target_conn:
                source_conn.backup(target_conn)
                target_conn.execute("PRAGMA journal_mode=DELETE")
                target_conn.commit()
        verify_database(temp_path)
        _fsync_file(temp_path)
        # Hard-link publication is atomic and fails rather than replacing a
        # destination created concurrently by another process.
        os.link(temp_path, destination_path)
        os.chmod(destination_path, 0o600)
        _fsync_directory(destination_path.parent)
        return destination_path
    except FileExistsError as exc:
        raise BackupError(f"Refusing to overwrite existing backup: {destination_path}") from exc
    except OSError as exc:
        raise BackupError(f"Could not safely publish backup at {destination_path}: {exc}") from exc
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass


def restore_database(
    source: str | Path, target: str | Path, *, confirm: bool = False
) -> tuple[Path, Path | None]:
    """Restore a verified snapshot atomically; caller must stop the app first."""
    if not confirm:
        raise BackupError("Restore requires the explicit --confirm-restore flag")
    source_path = _regular_file(Path(source), "Backup")
    target_path = Path(target).expanduser().absolute()
    if source_path == target_path.resolve():
        raise BackupError("Restore source and target must differ")
    if target_path.is_symlink():
        raise BackupError("Refusing to restore over a symbolic-link database")
    if Path(str(target_path) + "-wal").exists() or Path(str(target_path) + "-shm").exists():
        raise BackupError("SQLite WAL/SHM sidecars exist; stop the app and inspect them before restore")
    verify_database(source_path)
    target_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    safety_copy: Path | None = None
    if target_path.exists():
        verify_database(target_path)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        safety_copy = target_path.with_name(
            f"{target_path.name}.pre-restore-{stamp}-{uuid.uuid4().hex[:8]}.sqlite3"
        )
        backup_database(target_path, safety_copy)

    fd, temp_name = tempfile.mkstemp(
        prefix=".sqlite-restore-", suffix=".tmp", dir=target_path.parent
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        os.chmod(temp_path, 0o600)
        with _readonly_connection(source_path) as source_conn:
            with sqlite3.connect(temp_path, timeout=10) as target_conn:
                source_conn.backup(target_conn)
                target_conn.execute("PRAGMA journal_mode=DELETE")
        verify_database(temp_path)
        _fsync_file(temp_path)
        os.replace(temp_path, target_path)
        os.chmod(target_path, 0o600)
        _fsync_directory(target_path.parent)
        return target_path, safety_copy
    except (OSError, sqlite3.DatabaseError) as exc:
        raise BackupError(f"Restore failed; original target was not intentionally removed: {exc}") from exc
    finally:
        temp_path.unlink(missing_ok=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Safe SQLite backup/restore utility")
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="create a consistent backup")
    backup.add_argument("--source", required=True, help="live SQLite database path")
    backup.add_argument("--output", required=True, help="new backup path; must not exist")
    verify = commands.add_parser("verify", help="verify a backup or database")
    verify.add_argument("--source", required=True, help="SQLite file to verify")
    restore = commands.add_parser("restore", help="restore a verified backup")
    restore.add_argument("--source", required=True, help="verified backup file")
    restore.add_argument("--target", required=True, help="database path to replace")
    restore.add_argument(
        "--confirm-restore", action="store_true",
        help="required acknowledgement; stop the application before running",
    )
    return parser


def main() -> int:
    args = _parser().parse_args()
    try:
        if args.command == "backup":
            path = backup_database(args.source, args.output)
            print(f"Backup created and verified: {path}")
        elif args.command == "verify":
            verify_database(args.source)
            print(f"Database integrity and required schema verified: {Path(args.source).resolve()}")
        else:
            path, safety_copy = restore_database(
                args.source, args.target, confirm=args.confirm_restore
            )
            print(f"Restore completed: {path}")
            if safety_copy:
                print(f"Pre-restore safety copy: {safety_copy}")
        return 0
    except BackupError as exc:
        print(f"ERROR: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
