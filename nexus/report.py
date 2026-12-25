"""Report rendering: timeline construction and human-readable output."""

from nexus.reasoning import describe_evidence

DATA_CLASSIFICATION = "SYNTHETIC DEMO DATA — NOT REAL PRODUCTION DATA"


def confidence_label(score):
    if score >= 0.75:
        return "high"
    if score >= 0.50:
        return "medium"
    return "low"


def build_timeline(signal, items, chain_ids):
    """Chronological view of retrieved, timestamped evidence plus the input signal."""
    rows = []
    for item in items:
        if not item.timestamp or item.kind in {"asset", "dependency"}:
            continue
        rows.append(
            {
                "timestamp": item.timestamp,
                "kind": item.kind,
                "asset_id": item.asset_id,
                "evidence_id": item.evidence_id,
                "description": describe_evidence(item),
                "in_causal_chain": item.evidence_id in chain_ids,
                "phase": _phase(item.timestamp, signal["timestamp"]),
            }
        )
        if item.kind == "maintenance" and item.attributes.get("ends_at"):
            rows.append(
                {
                    "timestamp": item.attributes["ends_at"],
                    "kind": "maintenance_end",
                    "asset_id": item.asset_id,
                    "evidence_id": item.evidence_id,
                    "description": "Maintenance window {eid} ends.".format(eid=item.evidence_id),
                    "in_causal_chain": item.evidence_id in chain_ids,
                    "phase": _phase(item.attributes["ends_at"], signal["timestamp"]),
                }
            )
    rows.append(
        {
            "timestamp": signal["timestamp"],
            "kind": "signal",
            "asset_id": signal["asset_id"],
            "evidence_id": "signal:input",
            "description": "Abnormal signal: {metric} observed {value} {unit} (baseline {baseline}).".format(
                metric=signal["metric"],
                value=signal["observed_value"],
                unit=signal["unit"],
                baseline="unknown" if signal.get("baseline_value") is None else signal["baseline_value"],
            ),
            "in_causal_chain": True,
            "phase": "signal",
        }
    )
    order = {"signal": 1}
    return sorted(rows, key=lambda row: (row["timestamp"], order.get(row["kind"], 0), row["evidence_id"]))


def _phase(ts, signal_ts):
    if ts < signal_ts:
        return "before signal"
    if ts > signal_ts:
        return "after signal"
    return "at signal"


def report_to_markdown(report):
    """Render a report dict as a human-readable Markdown document."""
    signal = report["signal"]
    root = report["root_cause"]
    conf = report["confidence"]
    lines = [
        "# NEXUS AI Incident Investigation Report",
        "",
        "> **{c}**".format(c=report["data_classification"]),
        "",
        "| Field | Value |",
        "|---|---|",
        "| Case ID | {v} |".format(v=report["case_id"]),
        "| Generated (UTC) | {v} |".format(v=report["generated_at"]),
        "| Investigation mode | {v} |".format(v=report["investigation_mode"]),
        "| Analyst | {v} |".format(v=report["analyst"]),
        "| Verdict | **{v}** |".format(v=report["verdict"].replace("_", " ").upper()),
        "| Severity | {v} |".format(v=report["severity"]),
        "| Failure domain | {v} |".format(v=report["failure_domain"]),
        "| Confidence | {s:.2f} ({l}) |".format(s=conf["score"], l=conf.get("label", "")),
        "",
        "## Abnormal signal",
        "",
        "- Asset: {v}".format(v=signal["asset_id"]),
        "- Metric: {v}".format(v=signal["metric"]),
        "- Observed: {v} {u}".format(v=signal["observed_value"], u=signal["unit"]),
        "- Baseline: {v}".format(v="not supplied" if signal.get("baseline_value") is None else signal["baseline_value"]),
        "- Timestamp (UTC): {v}".format(v=signal["timestamp"]),
        "- Description: {v}".format(v=signal.get("description") or "-"),
    ]
    anomaly = report.get("anomaly") or {}
    if anomaly:
        lines += ["- Deviation check: {v}".format(v=anomaly.get("note", ""))]
    lines += [
        "",
        "## Severity",
        "",
        report["severity_explanation"],
        "",
        "## Root cause diagnosis",
        "",
        "**{t}** (`{h}`)".format(t=root["title"], h=root["hypothesis_id"]),
        "",
        root["summary"],
        "",
        "## Evidence-backed causal chain",
        "",
    ]
    for link in report["causal_chain"]:
        lines.append(
            "{n}. {ts}{s} — evidence: {ids}".format(
                n=link["order"],
                ts=(link["timestamp"] + " — ") if link.get("timestamp") else "",
                s=link["summary"],
                ids=", ".join(link["evidence_ids"]),
            )
        )
    lines += ["", "## Confidence", "", "Score: **{s:.2f}** ({l})".format(s=conf["score"], l=conf.get("label", "")), ""]
    lines += ["- " + item for item in conf["explanation"]]
    lines += ["", "Method: " + conf["method"], ""]
    review = report.get("ai_review") or {}
    lines += ["## AI analyst review", ""]
    if review.get("status") == "accepted":
        lines += [
            review["narrative"],
            "",
            "- Agrees with evidence engine: {v}".format(v="yes" if review.get("agrees_with_engine") else "no"),
            "- Cited evidence: {v}".format(v=", ".join(review.get("cited_evidence_ids", []))),
        ]
        lines += ["- Concern: " + c for c in review.get("concerns", [])]
        lines += ["- Next read-only check: " + c for c in review.get("next_checks", [])]
    else:
        lines.append(
            "Not used ({status}). {err}".format(
                status=review.get("status", "skipped"), err=review.get("error") or ""
            ).strip()
        )
    lines += ["", "## Incident timeline", "", "| Time (UTC) | Kind | Asset | Evidence | In chain | Description |", "|---|---|---|---|---|---|"]
    for row in report.get("timeline", []):
        lines.append(
            "| {ts} | {k} | {a} | {e} | {c} | {d} |".format(
                ts=row["timestamp"],
                k=row["kind"],
                a=row["asset_id"],
                e=row["evidence_id"],
                c="yes" if row["in_causal_chain"] else "",
                d=str(row["description"]).replace("|", "/"),
            )
        )
    lines += ["", "## Hypotheses considered and ruled out", ""]
    for item in report["ruled_out"]:
        lines.append(
            "- **{t}** (score {s:.1f}, {v}): {r}".format(
                t=item["title"],
                s=item["score"],
                v="viable" if item["viable"] else "not viable",
                r=item["reason"],
            )
        )
    lines += ["", "## Retrieved evidence ({n} records, masked)".format(n=len(report["evidence"])), ""]
    for item in report["evidence"]:
        lines.append(
            "- `{eid}` [{k}] {ts} {a}: {d}".format(
                eid=item["evidence_id"],
                k=item["kind"],
                ts=item["timestamp"] or "-",
                a=item["asset_id"],
                d=item["detail"],
            )
        )
    masking = report["masking"]
    lines += [
        "",
        "## Sensitive data masking",
        "",
        "Masked values — secrets: {secret}, emails: {email}, phones: {phone}, names: {name}.".format(**masking["counts"]),
        "",
        "## Limitations",
        "",
    ]
    lines += ["- " + item for item in report["limitations"]]
    lines += ["", "## Investigation trace (read-only)", ""]
    lines += ["{n}. **{s}** — {d}".format(n=i + 1, s=step["name"], d=step["detail"]) for i, step in enumerate(report["trace"])]
    lines += ["", "---", "", report["data_classification"], ""]
    return "\n".join(lines)
