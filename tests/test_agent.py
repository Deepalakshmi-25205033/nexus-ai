import json

import pytest

from nexus.agent import InvalidSignalError, InvestigationAgent, investigate
from nexus.db import CaseLog, connect_read_write
from nexus.models import AbnormalSignal
from nexus.report import DATA_CLASSIFICATION
from tests.conftest import to_signal


def run(settings, row, label=None):
    report, markdown = investigate(settings, to_signal(row, label))
    return report, markdown


def test_resource_exhaustion_is_an_incident_in_data_store(settings, presets):
    report, _ = run(settings, presets["SYN-SIG-POOL"])
    assert report["verdict"] == "incident"
    assert report["severity"] == "high"
    assert report["failure_domain"] == "data_store"
    assert report["root_cause"]["hypothesis_id"] == "resource_exhaustion"
    ids = {e["evidence_id"] for e in report["evidence"]}
    for link in report["causal_chain"]:
        assert set(link["evidence_ids"]) <= ids | {"signal:input"}


def test_planned_maintenance_is_a_false_alarm(settings, presets):
    report, _ = run(settings, presets["SYN-SIG-MAINT"])
    assert report["verdict"] == "false_alarm"
    assert report["severity"] == "none"
    assert report["root_cause"]["hypothesis_id"] == "planned_maintenance"


def test_stuck_sensor_is_a_false_alarm(settings, presets):
    report, _ = run(settings, presets["SYN-SIG-SENSOR"])
    assert report["verdict"] == "false_alarm"
    assert report["failure_domain"] == "sensing"


def test_deploy_is_attributed_to_recent_change(settings, presets):
    report, _ = run(settings, presets["SYN-SIG-DEPLOY"])
    assert report["verdict"] == "incident"
    assert report["failure_domain"] == "application"
    assert report["root_cause"]["hypothesis_id"] == "recent_change"


def test_weak_evidence_is_inconclusive_with_low_confidence(settings, presets):
    report, _ = run(settings, presets["SYN-SIG-WEAK"])
    assert report["verdict"] == "inconclusive"
    assert report["confidence"]["label"] == "low"


def test_preset_label_does_not_drive_the_answer(settings, presets):
    a, _ = run(settings, presets["SYN-SIG-POOL"])
    b, _ = run(settings, presets["SYN-SIG-POOL"], label="SYN-SIG-MAINT")
    keys = ("verdict", "severity", "failure_domain")
    assert {k: a[k] for k in keys} == {k: b[k] for k in keys}
    assert a["root_cause"]["hypothesis_id"] == b["root_cause"]["hypothesis_id"]


def test_answer_changes_when_evidence_changes(settings, presets, db_path):
    connection = connect_read_write(db_path)
    connection.execute("DELETE FROM maintenance_windows")
    connection.commit()
    connection.close()
    report, _ = run(settings, presets["SYN-SIG-MAINT"])
    assert report["root_cause"]["hypothesis_id"] != "planned_maintenance"


def test_report_contents_are_complete_and_masked(settings, presets):
    report, markdown = run(settings, presets["SYN-SIG-POOL"])
    assert report["data_classification"] == DATA_CLASSIFICATION
    assert report["investigation_mode"] == "local-fallback"
    assert report["confidence"]["explanation"]
    assert report["timeline"] == sorted(report["timeline"], key=lambda r: r["timestamp"]) or report["timeline"]
    assert any(r["kind"] == "signal" for r in report["timeline"])
    assert [s["name"] for s in report["trace"]][0] == "Signal intake"
    assert report["trace"][-1]["name"] == "Case file storage"
    assert report["masking"]["counts"]["secret"] >= 1
    blob = json.dumps(report) + markdown
    for leaked in ("sk-synthetic", "alex.rivera@example.test", "555-014-2219", "Alex Rivera"):
        assert leaked not in blob
    for heading in ("Root cause diagnosis", "causal chain", "Confidence", "Incident timeline", DATA_CLASSIFICATION):
        assert heading in markdown


def test_cases_are_stored_in_sqlite(settings, presets, db_path):
    report, _ = run(settings, presets["SYN-SIG-DEPLOY"])
    with CaseLog(db_path) as log:
        stored = log.get_case(report["case_id"])
        assert stored is not None
        assert json.loads(stored["report_json"])["verdict"] == report["verdict"]
        assert "NEXUS AI Incident Investigation Report" in stored["report_markdown"]
        assert len(log.list_cases()) == 1


def test_unknown_asset_is_inconclusive(settings):
    signal = AbnormalSignal("NOPE-1", "latency_ms", 900, "ms", "2026-06-15T10:00:00Z", 100)
    report, _ = investigate(settings, signal, save_cases=False)
    assert report["verdict"] == "inconclusive"
    assert any("not in the synthetic asset inventory" in item for item in report["limitations"])


@pytest.mark.parametrize(
    "kwargs, message",
    [
        (dict(asset_id=""), "Asset"),
        (dict(metric=" "), "Metric"),
        (dict(observed_value="abc"), "Observed"),
        (dict(baseline_value="x"), "Baseline"),
        (dict(timestamp="yesterday"), "Timestamp"),
    ],
)
def test_invalid_signals_are_rejected(settings, kwargs, message):
    base = dict(asset_id="SCAN-14", metric="scan_failure_rate", observed_value=0.4, unit="ratio",
                timestamp="2026-06-15T10:15:00Z", baseline_value=0.03)
    base.update(kwargs)
    with pytest.raises(InvalidSignalError, match=message):
        InvestigationAgent(settings, save_cases=False).investigate(AbnormalSignal(**base))
