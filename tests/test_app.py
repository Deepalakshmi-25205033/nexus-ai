from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def test_dashboard_runs_an_investigation(monkeypatch, tmp_path):
    monkeypatch.setenv("NEXUS_DB_PATH", str(tmp_path / "app.db"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    assert "SYNTHETIC & PUBLIC DATASET ANALYSIS" in "".join(m.value for m in at.markdown)
    assert "NOT LIVE PRODUCTION DATA" in "".join(m.value for m in at.markdown)   
    assert "NOT LIVE PRODUCTION DATA" in "".join(m.value for m in at.markdown)
    at.selectbox(key="preset").select("SYN-SIG-POOL · SCAN-14 · scan_failure_rate").run()
    assert at.text_input(key="f_metric").value == "scan_failure_rate"
    submit = [b for b in at.button if b.label == "Run read-only investigation"][0]
    submit.click().run()
    assert not at.exception
    report = at.session_state["last_report"]
    assert report["verdict"] == "incident"
    assert report["failure_domain"] == "data_store"
    assert (tmp_path / "app.db").exists()
