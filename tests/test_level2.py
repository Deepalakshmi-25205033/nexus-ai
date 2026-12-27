import pytest

from nexus.agent import investigate
from nexus.level2 import ApprovalLog, build_plan, package_markdown, package_pdf
from tests.conftest import to_signal


def test_every_preset_gives_traceable_plan_and_package(settings, presets):
    for row in presets.values():
        report, _ = investigate(settings, to_signal(row))
        plan = build_plan(report)
        known = {e["evidence_id"] for e in report["evidence"]} | {"signal:input"}
        assert plan["advisory_only"]
        assert all(set(r["evidence_ids"]) <= known for r in plan["recommendations"])
        assert plan["risk"]["score"] == sum(plan["risk"]["factors"].values())
        assert package_pdf(package_markdown(report, plan, [])).startswith(b"%PDF")


def test_approval_history_persists_and_validates(db_path):
    log = ApprovalLog(db_path)
    assert log.status("c1") == "Pending Review"
    log.record("c1", "Rejected", "Asha", "mail me at a@b.com")
    log.record("c1", "Needs Revision", "Asha")
    history = ApprovalLog(db_path).history("c1")
    assert len(history) == 2 and "a@b.com" not in history[0]["comment"]
    assert log.status("c1") == "Needs Revision"
    with pytest.raises(ValueError):
        log.record("c1", "Executed", "Asha")
    with pytest.raises(ValueError):
        log.record("c1", "Rejected", " ")
