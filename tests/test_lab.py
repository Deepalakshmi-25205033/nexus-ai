import pytest

from nexus import lab


def test_upload_validation_and_masking():
    rows = "".join("2026-01-01T00:{:02d}:00Z,{},a@b.com\n".format(i, i) for i in range(30))
    frame = lab.load_upload(("timestamp,value,owner\n" + rows).encode(), "x.csv")
    assert len(frame) == 30 and "a@b.com" not in frame.to_string()
    with pytest.raises(ValueError):
        lab.load_upload(b"a,b\n1,2", "x.csv")
    with pytest.raises(ValueError):
        lab.load_upload(b"not json", "x.json")


def test_metrics_are_calculated():
    frame, windows = lab.synthetic_dataset()
    scores = lab.evaluate(lab.detect(frame), windows)
    assert scores["windows_detected"] == "3/3" and 0 < scores["point_precision"] <= 1
    assert lab.evaluate(lab.detect(*[lab.real_dataset()[0]]), [])["point_recall"] is None


def test_what_if():
    table = lab.what_if([("B", "A"), ("C", "B"), ("D", "E")], "A").set_index("asset")["after"]
    assert (table["A"], table["C"], table["D"]) == ("Failed", "At risk", "No path")


def test_judge_demo_runs(settings, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("NEXUS_DB_PATH", str(settings.db_path))
    app = AppTest.from_file("../app.py", default_timeout=90).run()
    app.sidebar.radio(key="page").set_value("Dataset Lab").run()
    next(b for b in app.button if b.label == "Run Judge Demo").click().run()
    assert not app.exception and not app.error
