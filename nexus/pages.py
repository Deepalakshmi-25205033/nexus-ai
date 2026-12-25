"""Streamlit views for the Level 2 pages."""
import json

import pandas as pd
import streamlit as st

from nexus.db import CaseLog
from nexus.level2 import STATUSES, ApprovalLog, build_plan
from nexus.recommend import gemini_recommend, load_ai, save_ai
from nexus.sections import CHECKLIST, build_sections, dependency_dot, exports, matrix_html


def _cases(settings):
    with CaseLog(settings.db_path) as log:
        rows = log.list_cases(limit=100)
    found = {}
    for row in rows:
        text = row["report_json"].replace("NOT REAL INCIDENT DATA", "NOT REAL PRODUCTION DATA")
        found[row["case_id"]] = json.loads(text)
    return found


def show_page(page, settings):
    st.header(page)
    if page == "System Configuration":
        st.write({"Gemini key": "set" if settings.gemini_api_key else "not set",
                  "Model": settings.gemini_model, "Database": str(settings.db_path),
                  "Lookback minutes": settings.evidence_lookback_minutes})
    cases = _cases(settings)
    if not cases:
        st.info("No case yet. Run one in the Investigation Workspace.")
        return
    case_id = st.selectbox("Case", list(cases), key="case")
    report, plan = cases[case_id], None
    plan = build_plan(report)
    log = ApprovalLog(settings.db_path)

    if page == "Remediation Recommendation Center":
        if st.button("Generate Gemini recommendations", key="ai"):
            with st.spinner("Asking Gemini..."):
                result = gemini_recommend(settings, report)
            save_ai(settings.db_path, case_id, result)
            if result["status"] != "accepted":
                st.warning(result["error"] + " Playbook recommendations remain available.")
        st.dataframe(pd.DataFrame(plan["recommendations"]), hide_index=True, width="stretch")
    if page == "Human Approval Center":
        ticked = [st.checkbox(c, key="ck-{}-{}".format(case_id, i)) for i, c in enumerate(CHECKLIST)]
        reviewer = st.text_input("Reviewer name", key="who")
        status = st.selectbox("Decision", STATUSES, key="decision")
        comment = st.text_area("Comment", key="comment")
        blocked = status == "Approved for Human Execution" and not all(ticked)
        if blocked:
            st.caption("Tick every checklist item to approve.")
        if st.button("Record decision", key="record", disabled=blocked):
            try:
                log.record(case_id, status, reviewer, comment)
            except ValueError as exc:
                st.error(str(exc))

    sections = build_sections(report, plan, log.history(case_id), load_ai(settings.db_path, case_id),
                              ["{} {} {}".format(i, r["signal"]["asset_id"], r["verdict"]) for i, r in cases.items()])
    if page == "Executive Overview":
        a, b, c, d = st.columns(4)
        a.metric("Severity", report["severity"])
        b.metric("Confidence", "{:.0%}".format(report["confidence"]["score"]))
        c.metric("Risk", plan["risk"]["level"])
        d.metric("Stored cases", len(cases))
    if page == "Root Cause Analysis":
        st.progress(report["confidence"]["score"], text="Confidence")
    if page in ("Root Cause Analysis", "Business Impact Analysis"):
        st.graphviz_chart(dependency_dot(report))
    if page == "Risk Analysis Dashboard":
        st.markdown(matrix_html(plan), unsafe_allow_html=True)
        st.bar_chart(pd.Series(plan["risk"]["factors"], name="points"))
    if page == "Evidence Explorer":
        frame = pd.DataFrame(report["evidence"]).drop(columns="attributes", errors="ignore")
        kinds = st.multiselect("Filter by kind", sorted({e["kind"] for e in report["evidence"]}))
        st.dataframe(frame[frame["kind"].isin(kinds)] if kinds else frame, hide_index=True, width="stretch")
    if page == "Incident Detection Center":
        st.dataframe(pd.DataFrame([{"case": i, "verdict": r["verdict"], "severity": r["severity"]}
                                   for i, r in cases.items()]), hide_index=True, width="stretch")

    if page == "Validation Planning Center":
        st.subheader("Working checklist (not saved)")
        for i, step in enumerate(plan["validation"]):
            st.checkbox(step, key="v-{}-{}".format(case_id, i))
    if page == "Human Approval Center":
        package = exports("Complete Human Approval Package", sections["Reports and Exports"], case_id)
        for column, (ext, data) in zip(st.columns(3), package.items()):
            column.download_button("Full package " + ext.upper(), data,
                                   "{}-approval.{}".format(case_id, ext), key="pk-" + ext)
    names = list(sections) if page == "Reports and Exports" else [page]
    if page == "Reports and Exports":
        names = [st.selectbox("Report", names, index=names.index(page), key="which")]
    body = sections[names[0]]
    for title, lines in body.items():
        st.subheader(title)
        st.markdown("\n".join("- " + str(x).replace("\n", " ") for x in lines) or "None.")
    for column, (ext, data) in zip(st.columns(3), exports("Complete Human Approval Package" if names[0] == "Reports and Exports" else names[0],
                                                         body, case_id).items()):
        column.download_button("Download " + ext.upper(), data, "{}-{}.{}".format(
            case_id, names[0].lower().replace(" ", "-"), ext), key="dl-" + ext)
