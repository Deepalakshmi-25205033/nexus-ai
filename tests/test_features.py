import sqlite3

import pytest

from nexus import features
from nexus.agent import investigate
from nexus.level2 import CHECKLIST, ApprovalLog, build_plan
from nexus.store import run
from tests.conftest import to_signal

APPROVED = "Approved for Human Execution"


def test_gate_target_timeline_and_validation(settings, presets):
    report, _ = investigate(settings, to_signal(presets["SYN-SIG-POOL"]))
    plan = build_plan(report)
    assert not plan["gate"]["blocked"] and plan["component"] == "DB-01"
    assert {r["relation"] for r in features.timeline(report)} <= {"Cited in diagnosis", "Time correlation only"}
    base = report["signal"]["baseline_value"]
    assert features.simulate_validation(report, [base] * 3)[0]["result"] == "PASS"
    assert features.simulate_validation(report, [report["signal"]["observed_value"]] * 3)[0]["result"] == "FAIL"
    assert {r["result"] for r in features.simulate_validation(report, [])} == {"NOT VERIFIED"}
    again, _ = investigate(settings, to_signal(presets["SYN-SIG-POOL"]))
    assert features.related_cases(report, {again["case_id"]: again})[0]["same_signal"]


def test_weak_and_nab_evidence_are_blocked(settings, presets):
    weak, _ = investigate(settings, to_signal(presets["SYN-SIG-WEAK"]))
    assert build_plan(weak)["gate"]["blocked"] and build_plan(weak)["risk"]["level"] == "UNKNOWN"
    nab, _ = investigate(settings, to_signal(presets["SYN-SIG-POOL"]))
    nab["signal"]["source"] = "NAB public dataset"
    assert build_plan(nab)["gate"]["blocked"]


def test_audit_snapshots_compare_and_are_append_only(db_path):
    log = ApprovalLog(db_path)
    with pytest.raises(ValueError):
        log.record("c", APPROVED, "A", checklist=CHECKLIST, package={"blocked": True})
    log.record("c", "Rejected", "A", version="v1", package={"risk": "Low"})
    assert features.compare_packages({"risk": "Low"}, {"risk": "High"})[0]["added"] == "High"
    with pytest.raises(sqlite3.DatabaseError):
        run(db_path, "DELETE FROM approval_snapshots")


def test_blocked_case_renders_and_cannot_be_approved(monkeypatch, tmp_path, presets):
    from streamlit.testing.v1 import AppTest
    from tests.test_app import APP

    monkeypatch.setenv("NEXUS_DB_PATH", str(tmp_path / "w.db"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    at = AppTest.from_file(APP, default_timeout=60).run()
    row = presets["SYN-SIG-WEAK"]
    label = next(o for o in at.selectbox(key="preset").options if o.startswith(row["signal_id"]))
    at.selectbox(key="preset").select(label).run()
    next(b for b in at.button if b.label == "Run read-only investigation").click().run()
    for page in ("Incident History", "Business Impact Analysis", "Validation Planning Center",
                 "Remediation Recommendation Center", "Human Approval Center"):
        at.radio(key="page").set_value(page).run()
        assert not at.exception, page
    at.selectbox(key="decision").select(APPROVED).run()
    for box in at.checkbox:
        box.check()
    at.run()
    assert at.button(key="record").disabled
