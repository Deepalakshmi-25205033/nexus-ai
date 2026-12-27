"""Incident-specific validation and rollback text, built only from report evidence."""
UNKNOWN = "UNKNOWN - INSUFFICIENT EVIDENCE"


def validation_groups(report):
    s, hid = report["signal"], report["root_cause"]["hypothesis_id"]
    asset, metric, base, seen = s["asset_id"], s["metric"], s.get("baseline_value"), s["observed_value"]
    ev = report["evidence"]
    errors = [e for e in ev if e["kind"] == "log" and str(e["attributes"].get("severity")).upper() == "ERROR"]
    if base is None:
        target = ["Target for {}: {} (no baseline in source data).".format(metric, UNKNOWN)]
    else:
        target = ["Known: {} observed {} {}, baseline {}.".format(metric, seen, s["unit"], base),
                  "Proposed criterion: {} {} {} on three consecutive readings (engineer to confirm).".format(
                      metric, "at or below" if float(seen) > float(base) else "at or above", base)]
    capacity = []
    for e in ev:
        a = e["attributes"]
        if e["kind"] == "metric" and a.get("capacity"):
            capacity.append("{} {}: {} of {} [{}]; below 85% means under {:g}.".format(
                e["asset_id"], a.get("metric", ""), a["value"], a["capacity"], e["evidence_id"],
                0.85 * float(a["capacity"])))
    changes = [e["evidence_id"] for e in ev if e["kind"] == "change" and e["asset_id"] == asset]
    specific = {
        "resource_exhaustion": capacity or ["Capacity limit: " + UNKNOWN],
        "recent_change": ["Confirm with the owner whether change {} is still active.".format(
            ", ".join(changes) or UNKNOWN)],
        "upstream_dependency": ["Upstream recovers before {} is judged: {}".format(
            asset, ", ".join(sorted({e["asset_id"] for e in errors if e["asset_id"] != asset})) or UNKNOWN)],
        "local_component_fault": ["The failing operation on {} completes successfully once.".format(asset)],
        "telemetry_nuisance": ["An independent reading of {} agrees with the sensor.".format(metric)],
        "planned_maintenance": ["The maintenance window has closed and {} has recovered.".format(metric)],
    }.get(hid, ["Collect further evidence before defining a success test."])
    return {
        "Pre-checks": ["Record {} on {}.".format(metric, asset), "Confirm a named owner and change window."],
        "Success criteria": target,
        "Cause-specific checks": specific,
        "Log verification": ["No recurrence on {}: {} [{}]".format(e["asset_id"], e["detail"], e["evidence_id"])
                             for e in errors] or ["No error log was retrieved; expected log state is " + UNKNOWN],
        "Availability and data": ["{} health check: endpoint {}.".format(asset, UNKNOWN),
                                  "Data integrity baseline: {}. Capture counts before any change.".format(UNKNOWN)],
        "Failure conditions": ["{} stays abnormal, a listed error recurs, or a new alarm appears.".format(metric)],
        "Monitoring and evidence": ["Monitoring period: {} (owner to set).".format(UNKNOWN),
                                    "Attach before/after readings, log extract and engineer sign-off."],
    }


def rollback_groups(report):
    s = report["signal"]
    cause = report["root_cause"]
    hid = cause["hypothesis_id"]

    asset = s["asset_id"]
    metric = s["metric"]
    evidence = report["evidence"]

    cited_ids = set(cause.get("evidence_ids") or [])

    # Identify the remediation target from cited evidence.
    candidates = set()

    for e in evidence:
        if e["evidence_id"] not in cited_ids:
            continue

        attrs = e.get("attributes") or {}
        component = e.get("asset_id")

        if not component:
            continue

        if hid == "resource_exhaustion":
            if e["kind"] == "metric" and attrs.get("capacity"):
                candidates.add(component)

        elif hid == "recent_change":
            if e["kind"] == "change":
                candidates.add(component)

    if hid == "local_component_fault":
        target = asset
    elif len(candidates) == 1:
        target = next(iter(candidates))
    else:
        target = UNKNOWN

    changes = [
        e for e in evidence
        if e["kind"] == "change"
        and e["asset_id"] == target
    ]

    undo = {
        "resource_exhaustion":
            "a capacity or workload adjustment",
        "recent_change":
            "the revert or forward fix",
        "upstream_dependency":
            "a failover or upstream repair",
        "local_component_fault":
            "the component repair or replacement",
    }.get(hid)

    if not undo:
        return {
            "Applicability": [
                "No corrective change is proposed, "
                "so there is nothing to roll back."
            ]
        }

    return {
        "Applicability": [
            f"Covers {undo} on {target}.",
            f"Originally affected component: {asset}."
        ],

        "Triggers": [
            f"{metric} worsens relative to "
            f"{s['observed_value']} {s['unit']}.",
            "A new error appears or validation fails."
        ],

        "Prerequisites": [
            f"Confirm remediation target: {target}.",
            f"Previous configuration: {UNKNOWN}. "
            "Capture it first.",
            f"Backup: {UNKNOWN}. Verify restore readiness.",
            "Named owner and required access confirmed."
        ],

        "Related changes": [
            f"{e['evidence_id']}: {e['detail']}"
            for e in changes
        ] or [UNKNOWN],

        "Rollback procedure": [
            "Stop the proposed change if validation fails.",
            "Have the authorized engineer restore the "
            "verified previous configuration.",
            "Confirm dependency availability.",
            "Do not proceed without a verified rollback "
            "procedure and human authorization."
        ],

        "Risks": [
            f"Rollback may interrupt {target} "
            f"and dependent component {asset}.",
            "Writes made after the change may be inconsistent."
        ],

        "Recovery verification": [
            f"Verify recovery of {target}.",
            f"Verify {metric} on {asset}.",
            "Repeat every validation check for this case."
        ],

        "Escalation and limits": [
            "Stop and escalate if recovery is unconfirmed.",
            "No tested rollback procedure is on record.",
            "Nothing is executed by NEXUS."
        ],
    }
