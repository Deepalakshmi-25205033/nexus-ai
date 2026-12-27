"""Evidence gate, correlation timeline, validation simulation and package comparison. All read-only."""
from nexus.reasoning import _furthest
from nexus.timeutil import parse_timestamp

RECORDS = ("log", "metric", "event", "change", "maintenance")


def gate(report):
    """Decide whether the evidence supports remediation planning, and list the gaps."""
    cause = report["root_cause"]
    by_id = {e["evidence_id"]: e for e in report.get("evidence", [])}
    cited = [by_id[i] for i in cause.get("evidence_ids") or [] if i in by_id]
    support = [e for e in cited if e["kind"] in RECORDS]
    blockers = []
    if cause["hypothesis_id"] == "insufficient_evidence" or "insufficient" in str(report.get("verdict")):
        blockers.append("The investigation is inconclusive.")
    if not support:
        blockers.append("No retrieved operational record supports the root cause.")
    if str(report["signal"].get("source", "")).startswith("NAB"):
        blockers.append("NAB time-series data alone cannot establish an operational root cause.")
    present = {e["kind"] for e in by_id.values()}
    gaps = ["No {} records retrieved (UNKNOWN).".format(k) for k in ("log", "metric", "event", "change")
            if k not in present]
    return {"blocked": bool(blockers), "blockers": blockers, "gaps": gaps,
            "supporting_ids": [e["evidence_id"] for e in support]}


def target(report):
    """Most upstream asset among the cited records, using retrieved dependencies only."""
    graph = {}
    for e in report.get("evidence", []):
        a = e.get("attributes") or {}
        if e["kind"] == "dependency":
            graph.setdefault(a.get("downstream_asset_id"), set()).add(a.get("upstream_asset_id"))
    cited = set(report["root_cause"].get("evidence_ids") or [])
    assets = {e["asset_id"] for e in report.get("evidence", [])
              if e["evidence_id"] in cited and e["kind"] in RECORDS}
    found = _furthest(assets, graph) if assets else []
    return found[0] if len(found) == 1 else report["signal"]["asset_id"]


def timeline(report):
    return [{"time": r["timestamp"], "source": r["kind"], "asset": r["asset_id"], "evidence": r["evidence_id"],
             "relation": "Cited in diagnosis" if r["in_causal_chain"] else "Time correlation only",
             "detail": r["description"]} for r in report.get("timeline", [])]


def related_cases(report, cases, hours=24):
    """Other stored cases close in time that share evidence or an asset. Not proof of causation."""
    ids = {e["evidence_id"] for e in report["evidence"]}
    assets = {e["asset_id"] for e in report["evidence"] if e["asset_id"]}
    now = parse_timestamp(report["signal"]["timestamp"])
    rows = []
    for case_id, other in cases.items():
        if case_id == report["case_id"]:
            continue
        apart = abs((parse_timestamp(other["signal"]["timestamp"]) - now).total_seconds()) / 3600
        shared = sorted(ids & {e["evidence_id"] for e in other["evidence"]})
        if apart <= hours and (shared or other["signal"]["asset_id"] in assets):
            rows.append({"case": case_id, "asset": other["signal"]["asset_id"], "hours_apart": round(apart, 2),
                         "shared_evidence": ", ".join(shared) or "none",
                         "same_signal": other["signal"].get("label") == report["signal"].get("label")})
    return rows


def simulate_validation(report, readings, error_recurs=None, dependencies_ok=None):
    """Judge HYPOTHETICAL post-change observations. Anything not supplied is NOT VERIFIED."""
    s = report["signal"]
    base, seen = s.get("baseline_value"), s["observed_value"]
    metric = "NOT VERIFIED"
    if base is not None and seen != base and len(readings) >= 3:
        ok = all(r <= base if seen > base else r >= base for r in readings[-3:])
        metric = "PASS" if ok else "FAIL"

    def state(value, good):
        return "NOT VERIFIED" if value is None else "PASS" if value is good else "FAIL"

    return [{"check": "{} back to baseline for 3 readings".format(s["metric"]), "result": metric},
            {"check": "Logged error does not recur", "result": state(error_recurs, False)},
            {"check": "Dependencies healthy", "result": state(dependencies_ok, True)}]


def compare_packages(old, new):
    rows = []
    for key in ("recommendations", "risk", "validation", "rollback"):
        a, b = old.get(key), new.get(key)
        if a != b:
            lines_a = [str(x) for x in (a if isinstance(a, list) else [a])]
            lines_b = [str(x) for x in (b if isinstance(b, list) else [b])]
            rows.append({"section": key, "removed": "; ".join(x for x in lines_a if x not in lines_b),
                         "added": "; ".join(x for x in lines_b if x not in lines_a)})
    return rows
