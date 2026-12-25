"""One data model for the 14 pages and their Markdown, JSON and PDF exports."""
import json

from nexus.level2 import UNKNOWN, package_pdf
from nexus.report import DATA_CLASSIFICATION

PAGES = ("Executive Overview", "Incident Detection Center", "Investigation Workspace", "Root Cause Analysis",
         "Evidence Explorer", "Remediation Recommendation Center", "Risk Analysis Dashboard",
         "Business Impact Analysis", "Validation Planning Center", "Rollback Planning Center",
         "Human Approval Center", "Incident History", "Reports and Exports", "System Configuration")
CHECKLIST = ("I reviewed the evidence.", "I reviewed risk and impact.", "I reviewed validation and rollback.",
             "I have authority to approve this for a separate human action.")


def edges(report):
    out = []
    for e in report["evidence"]:
        a = e.get("attributes") or {}
        down, up = a.get("downstream_asset_id"), a.get("upstream_asset_id")
        if e["kind"] == "dependency" and down and up:
            out.append((down, up, e["evidence_id"]))
    return out


def dependency_dot(report):
    q = json.dumps
    asset = report["signal"]["asset_id"]
    lines = ["digraph G {", "rankdir=LR;", "node [shape=box];",
             q(asset) + " [style=filled, fillcolor=\"#f5b7b1\"];"]
    lines += ["{} -> {} [label={}];".format(q(d), q(u), q(i)) for d, u, i in edges(report)]
    return "\n".join(lines + ["}"])


def ratings(plan):
    """(priority, consequence 1-3, uncertainty 1-3) for the matrix."""
    f = plan["risk"]["factors"]
    primary = max(f["disruption"], f["data"])
    # The alternative has no rating of its own, so it inherits the primary one.
    return [(r["priority"], primary, f["uncertainty"]) for r in plan["recommendations"]]


def matrix_html(plan):
    colors = {2: "#d5f5e3", 3: "#fcf3cf", 4: "#fcf3cf", 5: "#f5b7b1", 6: "#f5b7b1"}
    rows = ""
    for c in (3, 2, 1):
        rows += "<tr><th>Consequence {}</th>".format(c)
        for u in (1, 2, 3):
            marks = " ".join("P{}".format(p) for p, pc, pu in ratings(plan) if (pc, pu) == (c, u))
            rows += "<td style='background:{};color:#000;width:90px;text-align:center'>{}</td>".format(
                colors[c + u], marks)
        rows += "</tr>"
    head = "".join("<th>Uncertainty {}</th>".format(u) for u in (1, 2, 3))
    return "<table><tr><th></th>" + head + "</tr>" + rows + "</table>"


def _ev(report):
    return ["{evidence_id} [{kind}] {timestamp} {asset_id}: {detail}".format(**e) for e in report["evidence"]]


def build_sections(report, plan, history, ai, cases=()):
    signal, cause, conf, risk = report["signal"], report["root_cause"], report["confidence"], plan["risk"]
    asset, metric = signal["asset_id"], signal["metric"]
    base = signal.get("baseline_value")
    base = UNKNOWN if base is None else base
    status = history[-1]["status"] if history else "Pending Review"
    links = edges(report)
    down = sorted({d for d, u, _ in links if u == asset}) or [UNKNOWN]
    up = sorted({u for d, u, _ in links if d == asset}) or [UNKNOWN]
    recs = ["P{}: {} | Why: {} | Evidence: {}".format(
        r["priority"], r["action"], r["why"], ", ".join(r["evidence_ids"]) or "none")
        for r in plan["recommendations"]]
    ai_lines = [" | ".join("{}: {}".format(k, v) for k, v in item.items()) for item in ai["items"]]
    f = risk["factors"]
    risks = ["Overall: {} ({}/12). {}".format(risk["level"], risk["score"], risk["method"]),
             "Operational / availability (disruption): {}/3".format(f["disruption"]),
             "Data integrity: {}/3".format(f["data"]), "Diagnostic uncertainty: {}/3".format(f["uncertainty"]),
             "Security: " + UNKNOWN, "Infrastructure dependencies found: {}".format(len(links)),
             "Business continuity: " + UNKNOWN, "Downtime: " + UNKNOWN, "Failure probability: " + UNKNOWN,
             "Mitigation: capture current state, verify backups, use an agreed window, name an owner."]
    impact = {"Affected component": [asset], "Upstream dependencies": up, "Downstream dependencies": down,
              "User-facing impact": [UNKNOWN], "Data pipeline impact": [UNKNOWN],
              "Service disruption": ["Severity {}. {}".format(report["severity"], report["severity_explanation"])],
              "Business continuity": [UNKNOWN]}
    validation = {
        "Pre-checks": ["Record {} on {}.".format(metric, asset), "Confirm owner and change window."],
        "Expected state": ["{} at baseline ({}).".format(metric, base)],
        "Health metrics": ["{}: observed {} {}, baseline {}".format(
            metric, signal["observed_value"], signal["unit"], base)],
        "Log verification": ["No new errors on {} or: {}".format(asset, ", ".join(up))],
        "Service availability": ["{} answers its health check.".format(asset)],
        "Data integrity": ["Compare record counts before and after; investigate any gap."],
        "Performance": ["{} stays near baseline; agree the tolerance beforehand.".format(metric)],
        "Success criteria": ["All checks above pass and the signal does not return."],
        "Failure conditions": ["Signal persists, new alarm, or data mismatch."],
        "Monitoring": ["Watch for an owner-agreed period after the change."],
        "Evidence required": ["Before and after metric readings, log extract, engineer sign-off."]}
    rollback = {
        "Triggers": ["A validation check fails or service degrades."],
        "Previous state": [UNKNOWN + ". Capture before any change."],
        "Backups": [UNKNOWN + ". Verify before any change."],
        "Prerequisites": ["Named owner, documented revert steps, access confirmed."],
        "Risks": ["Rollback may interrupt {} or affect: {}".format(asset, ", ".join(down))],
        "Data consistency": ["Check writes made between the change and the rollback."],
        "Verification": ["Repeat all validation checks."],
        "Escalation": ["Stop and escalate to the asset owner if recovery is unconfirmed."],
        "Limitations": ["No tested rollback procedure is on record."]}
    audit = ["{created_at} {status} by {reviewer}: {comment}".format(**h) for h in history] or ["No decisions yet."]
    incident = ["Case: " + report["case_id"], "Generated: " + report["generated_at"], "Asset: " + asset,
                "Verdict: " + report["verdict"], "Severity: " + report["severity"],
                "Root cause: " + cause["title"], "Confidence: {:.2f} ({})".format(conf["score"], conf["label"])]
    ai_block = {"Gemini recommendations (" + ai["status"] + ")": ai_lines or [ai["error"] or "None."]}
    sections = {
        "Executive Overview": {"Incident": incident, "Risk": [risk["level"]], "Approval": [status]},
        "Incident Detection Center": {
            "Signal": ["{}: {}".format(k, v) for k, v in signal.items()],
            "Detection": ["Verdict: " + report["verdict"], report["severity_explanation"],
                          "Domain: " + report["failure_domain"]],
            "Anomaly": ["{}: {}".format(k, v) for k, v in report["anomaly"].items()] or [UNKNOWN]},
        "Investigation Workspace": {
            "Trace": ["{name}: {detail}".format(**t) for t in report["trace"]],
            "Timeline": [" | ".join(str(v) for v in t.values()) for t in report["timeline"]]},
        "Root Cause Analysis": {
            "Root cause": [cause["title"], cause["summary"]],
            "Causal chain": ["{order}. {timestamp} {summary}".format(**c) for c in report["causal_chain"]],
            "Confidence": conf["explanation"],
            "Ruled out": ["{title}: {reason}".format(**r) for r in report["ruled_out"]]},
        "Evidence Explorer": {"Evidence": ["signal:input " + str(signal)] + _ev(report)},
        "Remediation Recommendation Center": {
            "Playbook recommendations": recs, **ai_block,
            "Prerequisites": ["Named owner, agreed window, current state captured."],
            "Expected outcome": ["{} returns toward {}. Not guaranteed.".format(metric, base)],
            "Limitations": plan["limitations"]},
        "Risk Analysis Dashboard": {"Risk assessment": risks},
        "Business Impact Analysis": impact,
        "Validation Planning Center": validation,
        "Rollback Planning Center": rollback,
        "Human Approval Center": {
            "Status": [status], "Required permissions": [UNKNOWN + ". Reviewer must confirm authority."],
            "Approval checklist": list(CHECKLIST), "Audit history": audit,
            "Gate": ["Approval records a decision only. Nothing is executed."]},
        "Incident History": {"Stored cases": list(cases) or [report["case_id"]]},
        "System Configuration": {"Safety": ["Investigated systems are read-only.",
                                            "No automatic remediation or rollback."]},
    }
    package = {"Incident": incident, "Evidence": sections["Evidence Explorer"]["Evidence"],
               "Remediation": recs, **ai_block, "Risk": risks,
               "Impact": ["{}: {}".format(k, ", ".join(v)) for k, v in impact.items()],
               "Validation": ["{}: {}".format(k, " ".join(v)) for k, v in validation.items()],
               "Rollback": ["{}: {}".format(k, " ".join(v)) for k, v in rollback.items()],
               **sections["Human Approval Center"]}
    sections["Reports and Exports"] = package
    return sections


def to_markdown(name, body, case_id):
    text = "# {}\n\n**{}**\n\nCase: {}\n".format(name, DATA_CLASSIFICATION, case_id)
    for title, lines in body.items():
        text += "\n## {}\n".format(title) + "".join("- {}\n".format(x) for x in lines or ["None."])
    return text


def exports(name, body, case_id):
    markdown = to_markdown(name, body, case_id)
    data = {"data_classification": DATA_CLASSIFICATION, "case_id": case_id, "section": name, "content": body}
    return {"md": markdown, "json": json.dumps(data, indent=2, ensure_ascii=False, default=str),
            "pdf": package_pdf(markdown)}
