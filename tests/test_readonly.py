import sqlite3

import pytest

from nexus.db import CaseLog, EvidenceRepository, ReadOnlyInvestigationError


def test_repository_rejects_writes(db_path):
    with EvidenceRepository(db_path) as repo:
        for sql in (
            "DELETE FROM logs",
            "UPDATE logs SET message = 'x'",
            "INSERT INTO logs (log_id) VALUES ('x')",
            "DROP TABLE logs",
            "SELECT 1; DELETE FROM logs",
        ):
            with pytest.raises(ReadOnlyInvestigationError):
                repo.execute_read(sql)


def test_read_only_connection_blocks_writes_at_sqlite_level(db_path):
    with EvidenceRepository(db_path) as repo:
        with pytest.raises(sqlite3.DatabaseError):
            repo._connection.execute("DELETE FROM logs")
        assert repo.count_rows("logs") > 0


def test_case_log_cannot_touch_evidence_tables(db_path):
    with CaseLog(db_path) as log:
        with pytest.raises(ReadOnlyInvestigationError):
            log._execute("DELETE FROM logs")
        with pytest.raises(ReadOnlyInvestigationError):
            log._execute("UPDATE investigation_cases SET report_json = '' ")


def test_investigation_leaves_evidence_unchanged(settings, presets, db_path):
    from nexus.agent import investigate
    from tests.conftest import to_signal

    tables = ("logs", "events", "metric_samples", "change_records", "maintenance_windows", "assets")
    with EvidenceRepository(db_path) as repo:
        before = {t: repo.execute_read("SELECT * FROM " + t).fetchall() for t in tables}
        before = {t: [tuple(r) for r in rows] for t, rows in before.items()}
    for row in presets.values():
        investigate(settings, to_signal(row))
    with EvidenceRepository(db_path) as repo:
        after = {t: [tuple(r) for r in repo.execute_read("SELECT * FROM " + t).fetchall()] for t in tables}
    assert before == after
