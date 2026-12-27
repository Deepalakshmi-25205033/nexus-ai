"""Level 2: advisory planning on top of a Level 1 report. Nothing here touches investigated systems."""

import hashlib
import hmac
import json
import os

from nexus.checks import rollback_groups, validation_groups
from nexus.db import connect_read_write
from nexus.features import gate, target
from nexus.masking import mask_text
from nexus.report import DATA_CLASSIFICATION
from nexus.store import audit, migrate, run
from nexus.timeutil import now_timestamp

UNKNOWN = "UNKNOWN - INSUFFICIENT EVIDENCE"
CHECKLIST = ("I reviewed the evidence.", "I reviewed risk and impact.", "I reviewed validation and rollback.",
             "I have authority to approve this for a separate human action.")
# (disruption, data risk) of each alternative action, 1-3
ALT_RATING = {"resource_exhaustion": (3, 2), "upstream_dependency": (2, 3), "recent_change": (1, 1),
              "local_component_fault": (2, 2)}
STATUSES = ("Pending Review", "Approved for Human Execution", "Rejected", "Needs Revision")

# hypothesis_id: (primary action, alternative, disruption 1-3, data risk 1-3)
PLAYBOOK = {
    "planned_maintenance": ("Take no corrective action; confirm the signal clears when the window ends.",
                            "Ask the change owner to confirm the maintenance scope.", 1, 1),
    "telemetry_nuisance": ("Have an engineer verify the sensor or telemetry path against an independent reading.",
                           "Review the alert threshold after confirming the asset is healthy.", 1, 1),
    "resource_exhaustion": ("Identify the consuming workload, then plan to reduce load or add capacity.",
                            "Plan a controlled restart during an agreed window.", 2, 2),
    "upstream_dependency": ("Engage the upstream owner and restore the failing dependency first.",
                            "Plan a failover to an approved fallback, if one exists.", 3, 2),
    "recent_change": ("Review the correlated change with its owner and plan a revert or forward fix.",
                      "Plan to disable only the changed feature, if it can be isolated.", 2, 2),
    "local_component_fault": ("Inspect the affected component and plan repair or replacement.",
                              "Plan to move work to a redundant component, if one exists.", 3, 2),
    "insufficient_evidence": ("Collect more logs, events and metrics before choosing a fix.",
                              "Escalate to the asset owner for manual diagnosis.", 1, 1),
}
SEVERITY_POINTS = {"critical": 3, "high": 2, "medium": 1}

def _rate(disruption, data, uncertainty, severity, known):
    factors = {"disruption": disruption, "data": data, "uncertainty": uncertainty, "severity": severity}
    total = sum(factors.values())
    level = "High" if total >= 9 else "Medium" if total >= 6 else "Low"
    return {"score": total, "level": level if known else "UNKNOWN", "factors": factors,
            "method": "Sum of disruption (1-3), data (1-3), uncertainty (1-3) and severity (0-3). High >= 9, "
                      "Medium >= 6, else Low; UNKNOWN without supporting evidence. Disruption and data ratings "
                      "are fixed per action type by rule. Not a measured probability.",
            "failure_probability": UNKNOWN}


def build_plan(report):
    """Deterministic plan. Every statement about the incident comes from the report."""
    checked = gate(report)
    component = target(report)
    if checked["blocked"]:
        # Only read-only follow-up actions are offered when the evidence is not good enough.
        report = {**report, "root_cause": {**report["root_cause"], "hypothesis_id": "insufficient_evidence",
                  "summary": "Evidence gate blocked remediation: " + " ".join(checked["blockers"])}}
    cause = report["root_cause"]
    hid = cause["hypothesis_id"]
    primary, alternative, disruption, data = PLAYBOOK.get(hid, PLAYBOOK["insufficient_evidence"])
    cited = list(cause.get("evidence_ids") or [])
    supporting = [c for c in cited if c != "signal:input"]
    confidence = report["confidence"]["score"]
    asset = report["signal"]["asset_id"]
    severity = str(report["severity"]).lower()

    uncertainty = 3 if confidence < 0.5 or not supporting else 2 if confidence < 0.75 else 1
    points = SEVERITY_POINTS.get(severity, 0)
    ratings = [(disruption, data), ALT_RATING.get(hid, (disruption, data))]
    risks = [_rate(d, x, uncertainty, points, bool(supporting) and not checked["blocked"]) for d, x in ratings]
    checks, undo = validation_groups(report), rollback_groups(report)

    dependencies = [e for e in report["evidence"] if "depend" in e["kind"].lower()]
    limits = ["Actions come from a fixed playbook for this cause type, not from a tested runbook."]
    if not supporting:
        limits.append("No evidence is linked to the cause; treat the recommendation as provisional.")

    return {
        "case_id": report["case_id"],
        "advisory_only": True,
        "data_classification": DATA_CLASSIFICATION,
        "component": component,
        "gate": checked,
        "recommendations": [
            {"priority": 1, "action": primary, "why": cause["summary"], "evidence_ids": cited},
            {"priority": 2, "action": alternative, "why": "Fallback if the primary action is not possible.",
             "evidence_ids": cited},
        ],
        "limitations": limits,
        "risk": risks[0],
        "option_risks": risks,
        "impact": {"affected_component": component,
                   "dependency_evidence": [e["evidence_id"] + ": " + e["detail"] for e in dependencies] or [UNKNOWN],
                   "user_impact": UNKNOWN, "downtime": UNKNOWN},
        "validation_groups": checks,
        "rollback_groups": undo,
        "validation": [k + ": " + line for k, lines in checks.items() for line in lines],
        "rollback": [k + ": " + line for k, lines in undo.items() for line in lines],
    }


APPROVED_NOTICE = ("Recommendation approved for human-led implementation. "
                   "NEXUS AI has not applied any changes.")


def package_version(report, plan, ai_items=()):
    """Fingerprint of what the reviewer sees; any change needs a new review."""
    body = json.dumps([report, {k: v for k, v in plan.items() if k != "package_version"}, list(ai_items)],
                      sort_keys=True, default=str)
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def current_status(history, version):
    rows = [h for h in history if h.get("package_version", "") == version]
    return rows[-1]["status"] if rows else STATUSES[0]


class ApprovalLog:
    """Append-only decision history. Recording a decision never performs an action."""

    def __init__(self, db_path):
        self.db_path = db_path

    def _run(self, sql, params=()):
        migrate(self.db_path)
        return run(self.db_path, sql, params)

    def history(self, case_id):
        rows = self._run("SELECT status, reviewer, comment, created_at, checklist, package_version FROM approval_records "
                         "WHERE case_id = ? ORDER BY id", (case_id,))
        return [{**r, "checklist": json.loads(r["checklist"])} for r in rows]

    def status(self, case_id):
        rows = self.history(case_id)
        return rows[-1]["status"] if rows else STATUSES[0]

    def record(self, case_id, status, reviewer, comment="", checklist=(), version="", code="", package=None):
        required = os.getenv("NEXUS_APPROVER_CODE", "")
        if required and not hmac.compare_digest(required.encode(), code.encode()):
            raise ValueError("Approver code is missing or wrong.")
        if status not in STATUSES:
            raise ValueError("Unknown approval status.")
        if not reviewer.strip():
            raise ValueError("Enter the reviewer's name.")
        if status == "Approved for Human Execution" and set(checklist) != set(CHECKLIST):
            raise ValueError("Approval needs every checklist item confirmed.")
        if status == "Approved for Human Execution" and package and package.get("blocked"):
            raise ValueError("The evidence gate blocks approval of this package.")
        clean = mask_text(comment.strip())[0]
        self._run("INSERT INTO approval_records (case_id, status, reviewer, comment, created_at, checklist, package_version) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (case_id, status, reviewer.strip(), clean, now_timestamp(), json.dumps(list(checklist)), version))
        if package is not None:
            self._run("INSERT INTO approval_snapshots (case_id, version, body) VALUES (?, ?, ?)",
                      (case_id, version, mask_text(json.dumps(package, default=str))[0]))
        audit(self.db_path, case_id, "decision: " + status, reviewer.strip(), "identity self-declared")


def package_markdown(report, plan, history):
    def bullets(items):
        return "\n".join("- " + str(i) for i in items)

    recs = ["P{priority}: {action} (evidence: {e})".format(e=", ".join(r["evidence_ids"]) or "none", **r)
            for r in plan["recommendations"]]
    risk = plan["risk"]
    sections = [
        ("Incident", ["ID: " + report["case_id"], "Generated: " + report["generated_at"],
                      "Severity: " + report["severity"], "Root cause: " + report["root_cause"]["title"],
                      "Confidence: {:.2f}".format(report["confidence"]["score"])]),
        ("Evidence", ["signal:input " + str(report["signal"])] + [e["evidence_id"] + " " + e["timestamp"] + ": " + e["detail"] for e in report["evidence"]]),
        ("Recommendations (advisory)", recs),
        ("Risk", ["{level} ({score}/12) {factors}".format(**risk), risk["method"]]),
        ("Impact", [k + ": " + str(v) for k, v in plan["impact"].items()]),
        ("Validation", plan["validation"]),
        ("Rollback", plan["rollback"]),
        ("Required permissions", [UNKNOWN + ". The reviewer must confirm authority."]),
        ("Approval history", ["{created_at} {status} by {reviewer} {comment}".format(**h) for h in history]
         or [STATUSES[0]]),
    ]
    head = "# Human approval package\n\n**" + DATA_CLASSIFICATION + "**\n\n"
    return head + "\n\n".join("## " + title + "\n" + bullets(items) for title, items in sections) + "\n"


def package_pdf(markdown):
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    text = markdown.replace("**", "")
    font = os.getenv("NEXUS_PDF_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if os.path.exists(font):
        pdf.add_font("uni", "", font)
        pdf.set_font("uni", size=10)
    else:
        # Core fonts cover cp1252 only, which still keeps the em dash in the data label.
        pdf.core_fonts_encoding = "windows-1252"
        pdf.set_font("Helvetica", size=10)
        text = text.encode("cp1252", "replace").decode("cp1252")
    for line in text.split("\n"):
        pdf.multi_cell(0, 5, line or " ", new_x="LMARGIN", new_y="NEXT", wrapmode="CHAR")
    return bytes(pdf.output())
