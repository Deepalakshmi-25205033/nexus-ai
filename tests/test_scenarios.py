import pytest

from nexus.agent import investigate
from nexus.db import CaseLog, EvidenceRepository, connect_read_write
from nexus.level2 import CHECKLIST, ApprovalLog, build_plan, package_markdown, package_pdf
from nexus.scenarios import SCENARIOS
from nexus.store import sync
from nexus.seed import ensure_database
from tests.conftest import to_signal

LABEL = "SYNTHETIC DEMO DATA — NOT REAL PRODUCTION DATA"
SEVEN = [("SYN-SIG-POOL", "resource_exhaustion")] + [(s[0], s[-1]) for s in SCENARIOS]


def _dump(path):
    connection = connect_read_write(path)
    try:
        names = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {n: [tuple(r) for r in connection.execute("SELECT * FROM " + n)]
                for n in names if n not in ("approval_records", "audit_logs", "sqlite_sequence")}
    finally:
        connection.close()


@pytest.mark.parametrize("signal_id,expected", SEVEN)
def test_full_workflow_stops_at_approval_gate(settings, presets, signal_id, expected):
    report, markdown = investigate(settings, to_signal(presets[signal_id]))
    assert report["root_cause"]["hypothesis_id"] == expected
    assert LABEL in markdown and report["data_classification"] == LABEL
    plan = build_plan(report)
    log = ApprovalLog(settings.db_path)
    assert log.status(report["case_id"]) == "Pending Review"
    sync(settings.db_path)
    before = _dump(settings.db_path)
    log.record(report["case_id"], "Approved for Human Execution", "Tester", checklist=CHECKLIST)
    assert _dump(settings.db_path) == before
    package = package_markdown(report, plan, log.history(report["case_id"]))
    assert LABEL in package
    assert package_pdf(package).startswith(b"%PDF")


def test_old_database_gains_scenarios_and_keeps_cases(db_path):
    connection = connect_read_write(db_path)
    with connection:
        connection.execute("DELETE FROM demo_signals WHERE signal_id = 'SYN-SIG-ETL'")
    connection.close()
    with CaseLog(db_path) as log:
        log.save("keep-me", "2026-01-01T00:00:00Z", "{}", "{}", "x")
    ensure_database(db_path)
    ensure_database(db_path)
    with EvidenceRepository(db_path) as repo:
        assert len(repo.list_demo_signals()) == 11
    with CaseLog(db_path) as log:
        assert log.get_case("keep-me")
