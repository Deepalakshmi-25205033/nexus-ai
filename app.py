"""NEXUS AI – Intelligent Incident Detection and Root Cause Diagnosis Agent (Level 1).

Run with:  streamlit run app.py
"""

import json

import pandas as pd
import streamlit as st

from nexus import __version__
from nexus.level2 import STATUSES, ApprovalLog, build_plan, package_markdown, package_pdf
from nexus.agent import InvalidSignalError, InvestigationAgent
from nexus.config import load_settings
from nexus.db import EVIDENCE_TABLES, CaseLog, EvidenceRepository
from nexus.models import AbnormalSignal
from nexus.report import DATA_CLASSIFICATION, report_to_markdown
from nexus.seed import ensure_database, seed_database

st.set_page_config(page_title="NEXUS AI – Incident Investigation", layout="wide")

MANUAL = "Manual entry"
VERDICT_STYLE = {
    "incident": ("#B03A2E", "#FDEDEC", "INCIDENT"),
    "false_alarm": ("#0B6E4F", "#E8F6EF", "FALSE ALARM"),
    "inconclusive": ("#9A7D0A", "#FEF9E7", "INCONCLUSIVE"),
}
SEVERITY_COLOR = {"critical": "#922B21", "high": "#CA6F1E", "medium": "#B7950B", "low": "#1F618D", "none": "#566573"}

st.markdown(
    """
<style>
.nx-banner {background:#FDEBD0;border:1px solid #E59866;color:#873600;font-weight:700;
  text-align:center;padding:.6rem 1rem;border-radius:10px;letter-spacing:.04em;margin-bottom:.6rem;}
.nx-title {color:#0B6E4F !important;font-size:2.8rem !important;font-weight:800 !important;margin:.2rem 0 0 0;line-height:1.15;}
.nx-sub {color:#566573 !important;font-size:1.1rem !important;margin-bottom:.8rem;}
.nx-card {border-radius:12px;padding:.9rem 1rem;border:1px solid #D5DBDB;background:#FFFFFF;height:100%;}
.nx-card .k {font-size:.78rem;color:#566573;text-transform:uppercase;letter-spacing:.06em;}
.nx-card .v {font-size:1.35rem;font-weight:700;margin-top:.15rem;}
.nx-verdict {border-radius:12px;padding:.9rem 1.1rem;font-weight:700;font-size:1.15rem;margin:.4rem 0 .8rem 0;}
.nx-chain {border-left:4px solid #0B6E4F;background:#FFFFFF;padding:.55rem .8rem;margin:.35rem 0;border-radius:0 8px 8px 0;}
.nx-chain code {font-size:.78rem;}
</style>
""",
    unsafe_allow_html=True,
)


def get_settings():
    settings = load_settings()
    ensure_database(settings.db_path)
    return settings


def load_reference(settings):
    with EvidenceRepository(settings.db_path) as repo:
        presets = repo.list_demo_signals()
        assets = repo.list_assets()
        counts = {table: repo.count_rows(table) for table in EVIDENCE_TABLES}
    return presets, assets, counts


def apply_preset(presets):
    choice = st.session_state.get("preset", MANUAL)
    preset = next((p for p in presets if _preset_label(p) == choice), None)
    if preset is None:
        st.session_state["f_label"] = None
        return
    st.session_state.update(
        f_label=preset["signal_id"],
        f_asset=preset["asset_id"],
        f_metric=preset["metric"],
        f_unit=preset["unit"],
        f_observed=float(preset["observed_value"]),
        f_baseline="" if preset["baseline_value"] is None else str(preset["baseline_value"]),
        f_ts=preset["ts"],
        f_desc=preset["description"],
    )


def _preset_label(p):
    return "{id} · {asset} · {metric}".format(id=p["signal_id"], asset=p["asset_id"], metric=p["metric"])


def card(label, value, color="#1C2833"):
    st.markdown(
        '<div class="nx-card"><div class="k">{l}</div><div class="v" style="color:{c}">{v}</div></div>'.format(
            l=label, v=value, c=color
        ),
        unsafe_allow_html=True,
    )


def download_buttons(report, markdown, key):
    case_id = report["case_id"]
    c1, c2, c3 = st.columns(3)
    c1.download_button(
        "Download JSON report",
        data=json.dumps(report, indent=2, ensure_ascii=False).encode("utf-8"),
        file_name="{c}.json".format(c=case_id),
        mime="application/json",
        key="json-" + key,
        width="stretch",
    )
    c2.download_button(
        "Download readable report (.md)",
        data=markdown.encode("utf-8"),
        file_name="{c}.md".format(c=case_id),
        mime="text/markdown",
        key="md-" + key,
        width="stretch",
    )
    c3.download_button(
        "Download readable report (.txt)",
        data=markdown.encode("utf-8"),
        file_name="{c}.txt".format(c=case_id),
        mime="text/plain",
        key="txt-" + key,
        width="stretch",
    )


def render_report(report, markdown, key):
    fg, bg, label = VERDICT_STYLE.get(report["verdict"], ("#1C2833", "#EAEDED", report["verdict"].upper()))
    st.markdown(
        '<div class="nx-verdict" style="color:{fg};background:{bg};border:1px solid {fg}">'
        "{label} — {title} &nbsp;·&nbsp; case {case}</div>".format(
            fg=fg, bg=bg, label=label, title=report["root_cause"]["title"], case=report["case_id"]
        ),
        unsafe_allow_html=True,
    )
    conf = report["confidence"]
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        card("Detection", label, fg)
    with c2:
        card("Severity", report["severity"].upper(), SEVERITY_COLOR.get(report["severity"], "#1C2833"))
    with c3:
        card("Failure domain", report["failure_domain"].replace("_", " "))
    with c4:
        card("Confidence", "{s:.0%} ({l})".format(s=conf["score"], l=conf["label"]))
    st.caption(
        "Mode: {m} · Analyst: {a} · {c}".format(
            m=report["investigation_mode"], a=report["analyst"], c=report["data_classification"]
        )
    )

    left, right = st.columns([3, 2])
    with left:
        st.subheader("Root cause diagnosis")
        st.markdown("**{t}**".format(t=report["root_cause"]["title"]))
        st.write(report["root_cause"]["summary"])
        st.subheader("Evidence-backed causal chain")
        for link in report["causal_chain"]:
            st.markdown(
                '<div class="nx-chain"><b>{n}.</b> {ts}{s}<br><code>evidence: {ids}</code></div>'.format(
                    n=link["order"],
                    ts=("<b>" + link["timestamp"] + "</b> — ") if link.get("timestamp") else "",
                    s=_html(link["summary"]),
                    ids=", ".join(link["evidence_ids"]),
                ),
                unsafe_allow_html=True,
            )
    with right:
        st.subheader("Confidence")
        st.progress(min(1.0, float(conf["score"])), text="{s:.2f} – {l}".format(s=conf["score"], l=conf["label"]))
        for line in conf["explanation"]:
            st.markdown("- " + line)
        st.caption("Method: " + conf["method"])
        st.subheader("Severity")
        st.write(report["severity_explanation"])
        anomaly = report.get("anomaly") or {}
        if anomaly:
            st.caption("Deviation check: " + anomaly.get("note", ""))

    st.subheader("AI analyst review")
    review = report.get("ai_review") or {}
    if review.get("status") == "accepted":
        st.success(review["narrative"])
        st.caption(
            "Gemini {m} · agrees with evidence engine: {a} · cited: {c}".format(
                m=review.get("model"),
                a="yes" if review.get("agrees_with_engine") else "no",
                c=", ".join(review.get("cited_evidence_ids", [])),
            )
        )
        for item in review.get("concerns", []):
            st.markdown("- Concern: " + item)
        for item in review.get("next_checks", []):
            st.markdown("- Next read-only check: " + item)
    else:
        st.info(
            "Local evidence-based engine result ({s}). {e}".format(
                s=review.get("status", "skipped"), e=review.get("error") or ""
            )
        )

    tabs = st.tabs(["Incident timeline", "Retrieved evidence", "Hypotheses ruled out", "Masking & limits", "Agent trace"])
    with tabs[0]:
        timeline = pd.DataFrame(report["timeline"])
        if not timeline.empty:
            st.dataframe(
                timeline[["timestamp", "phase", "kind", "asset_id", "evidence_id", "in_causal_chain", "description"]],
                hide_index=True,
                width="stretch",
            )
    with tabs[1]:
        evidence = pd.DataFrame(
            [{k: v for k, v in item.items() if k != "attributes"} for item in report["evidence"]]
        )
        st.caption("{n} records retrieved read-only and masked.".format(n=len(report["evidence"])))
        if not evidence.empty:
            st.dataframe(evidence, hide_index=True, width="stretch")
    with tabs[2]:
        st.dataframe(pd.DataFrame(report["ruled_out"]), hide_index=True, width="stretch")
    with tabs[3]:
        counts = report["masking"]["counts"]
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Secrets masked", counts.get("secret", 0))
        m2.metric("Emails masked", counts.get("email", 0))
        m3.metric("Phones masked", counts.get("phone", 0))
        m4.metric("Names masked", counts.get("name", 0))
        st.caption(report["masking"]["note"])
        st.markdown("**Limitations**")
        for item in report["limitations"]:
            st.markdown("- " + item)
    with tabs[4]:
        for i, step in enumerate(report["trace"], start=1):
            st.markdown("**{i}. {n}** — {d}".format(i=i, n=step["name"], d=step["detail"]))

    st.subheader("Autonomous AI investigation")

    planner = review.get("planner", {})
    usage = review.get("usage_summary", {})

    if planner:
        st.write("Planner status:", planner.get("status"))

        trace = planner.get("investigation_trace", [])

        if trace:
            st.dataframe(
                pd.DataFrame(trace),
                hide_index=True,
                width="stretch",
            )
    else:
        st.info("No autonomous planner data available.")

    st.subheader("Model and tool usage")

    c1, c2, c3 = st.columns(3)

    c1.metric(
        "Model calls",
        usage.get("total_model_calls", "Unknown"),
    )

    c2.metric(
        "Tool calls",
        usage.get("planner_tool_calls", "Unknown"),
    )

    c3.metric(
        "Known tokens",
        usage.get("known_total_tokens", "Unknown"),
    )

    st.caption(
        "Model: " + str(usage.get("model", "Unknown"))
    )

    if not usage.get("token_usage_complete", False):
        st.warning("Complete token usage is unavailable.")

    with st.expander("Usage declaration"):
        st.json(usage)


    st.subheader("Download report")
    download_buttons(report, markdown, key)


def level2_section(settings, report, key):
    st.subheader("Response planning (advisory only)")
    if report["verdict"] and report["root_cause"]["hypothesis_id"] == "insufficient_evidence":
        st.warning("Evidence is insufficient. Treat this plan as a list of next checks.")
    plan = build_plan(report)
    case_id = report["case_id"]
    log = ApprovalLog(settings.db_path)
    rec, risk, checks, approval = st.tabs(["Recommendations", "Risk and impact", "Validation and rollback", "Approval"])
    with rec:
        st.dataframe(pd.DataFrame(plan["recommendations"]), hide_index=True, width="stretch")
        for note in plan["limitations"]:
            st.caption(note)
    with risk:
        st.metric("Rule-based risk", "{level} ({score}/12)".format(**plan["risk"]))
        st.caption(plan["risk"]["method"])
        st.json({"factors": plan["risk"]["factors"], "impact": plan["impact"]})
    with checks:
        st.markdown("**Validation**")
        for i, step in enumerate(plan["validation"]):
            st.checkbox(step, key="v-{k}-{i}".format(k=key, i=i))
        st.markdown("**Rollback considerations**\n\n" + "\n".join("- " + s for s in plan["rollback"]))
    with approval:
        st.info("A decision is only recorded. NEXUS never executes an action.")
        reviewer = st.text_input("Reviewer name", key="who-" + key)
        status = st.selectbox("Decision", STATUSES, key="st-" + key)
        comment = st.text_area("Comment", key="cm-" + key)
        if st.button("Record decision", key="rec-" + key):
            try:
                log.record(case_id, status, reviewer, comment)
            except ValueError as exc:
                st.error(str(exc))
        st.write("Current status: **{s}**".format(s=log.status(case_id)))
        history = log.history(case_id)
        if history:
            st.dataframe(pd.DataFrame(history), hide_index=True, width="stretch")
        package = package_markdown(report, plan, history)
        st.download_button("Download package (.md)", package, case_id + "-approval.md", key="pm-" + key)
        st.download_button("Download package (.json)",
                           json.dumps({"report": report, "plan": plan, "approvals": history}, indent=2, ensure_ascii=False),
                           case_id + "-approval.json", key="pj-" + key)
        st.download_button("Download package (.pdf)", package_pdf(package), case_id + "-approval.pdf",
                           key="pp-" + key)


def _html(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def sidebar(settings, counts):
    with st.sidebar:
        st.markdown("### NEXUS AI")
        st.caption("Level 1 · v{v}".format(v=__version__))
        st.markdown("#### Analyst mode")
        if settings.gemini_api_key:
            st.success(
                "Gemini configured ({m}). Gemini reviews the evidence engine result; "
                "the local engine is used if Gemini fails.".format(m=settings.gemini_model)
            )
        else:
            st.info("Gemini key not set. Using the local evidence-based engine.")
        st.markdown("#### Safety controls")
        st.markdown(
            "- Evidence DB opened read-only (`mode=ro`)\n"
            "- SELECT-only SQL authorizer\n"
            "- Secrets & personal data masked\n"
            "- Only the case log is written"
        )
        st.markdown("#### Synthetic evidence store")
        st.dataframe(
            pd.DataFrame({"table": list(counts), "rows": list(counts.values())}),
            hide_index=True,
            width="stretch",
        )
        if st.button("Reset synthetic demo database", width="stretch"):
            seed_database(settings.db_path)
            for key in ("last_report", "last_markdown"):
                st.session_state.pop(key, None)
            st.toast("Synthetic database rebuilt. Case history cleared.")
            st.rerun()


def investigate_tab(settings, presets, assets):
    st.subheader("Abnormal signal")
    options = [MANUAL] + [_preset_label(p) for p in presets]
    if "preset" not in st.session_state:
        st.session_state["preset"] = options[1] if len(options) > 1 else MANUAL
        apply_preset(presets)
    st.selectbox(
        "Load a synthetic demo signal (the preset label is never used to choose the answer)",
        options,
        key="preset",
        on_change=apply_preset,
        args=(presets,),
    )
    asset_ids = [a["asset_id"] for a in assets]
    names = {a["asset_id"]: "{i} – {n} ({d})".format(i=a["asset_id"], n=a["name"], d=a["domain"]) for a in assets}
    for key, default in (
        ("f_asset", asset_ids[0] if asset_ids else ""),
        ("f_metric", ""),
        ("f_unit", ""),
        ("f_observed", 0.0),
        ("f_baseline", ""),
        ("f_ts", "2026-06-15T10:15:00Z"),
        ("f_desc", ""),
    ):
        st.session_state.setdefault(key, default)

    with st.form("signal_form", border=True):
        c1, c2, c3 = st.columns(3)
        c1.selectbox("Asset", asset_ids, key="f_asset", format_func=lambda i: names.get(i, i))
        c2.text_input("Metric", key="f_metric")
        c3.text_input("Unit", key="f_unit")
        c4, c5, c6 = st.columns(3)
        c4.number_input("Observed value", key="f_observed", format="%.4f")
        c5.text_input("Baseline value (optional)", key="f_baseline")
        c6.text_input("Timestamp (UTC, ISO-8601)", key="f_ts")
        st.text_area("Description", key="f_desc", height=80)
        submitted = st.form_submit_button("Run read-only investigation", type="primary", width="stretch")

    if submitted:
        baseline_text = str(st.session_state["f_baseline"]).strip()
        signal = AbnormalSignal(
            asset_id=st.session_state["f_asset"],
            metric=st.session_state["f_metric"],
            observed_value=st.session_state["f_observed"],
            unit=st.session_state["f_unit"],
            timestamp=st.session_state["f_ts"],
            baseline_value=baseline_text if baseline_text else None,
            description=st.session_state["f_desc"],
            source="preset" if st.session_state.get("f_label") else "manual",
            signal_id=st.session_state.get("f_label"),
        )
        try:
            with st.spinner("Investigating with read-only evidence access..."):
                report = InvestigationAgent(settings).investigate(signal).to_dict()
        except InvalidSignalError as exc:
            st.error(str(exc))
        else:
            st.session_state["last_report"] = report
            st.session_state["last_markdown"] = report_to_markdown(report)

    if st.session_state.get("last_report"):
        st.divider()
        render_report(st.session_state["last_report"], st.session_state["last_markdown"], "current")
        level2_section(settings, st.session_state["last_report"], "current")


def history_tab(settings):
    with CaseLog(settings.db_path) as log:
        cases = [
            {k: v.replace("NOT REAL INCIDENT DATA", "NOT REAL PRODUCTION DATA") if isinstance(v, str) else v
             for k, v in dict(row).items()}
            for row in log.list_cases(limit=100)
        ]
    if not cases:
        st.info("No investigations stored yet. Run one from the Investigate tab.")
        return
    rows = []
    for case in cases:
        report = json.loads(case["report_json"])
        rows.append(
            {
                "case_id": case["case_id"],
                "created_at": case["created_at"],
                "asset": report["signal"]["asset_id"],
                "metric": report["signal"]["metric"],
                "verdict": report["verdict"],
                "severity": report["severity"],
                "failure_domain": report["failure_domain"],
                "root_cause": report["root_cause"]["title"],
                "confidence": report["confidence"]["score"],
                "mode": report["investigation_mode"],
            }
        )
    st.caption("{n} case(s) stored in SQLite table investigation_cases.".format(n=len(rows)))
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    chosen = st.selectbox("Open a stored case", [r["case_id"] for r in rows])
    case = next(c for c in cases if c["case_id"] == chosen)
    render_report(json.loads(case["report_json"]), case["report_markdown"], "hist-" + chosen)
    level2_section(settings, json.loads(case["report_json"]), "hist-" + chosen)


def how_it_works_tab():
    st.markdown(
        """
**Agent workflow** (`nexus/agent.py`, reusable for any signal):

1. **Signal intake** – validates asset, metric, numbers and the UTC timestamp; masks the description.
2. **Evidence collection (read-only)** – queries logs, events, metrics, change records, maintenance windows
   and dependencies for the asset, its parents, and up to two upstream dependency hops inside a time window.
3. **Sensitive data masking** – secrets, emails, phone numbers and personal names are redacted before
   reasoning, display, storage, or any model call.
4. **Anomaly check** – measures deviation from the supplied baseline.
5. **Hypothesis scoring** – six generic hypotheses (planned maintenance, telemetry nuisance, resource exhaustion,
   upstream dependency, recent change, local component fault) are scored only from retrieved records.
   No scenario answers are hard-coded; the preset label is never passed to the reasoner.
6. **AI analyst review** – when `GEMINI_API_KEY` is set, Gemini reviews the masked evidence. Its narrative is
   accepted only if every cited evidence id was actually retrieved; otherwise the local engine result stands.
7. **Report assembly** – verdict (incident / false alarm / inconclusive), severity, failure domain, causal chain,
   confidence with explanation, timeline, and ruled-out hypotheses.
8. **Case storage** – the report is inserted into `investigation_cases`; evidence tables are never modified.

**Read-only guarantees**: the evidence connection uses SQLite `mode=ro`, a SQL authorizer that denies anything
but reads, and a SELECT-only statement check. The case log can only `INSERT INTO investigation_cases`.
"""
    )


def main():
    settings = get_settings()
    presets, assets, counts = load_reference(settings)
    sidebar(settings, counts)
    st.markdown('<div class="nx-banner">{c}</div>'.format(c=DATA_CLASSIFICATION), unsafe_allow_html=True)
    st.markdown('<div class="nx-title">NEXUS AI</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="nx-sub">Intelligent Incident Detection and Root Cause Diagnosis Agent · '
        "read-only, evidence-backed investigation</div>",
        unsafe_allow_html=True,
    )
    tab1, tab2, tab3 = st.tabs(["Investigate", "Case history", "How it works"])
    with tab1:
        investigate_tab(settings, presets, assets)
    with tab2:
        history_tab(settings)
    with tab3:
        how_it_works_tab()


main()
