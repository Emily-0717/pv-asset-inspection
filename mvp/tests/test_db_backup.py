from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from scripts.db_backup import BackupError, backup_database, restore_database, verify_database


TABLES = (
    "tenants", "users", "knowledge_docs", "knowledge_chunks", "knowledge_fts",
    "wiki_nodes", "wiki_edges", "agent_runs", "audit", "assets", "inspections",
    "defects", "decisions", "sessions", "auth_login_attempts",
)


def make_database(path: Path, marker: str) -> None:
    with sqlite3.connect(path) as conn:
        for table in TABLES:
            conn.execute(f'CREATE TABLE "{table}" (value TEXT)')
        conn.execute("INSERT INTO tenants(value) VALUES(?)", (marker,))


def tenant_marker(path: Path) -> str:
    with sqlite3.connect(path) as conn:
        return conn.execute("SELECT value FROM tenants").fetchone()[0]


def test_backup_is_consistent_verified_and_does_not_overwrite(tmp_path: Path) -> None:
    source = tmp_path / "live.sqlite3"
    backup = tmp_path / "backups" / "snapshot.sqlite3"
    make_database(source, "before")
    result = backup_database(source, backup)
    assert result == backup
    verify_database(backup)
    assert tenant_marker(backup) == "before"
    assert backup.stat().st_mode & 0o077 == 0
    with pytest.raises(BackupError, match="overwrite"):
        backup_database(source, backup)


def test_restore_creates_pre_restore_safety_copy(tmp_path: Path) -> None:
    source = tmp_path / "snapshot.sqlite3"
    target = tmp_path / "live.sqlite3"
    make_database(source, "snapshot")
    make_database(target, "current")

    restored, safety_copy = restore_database(source, target, confirm=True)

    assert restored == target
    assert safety_copy is not None and safety_copy.exists()
    assert tenant_marker(safety_copy) == "current"
    assert tenant_marker(target) == "snapshot"
    verify_database(target)


def test_restore_requires_confirmation_and_rejects_wal_sidecars(tmp_path: Path) -> None:
    source = tmp_path / "snapshot.sqlite3"
    target = tmp_path / "live.sqlite3"
    make_database(source, "snapshot")
    make_database(target, "current")

    with pytest.raises(BackupError, match="confirm-restore"):
        restore_database(source, target)

    Path(str(target) + "-wal").write_bytes(b"stale")
    with pytest.raises(BackupError, match="sidecars"):
        restore_database(source, target, confirm=True)


def test_verify_rejects_corrupt_or_incomplete_database(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"not a sqlite database")
    with pytest.raises(BackupError):
        verify_database(corrupt)

    incomplete = tmp_path / "incomplete.sqlite3"
    with sqlite3.connect(incomplete) as conn:
        conn.execute("CREATE TABLE tenants(value TEXT)")
    with pytest.raises(BackupError, match="schema is incomplete"):
        verify_database(incomplete)
