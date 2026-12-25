import json
from dataclasses import replace
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

from nexus.agent import investigate
from nexus.level2 import build_plan
from nexus.recommend import gemini_recommend
from nexus.sections import PAGES, build_sections, dependency_dot, exports
from tests.conftest import to_signal
from tests.test_app import APP

NONE = {"status": "not requested", "items": [], "error": ""}


def test_all_scenarios_export_every_section(settings, presets):
    assert len(presets) == 11
    for row in presets.values():
        report, _ = investigate(settings, to_signal(row))
        sections = build_sections(report, build_plan(report), [], NONE)
        assert set(sections) == set(PAGES)
        for name, body in sections.items():
            out = exports(name, body, report["case_id"])
            assert "NOT REAL PRODUCTION DATA" in out["md"]
            assert json.loads(out["json"])["section"] == name
            assert out["pdf"].startswith(b"%PDF")
        if row["signal_id"] == "SYN-SIG-POOL":
            assert "->" in dependency_dot(report)


def test_gemini_accepts_only_cited_evidence(settings, presets):
    report, _ = investigate(settings, to_signal(presets["SYN-SIG-POOL"]))

    def client(ids):
        text = json.dumps({"recommendations": [{"action": "Check pool", "evidence_ids": ids}]})
        return SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_: SimpleNamespace(text=text)))

    good = report["evidence"][0]["evidence_id"]
    assert gemini_recommend(settings, report, client([good]))["status"] == "accepted"
    assert gemini_recommend(settings, report, client(["made-up"]))["status"] == "failed"
    assert gemini_recommend(replace(settings, gemini_api_key=""), report)["status"] == "skipped"


def test_every_page_renders(monkeypatch, tmp_path):
    monkeypatch.setenv("NEXUS_DB_PATH", str(tmp_path / "p.db"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.selectbox(key="preset").select("SYN-SIG-POOL · SCAN-14 · scan_failure_rate").run()
    [b for b in at.button if b.label == "Run read-only investigation"][0].click().run()
    for page in PAGES:
        at.radio(key="page").set_value(page).run()
        assert not at.exception, page
    at.radio(key="page").set_value("Remediation Recommendation Center").run()
    at.button(key="ai").click().run()
    assert at.warning
    at.radio(key="page").set_value("Validation Planning Center").run()
    assert len(at.checkbox) >= 5
    at.radio(key="page").set_value("Human Approval Center").run()
    at.selectbox(key="decision").select("Approved for Human Execution").run()
    assert at.button(key="record").disabled
    for box in at.checkbox:
        box.check()
    at.text_input(key="who").input("Tester")
    at.run()
    at.button(key="record").click().run()
    assert not at.exception
    assert any("Approved for Human Execution by Tester" in m.value for m in at.markdown)
