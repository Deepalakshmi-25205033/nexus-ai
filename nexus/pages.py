"""Streamlit views for the Level 2 pages."""

import json
import base64
import html

import pandas as pd
import streamlit as st

from nexus import feature_ui
from nexus.db import CaseLog
from nexus.level2 import (
    STATUSES,
    ApprovalLog,
    build_plan,
    package_version,
    CHECKLIST,
)
from nexus.recommend import gemini_recommend, load_ai, save_ai
from nexus.sections import (
    build_sections,
    dependency_dot,
    exports,
    graph_notes,
    matrix_html,
)
from nexus.store import audit, put, run, set_step, steps, sync


MIME_TYPES = {
    "md": "text/markdown",
    "json": "application/json",
    "pdf": "application/pdf",
}


def _download_link(column, label, data, filename, ext):
    """Browser-side download without temporary server media files."""

    if isinstance(data, str):
        data = data.encode("utf-8")
    else:
        data = bytes(data)

    encoded = base64.b64encode(data).decode("ascii")
    mime = MIME_TYPES.get(ext, "application/octet-stream")

    safe_label = html.escape(label)
    safe_filename = html.escape(filename, quote=True)

    link = f"""
    <a href="data:{mime};base64,{encoded}"
       download="{safe_filename}"
       style="
           display: inline-block;
           padding: 10px 18px;
           border: 1px solid #9ca3af;
           border-radius: 8px;
           text-decoration: none;
           color: inherit;
           font-weight: 500;
           text-align: center;
           margin-bottom: 10px;
       ">
       {safe_label}
    </a>
    """

    column.markdown(link, unsafe_allow_html=True)


def _cases(settings):
    with CaseLog(settings.db_path) as log:
        rows = log.list_cases(limit=100)

    found = {}

    for row in rows:
        text = row["report_json"].replace(
            "NOT REAL INCIDENT DATA",
            "NOT REAL PRODUCTION DATA",
        )
        found[row["case_id"]] = json.loads(text)

    return found


def _log_report(settings, case_id, name, ext):
    put(
        settings.db_path,
        "generated_reports",
        case_id=case_id,
        name=name,
        format=ext,
    )
    audit(
        settings.db_path,
        case_id,
        "report downloaded: {} {}".format(name, ext),
    )


def show_page(page, settings):
    st.header(page)
    sync(settings.db_path)

    if page == "System Configuration":
        st.write({
            "Gemini key": (
                "set" if settings.gemini_api_key else "not set"
            ),
            "Model": settings.gemini_model,
            "Database": str(settings.db_path),
            "Lookback minutes": settings.evidence_lookback_minutes,
        })

   cases = _cases(settings)

    if not cases:
    st.info("No saved cases available.")

    st.subheader("Dashboard Preview")

    col1, col2, col3 = st.columns(3)

    col1.metric("Stored Cases", 0)
    col2.metric("Available Reports", 0)
    col3.metric("Pending Reviews", 0)

    st.caption("Waiting for a saved case.")
    return
    
    case_id = st.selectbox("Case", list(cases), key="case")
    report = cases[case_id]
    plan = build_plan(report)
    log = ApprovalLog(settings.db_path)

    plan["package_version"] = package_version(
        report,
        plan,
        load_ai(settings.db_path, case_id)["items"],
    )

    if page == "Remediation Recommendation Center":

        feature_ui.show_gate(plan)

        if st.button("Generate Gemini recommendations", key="ai", disabled=plan["gate"]["blocked"]):

            with st.spinner("Asking Gemini..."):
                result = gemini_recommend(settings, report)

            save_ai(settings.db_path, case_id, result)

            audit(
                settings.db_path,
                case_id,
                "gemini request: " + result["status"],
            )

            if result["status"] != "accepted":
                st.warning(
                    result["error"]
                    + " Playbook recommendations remain available."
                )

        st.dataframe(
            pd.DataFrame(plan["recommendations"]),
            hide_index=True,
            width="stretch",
        )

    snapshot = {k: plan[k] for k in ("recommendations", "risk", "validation", "rollback")}
    snapshot["blocked"] = plan["gate"]["blocked"]

    if page == "Human Approval Center":

        feature_ui.show_gate(plan)

        ticked = [
            st.checkbox(c, key="ck-{}-{}".format(case_id, i))
            for i, c in enumerate(CHECKLIST)
        ]

        reviewer = st.text_input(
            "Reviewer name (self-declared, not authenticated)",
            key="who",
        )

        status = st.selectbox(
            "Decision",
            STATUSES,
            key="decision",
        )

        comment = st.text_area("Comment", key="comment")

        code = st.text_input(
            "Approver code (if configured)",
            type="password",
            key="code",
        )

        blocked = (
            status == "Approved for Human Execution"
            and (not all(ticked) or plan["gate"]["blocked"])
        )

        if blocked:
            st.caption("Tick every checklist item to approve.")

        if st.button(
            "Record decision",
            key="record",
            disabled=blocked,
        ):
            try:
                log.record(
                    case_id,
                    status,
                    reviewer,
                    comment,
                    [c for c, on in zip(CHECKLIST, ticked) if on],
                    plan["package_version"],
                    code,
                    snapshot,
                )

            except ValueError as exc:
                st.error(str(exc))

    if page == "Incident History":
        feature_ui.show_timeline(report, cases)
    if page == "Business Impact Analysis":
        feature_ui.show_impact(settings, plan)
    if page == "Validation Planning Center":
        feature_ui.show_validation(report, plan)
    if page == "Human Approval Center":
        feature_ui.show_comparison(settings, case_id, snapshot)

    sections = build_sections(
        report,
        plan,
        log.history(case_id),
        load_ai(settings.db_path, case_id),
        [
            "{} {} {}".format(
                i,
                r["signal"]["asset_id"],
                r["verdict"],
            )
            for i, r in cases.items()
        ],
    )

    if page == "Executive Overview":
        a, b, c, d = st.columns(4)

        a.metric("Severity", report["severity"])

        b.metric(
            "Confidence",
            "{:.0%}".format(report["confidence"]["score"]),
        )

        c.metric("Risk", plan["risk"]["level"])
        d.metric("Stored cases", len(cases))

    if page == "Root Cause Analysis":
        st.progress(
            report["confidence"]["score"],
            text="Confidence",
        )

    if page in (
        "Root Cause Analysis",
        "Business Impact Analysis",
    ):
        st.graphviz_chart(dependency_dot(report))
        st.caption("; ".join(graph_notes(report)))

    if page == "Risk Analysis Dashboard":
        st.markdown(
            matrix_html(plan),
            unsafe_allow_html=True,
        )

        st.bar_chart(
            pd.Series(plan["risk"]["factors"], name="points")
        )

    if page == "Evidence Explorer":

        frame = pd.DataFrame(report["evidence"]).drop(
            columns="attributes",
            errors="ignore",
        )

        kinds = st.multiselect(
            "Filter by kind",
            sorted({e["kind"] for e in report["evidence"]}),
        )

        st.dataframe(
            frame[frame["kind"].isin(kinds)] if kinds else frame,
            hide_index=True,
            width="stretch",
        )

    if page == "Incident Detection Center":

        st.dataframe(
            pd.DataFrame([
                {
                    "case": i,
                    "verdict": r["verdict"],
                    "severity": r["severity"],
                }
                for i, r in cases.items()
            ]),
            hide_index=True,
            width="stretch",
        )

    if page == "Validation Planning Center":

        st.subheader("Working checklist (saved)")

        who = st.text_input(
            "Your name (self-declared)",
            key="validator",
        )

        for row in steps(settings.db_path, case_id):

            key = "v-{}-{}".format(case_id, row["step"])

            st.checkbox(
                row["text"],
                value=bool(row["done"]),
                key=key,
                on_change=lambda i=row["step"], k=key: set_step(
                    settings.db_path,
                    case_id,
                    i,
                    st.session_state[k],
                    who,
                ),
            )

    if page == "Human Approval Center":

        package = exports(
            "Complete Human Approval Package",
            sections["Reports and Exports"],
            case_id,
        )

        for column, (ext, data) in zip(
            st.columns(3),
            package.items(),
        ):
            _download_link(
                column,
                "Full package " + ext.upper(),
                data,
                "{}-approval.{}".format(case_id, ext),
                ext,
            )

    names = (
        list(sections)
        if page == "Reports and Exports"
        else [page]
    )

    if page == "Reports and Exports":

        names = [
            st.selectbox(
                "Report",
                names,
                index=names.index(page),
                key="which",
            )
        ]

    body = sections[names[0]]

    if page == "Validation Planning Center":

        body = {
            **body,
            "Progress": [
                "{}: {} {}".format(
                    "Done" if r["done"] else "Open",
                    r["text"],
                    r["done_by"] or "",
                )
                for r in steps(settings.db_path, case_id)
            ],
        }

    if page == "Incident History":

        body = {
            **body,
            "Audit log": [
                "{created_at} {action} ({actor})".format(**r)
                for r in run(
                    settings.db_path,
                    "SELECT * FROM audit_logs WHERE case_id = ?",
                    (case_id,),
                )
            ] or ["None."],
        }

    for title, lines in body.items():

        st.subheader(title)

        st.markdown(
            "\n".join(
                "- " + str(x).replace("\n", " ")
                for x in lines
            ) or "None."
        )

    report_name = (
        "Complete Human Approval Package"
        if names[0] == "Reports and Exports"
        else names[0]
    )

    files = exports(report_name, body, case_id)

    for column, (ext, data) in zip(
        st.columns(3),
        files.items(),
    ):

        _download_link(
            column,
            "Download " + ext.upper(),
            data,
            "{}-{}.{}".format(
                case_id,
                names[0].lower().replace(" ", "-"),
                ext,
            ),
            ext,
        )
