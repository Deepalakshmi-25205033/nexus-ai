"""Streamlit view for the Dataset Lab and Judge Demo."""
import pandas as pd
import streamlit as st

from nexus import lab
from nexus.agent import InvestigationAgent
from nexus.db import EvidenceRepository
from nexus.models import AbnormalSignal


def _dependencies(settings):
    with EvidenceRepository(settings.db_path) as repo:
        rows = repo.execute_read("SELECT downstream_asset_id, upstream_asset_id FROM dependencies").fetchall()
    return [(r[0], r[1]) for r in rows]


def _series(title, frame, windows=None):
    st.subheader(title)
    result = lab.detect(frame)
    st.line_chart(result.set_index("timestamp")[["value", "baseline"]])
    flagged = result["flagged"]
    a, b = st.columns(2)
    a.metric("Median, unflagged readings", "{:.2f}".format(result.loc[~flagged, "value"].median()))
    b.metric("Median, flagged readings", "{:.2f}".format(result.loc[flagged, "value"].median())
             if flagged.any() else "none")
    st.write("**Why readings were flagged**")
    st.markdown("\n".join("- " + line for line in lab.explain(result)) or "No reading crossed the threshold.")
    st.caption("A single metric shows that behaviour changed, not why. Root cause: UNKNOWN without logs.")
    return lab.evaluate(result, windows) if windows else None


def _what_if(settings, failed=None):
    st.subheader("What-if: service failure (SIMULATED, synthetic topology)")
    deps = _dependencies(settings)
    assets = sorted({a for pair in deps for a in pair})
    failed = failed or st.selectbox("Failed service", assets)
    st.dataframe(lab.what_if(deps, failed), hide_index=True, width="stretch")


def _compare():
    st.subheader("Synthetic vs real (computed now, same detector)")
    rows = {"Synthetic (injected faults)": lab.synthetic_dataset(), "Real (NAB EC2 latency)": lab.real_dataset()}
    table = {name: lab.evaluate(lab.detect(f), w) for name, (f, w) in rows.items()}
    st.dataframe(pd.DataFrame(table).astype(str), width="stretch")
    st.caption("Measures anomaly detection only, not root cause accuracy. Two series are not a benchmark.")


def _judge(settings):
    st.info("Demo only. Synthetic incident, public historical data and a simulation. Nothing is executed.")
    with EvidenceRepository(settings.db_path) as repo:
        row = repo.get_demo_signal("SYN-SIG-POOL")
    signal = AbnormalSignal(
        signal_id=row["signal_id"], asset_id=row["asset_id"], metric=row["metric"],
        observed_value=row["observed_value"], baseline_value=row["baseline_value"], unit=row["unit"],
        timestamp=row["ts"], description=row["description"], source="demo")
    report = InvestigationAgent(settings).investigate(signal).to_dict()
    st.subheader("1. Diagnosis (SYNTHETIC)")
    st.write("**{}** — confidence {:.0%}".format(report["root_cause"]["title"], report["confidence"]["score"]))
    st.write(report["root_cause"]["summary"])
    st.caption("Evidence: " + ", ".join(report["root_cause"]["evidence_ids"]))
    st.write("Case {} saved. Select it in Human Approval Center to review and download the PDF.".format(
        report["case_id"]))
    _what_if(settings, "DB-01")
    _series("3. Real public data (NAB)", *lab.real_dataset())
    _compare()


def show_lab(settings):
    st.header("Dataset Lab")
    judge, data, sim, perf = st.tabs(["Judge Demo", "Datasets", "What-if", "Evaluation"])
    with judge:
        if st.button("Run Judge Demo", type="primary"):
            _judge(settings)
    with data:
        upload = st.file_uploader("CSV or JSON with timestamp and value (max 2 MB)", type=["csv", "json"])
        try:
            if upload:
                _series("Uploaded data (unlabelled)", lab.load_upload(upload.getvalue(), upload.name))
            else:
                _series("Real public data: NAB EC2 request latency", *lab.real_dataset())
        except ValueError as exc:
            st.error(str(exc))
    with sim:
        _what_if(settings)
    with perf:
        _compare()
