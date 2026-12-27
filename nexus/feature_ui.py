"""Streamlit panels for the five integrated features."""
import json

import pandas as pd
import streamlit as st

from nexus import features, lab
from nexus.lab_ui import _dependencies
from nexus.store import run


def _table(rows, empty):
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    else:
        st.info(empty)


def show_gate(plan):
    gate = plan["gate"]
    if gate["blocked"]:
        st.error("Evidence gate: BLOCKED. " + " ".join(gate["blockers"]))
    else:
        st.success("Evidence gate: passed. Target: {}. Evidence: {}".format(
            plan["component"], ", ".join(gate["supporting_ids"])))
    if gate["gaps"]:
        st.caption("Evidence gaps: " + " ".join(gate["gaps"]))


def show_timeline(report, cases):
    st.subheader("Incident correlation timeline")
    st.caption("Order and proximity in time do not prove causation.")
    _table(features.timeline(report), "No timestamped evidence.")
    st.write("**Related cases (within 24 hours)**")
    _table(features.related_cases(report, cases), "No related stored case.")


def show_impact(settings, plan):
    st.subheader("Dependency impact simulator (SIMULATED)")
    deps = _dependencies(settings)
    assets = sorted({a for pair in deps for a in pair} | {plan["component"]})
    failed = st.selectbox("Assume this fails", assets, index=assets.index(plan["component"]),
                          key="sim-" + plan["case_id"])
    if not any(failed in pair for pair in deps):
        st.warning("Dependencies for {} are UNKNOWN.".format(failed))
        return
    table = lab.what_if(deps, failed)
    st.metric("Potentially affected downstream", int((table["after"] == "At risk").sum()))
    st.dataframe(table, hide_index=True, width="stretch")
    st.caption("Assumes a full failure that spreads along every recorded synthetic dependency. "
               "Missing links are unknown. This is not observed production impact.")


def show_validation(report, plan):
    st.subheader("Remediation validation simulator (SIMULATED)")
    base = report["signal"].get("baseline_value")
    st.write("Baseline: {}. Current: {}.".format("UNKNOWN" if base is None else base,
                                               report["signal"]["observed_value"]))
    if plan["gate"]["blocked"]:
        st.info("NOT VERIFIED: there is no remediation to validate while the evidence gate is blocked.")
        return
    case = report["case_id"]
    pick = st.selectbox("Recommendation", [r["action"] for r in plan["recommendations"]], key="vr-" + case)
    key = case + pick
    text = st.text_input("Hypothetical readings after the change (comma separated)", key="rd-" + key)
    try:
        readings = [float(x) for x in text.split(",") if x.strip()]
    except ValueError:
        readings = []
        st.error("Readings must be numbers.")
    choices = {"Not checked": None, "Yes": True, "No": False}
    recurs = st.radio("Does the error recur?", list(choices), key="er-" + key, horizontal=True)
    healthy = st.radio("Are dependencies healthy?", list(choices), key="dp-" + key, horizontal=True)
    results = features.simulate_validation(report, readings, choices[recurs], choices[healthy])
    _table(results, "")
    if any(r["result"] == "FAIL" for r in results):
        st.warning("A simulated check failed: a rollback trigger would apply.")
    st.write("Rollback readiness: **NOT VERIFIED** (previous configuration and backup are UNKNOWN).")


def show_comparison(settings, case_id, current):
    st.subheader("Approval audit comparison")
    rows = run(settings.db_path, "SELECT id, version, body FROM approval_snapshots WHERE case_id = ? "
                                 "ORDER BY id", (case_id,))
    if not rows:
        st.info("No earlier package saved. Decisions made before this upgrade cannot be compared.")
        return
    labels = {"#{} version {}".format(r["id"], r["version"]): r for r in rows}
    old = labels[st.selectbox("Compare current package with", list(labels), index=len(labels) - 1,
                              key="cmp-" + case_id)]
    _table(features.compare_packages(json.loads(old["body"]), current), "No differences.")
