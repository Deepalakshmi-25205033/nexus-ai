import sqlite3
from types import SimpleNamespace

import pytest

from nexus.agent import investigate
from nexus.level2 import CHECKLIST, ApprovalLog, build_plan, package_pdf
from nexus.recommend import gemini_recommend
from nexus.store import TABLES, migrate, run, set_step, steps, sync
from tests.conftest import to_signal


def test_tables_progress_and_specific_plans(settings, presets):
    plans = []
    for row in presets.values():
        report, _ = investigate(settings, to_signal(row))
        plans.append(build_plan(report))
    path = settings.db_path
    sync(path)
    sync(path)
    for table in TABLES:
        if table not in ("generated_reports", "audit_logs"):
            assert run(path, "SELECT COUNT(*) AS n FROM " + table)[0]["n"] > 0, table
    assert len(run(path, "SELECT * FROM incidents")) == 11
    assert len({tuple(p["validation"]) for p in plans}) == 11
    assert any(a["score"] != b["score"] for a, b in (p["option_risks"] for p in plans))
    cid = plans[0]["case_id"]
    set_step(path, cid, 0, True, "Asha")
    assert steps(path, cid)[0]["done"] == 1


def test_backend_gate_migration_and_append_only(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    with old:
        old.execute("CREATE TABLE approval_records (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, "
                    "status TEXT, reviewer TEXT, comment TEXT, created_at TEXT)")
        old.execute("INSERT INTO approval_records VALUES (1,'c','Rejected','A','','t')")
    old.close()
    migrate(path)
    log = ApprovalLog(path)
    with pytest.raises(ValueError):
        log.record("c", "Approved for Human Execution", "A", checklist=CHECKLIST[:3])
    log.record("c", "Approved for Human Execution", "A", checklist=CHECKLIST)
    assert [h["status"] for h in log.history("c")] == ["Rejected", "Approved for Human Execution"]
    with pytest.raises(sqlite3.DatabaseError):
        run(path, "DELETE FROM approval_records")


@pytest.mark.parametrize("failure,calls", [(TimeoutError("timed out"), 2), (RuntimeError("429 quota"), 2),
                                           (None, 1)])
def test_gemini_failures_keep_fallback(settings, presets, failure, calls):
    report, _ = investigate(settings, to_signal(presets["SYN-SIG-POOL"]))
    seen = []

    def generate(**_):
        seen.append(1)
        if failure:
            raise failure
        return SimpleNamespace(text="not json")

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate))
    result = gemini_recommend(settings, report, client, wait=0)
    assert result["status"] == "failed" and len(seen) == calls
    assert build_plan(report)["recommendations"]


def test_pdf_accepts_unicode():
    assert package_pdf("SYNTHETIC — ₹ Ω café").startswith(b"%PDF")
