import pytest

from nexus.level2 import CHECKLIST, ApprovalLog, current_status

APPROVED = "Approved for Human Execution"


def test_approval_is_bound_to_package_version(tmp_path):
    log = ApprovalLog(tmp_path / "a.db")
    log.record("NX-1", APPROVED, "Asha", checklist=CHECKLIST, version="v1")
    assert current_status(log.history("NX-1"), "v1") == APPROVED
    assert current_status(log.history("NX-1"), "v2") == "Pending Review"


def test_approver_code_is_enforced(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_APPROVER_CODE", "s3cret")
    log = ApprovalLog(tmp_path / "a.db")
    with pytest.raises(ValueError):
        log.record("NX-1", "Rejected", "Asha", code="wrong")
    log.record("NX-1", "Rejected", "Asha", code="s3cret")
    assert len(log.history("NX-1")) == 1
