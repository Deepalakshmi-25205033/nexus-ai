"""Streamlit view for the Dataset Lab and Judge Demo."""

import pandas as pd
import streamlit as st

from nexus import lab
from nexus.agent import InvestigationAgent
from nexus.db import EvidenceRepository
from nexus.models import AbnormalSignal


def _dependencies(settings):
    with EvidenceRepository(settings.db_path) as repo:
        rows = repo.execute_read(
            "SELECT downstream_asset_id, upstream_asset_id FROM dependencies"
        ).fetchall()

    return [(r[0], r[1]) for r in rows]


def _series(title, frame, windows=None):
    st.subheader(title)

    result = lab.detect(frame)

    st.line_chart(
        result.set_index("timestamp")[["value", "baseline"]]
    )

    flagged = result["flagged"]

    a, b = st.columns(2)

    a.metric(
        "Median, unflagged readings",
        "{:.2f}".format(
            result.loc[~flagged, "value"].median()
        )
    )

    b.metric(
        "Median, flagged readings",
        "{:.2f}".format(
            result.loc[flagged, "value"].median()
        ) if flagged.any() else "none"
    )

    st.write("**Why readings were flagged**")

    st.markdown(
        "\n".join("- " + line for line in lab.explain(result))
        or "No reading crossed the threshold."
    )

    st.caption(
        "A single metric shows that behaviour changed, "
        "not why. Root cause: UNKNOWN without logs."
    )

    return lab.evaluate(result, windows) if windows else None


def _what_if(settings, failed=None):
    st.subheader(
        "What-if: service failure (SIMULATED, synthetic topology)"
    )

    deps = _dependencies(settings)
    assets = sorted({a for pair in deps for a in pair})

    if not assets:
        st.warning("No dependency data available.")
        return

    failed = failed or st.selectbox("Failed service", assets)

    st.dataframe(
        lab.what_if(deps, failed),
        hide_index=True,
        width="stretch"
    )


def _investigate_nab(settings, frame):
    st.divider()

    st.subheader("Investigate NAB Anomaly with NEXUS AI")

    result = lab.detect(frame)

    candidates = result[
        result["flagged"] & result["baseline"].notna()
    ].nlargest(50, "score")

    if candidates.empty:
        st.info("No usable anomalies detected.")
        return

    selected = st.selectbox(
        "Select detected anomaly",
        candidates.index.tolist(),
        format_func=lambda i: (
            "{} | Value: {:.3f} | Score: {:.2f}".format(
                candidates.loc[i, "timestamp"],
                candidates.loc[i, "value"],
                candidates.loc[i, "score"]
            )
        )
    )

    if st.button(
        "Investigate with NEXUS AI",
        type="primary"
    ):
        row = candidates.loc[selected]

        signal = AbnormalSignal(
            signal_id=(
                "NAB-EC2-"
                + pd.Timestamp(row["timestamp"]).strftime(
                    "%Y%m%dT%H%M%S"
                )
            ),
            asset_id="NAB-EC2",
            metric="ec2_request_latency",
            observed_value=float(row["value"]),
            baseline_value=float(row["baseline"]),
            unit="dataset units",
            timestamp=pd.Timestamp(
                row["timestamp"]
            ).isoformat(),
            description=(
                "Anomaly detected from Numenta NAB public "
                "EC2 request latency dataset. "
                "Robust score: {:.2f}".format(row["score"])
            ),
            source="NAB public dataset"
        )

        with st.spinner("NEXUS AI is investigating..."):
            report = InvestigationAgent(
                settings
            ).investigate(signal).to_dict()

        st.subheader("Investigation Result")

        st.write("**Verdict:**", report["verdict"])

        st.write(
            "**Root Cause:**",
            report["root_cause"]["title"]
        )

        st.write(report["root_cause"]["summary"])

        st.write("**Evidence:**")
        st.write(report["root_cause"]["evidence_ids"])

        if report["limitations"]:
            st.warning("Investigation limitations")

            for item in report["limitations"]:
                st.write("- " + item)

        st.caption(
            "NAB provides time-series data only. "
            "Root cause requires additional operational evidence."
        )


def _compare():
    st.subheader(
        "Synthetic vs real (computed now, same detector)"
    )

    rows = {
        "Synthetic (injected faults)": lab.synthetic_dataset(),
        "Real (NAB EC2 latency)": lab.real_dataset()
    }

    table = {
        name: lab.evaluate(lab.detect(frame), windows)
        for name, (frame, windows) in rows.items()
    }

    st.dataframe(
        pd.DataFrame(table).astype(str),
        width="stretch"
    )

    st.caption(
        "Measures anomaly detection only, not root cause accuracy. "
        "Two series are not a benchmark."
    )


def _judge(settings):
    st.info(
        "Demo only. Synthetic incident, public historical data "
        "and a simulation. Nothing is executed."
    )

    with EvidenceRepository(settings.db_path) as repo:
        row = repo.get_demo_signal("SYN-SIG-POOL")

    signal = AbnormalSignal(
        signal_id=row["signal_id"],
        asset_id=row["asset_id"],
        metric=row["metric"],
        observed_value=row["observed_value"],
        baseline_value=row["baseline_value"],
        unit=row["unit"],
        timestamp=row["ts"],
        description=row["description"],
        source="demo"
    )

    report = InvestigationAgent(
        settings
    ).investigate(signal).to_dict()

    st.subheader("1. Diagnosis (SYNTHETIC)")

    st.write(
        "**{}** — confidence {:.0%}".format(
            report["root_cause"]["title"],
            report["confidence"]["score"]
        )
    )

    st.write(report["root_cause"]["summary"])

    st.caption(
        "Evidence: "
        + ", ".join(report["root_cause"]["evidence_ids"])
    )

    st.write(
        "Case {} saved. Select it in Human Approval Center "
        "to review and download the PDF.".format(
            report["case_id"]
        )
    )

    _what_if(settings, "DB-01")

    _series(
        "3. Real public data (NAB)",
        *lab.real_dataset()
    )

    _compare()


def show_lab(settings):
    st.header("Dataset Lab")

    judge, data, sim, perf = st.tabs(
        ["Judge Demo", "Datasets", "What-if", "Evaluation"]
    )

    with judge:
        if st.button("Run Judge Demo", type="primary"):
            _judge(settings)

    with data:
        upload = st.file_uploader(
            "CSV or JSON with timestamp and value (max 2 MB)",
            type=["csv", "json"]
        )

        try:
            if upload:
                frame = lab.load_upload(
                    upload.getvalue(),
                    upload.name
                )

                _series(
                    "Uploaded data (unlabelled)",
                    frame
                )

            else:
                frame, windows = lab.real_dataset()

                _series(
                    "Real public data: NAB EC2 request latency",
                    frame,
                    windows
                )

                _investigate_nab(settings, frame)

        except ValueError as exc:
            st.error(str(exc))

    with sim:
        _what_if(settings)

    with perf:
        _compare()
