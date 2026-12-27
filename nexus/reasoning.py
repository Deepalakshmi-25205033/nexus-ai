"""Score generic failure hypotheses from retrieved evidence.

This module has no scenario catalogue. A hypothesis is selected only when the
records in the bundle support it.
"""

from nexus.models import ChainLink, Confidence, DiagnosisInput, Hypothesis

RESOURCE_HINTS = (
    "pool exhausted",
    "too many connections",
    "out of memory",
    "disk full",
    "queue full",
    "saturation",
)
UPSTREAM_HINTS = ("timeout", "upstream", "unavailable", "connection refused", "timed out")
PLANNED_HINTS = ("planned", "maintenance", "scheduled")
SENSOR_HINTS = ("temperature", "humidity", "vibration", "pressure")
OPERATIONAL_HINTS = ("throughput", "success_rate", "availability")
SUPPORT_THRESHOLD = 5
MAINTENANCE_THRESHOLD = 6
CONFIDENCE_METHOD = (
    "Retrieved support count, gap versus the next hypothesis, and whether logs, "
    "metrics, and topology or change records were retrieved. The score is capped at 0.92."
)


def diagnose(signal, bundle):
    """Return the best supported hypothesis, or an explicit insufficient-evidence result."""
    hypotheses = [
        _planned_maintenance(signal, bundle),
        _telemetry_nuisance(signal, bundle),
        _resource_exhaustion(signal, bundle),
        _upstream_dependency(signal, bundle),
        _recent_change(signal, bundle),
        _local_component_fault(signal, bundle),
    ]
    viable = [item for item in hypotheses if item.viable]
    if not viable:
        selected = _insufficient(signal)
        verdict = "inconclusive"
    else:
        selected = max(viable, key=lambda item: (item.score, item.priority))
        verdict = "false_alarm" if selected.false_alarm else "incident"
    severity, severity_explanation = _severity(signal, selected)
    confidence = _confidence(selected, hypotheses, bundle)
    return {
        "verdict": verdict,
        "severity": severity,
        "severity_explanation": severity_explanation,
        "failure_domain": selected.failure_domain if verdict != "inconclusive" else "unknown",
        "hypothesis": selected,
        "alternatives": [item for item in hypotheses if item.hypothesis_id != selected.hypothesis_id],
        "confidence": confidence,
    }


def describe_evidence(item):
    """Human-readable one-line description of a retrieved evidence record."""
    return _describe(item)


def allowed_evidence_ids(bundle):
    return {item.evidence_id for item in bundle.items} | {"signal:input"}


def _planned_maintenance(signal, bundle):
    windows = bundle.of_kind("maintenance")
    unexpected = [
        item
        for item in bundle.of_kind("log")
        if _is_error(item) and not _contains(item.detail, PLANNED_HINTS)
    ]
    planned_mentions = [
        item
        for item in bundle.items
        if item.kind in {"log", "event", "maintenance"} and _contains(item.detail, PLANNED_HINTS)
    ]
    score = (5 if windows else 0) + (3 if planned_mentions else 0)
    viable = bool(windows) and not unexpected and score >= MAINTENANCE_THRESHOLD
    if not windows:
        rationale = "No retrieved maintenance window covers the signal time for the assets in scope."
    elif unexpected:
        rationale = (
            "A maintenance window was retrieved, and unexpected error logs were also retrieved, "
            "so planned work does not explain the signal by itself."
        )
    else:
        rationale = "A covering maintenance window was retrieved and no unexpected error logs were retrieved."
    evidence = _ordered(windows + planned_mentions)
    return _hypothesis(
        hypothesis_id="planned_maintenance",
        title="Planned maintenance",
        score=score,
        priority=60,
        viable=viable,
        false_alarm=True,
        failure_domain=_domain(bundle, signal.asset_id, "equipment"),
        evidence=evidence,
        summary=_join_summary(signal, evidence, "The signal time falls inside retrieved planned maintenance."),
        rationale=rationale,
    )


def _telemetry_nuisance(signal, bundle):
    if not _contains(signal.metric, SENSOR_HINTS):
        return _hypothesis(
            hypothesis_id="telemetry_nuisance",
            title="Telemetry nuisance",
            score=0,
            priority=50,
            viable=False,
            false_alarm=True,
            failure_domain="sensing",
            evidence=[],
            summary="",
            rationale="The signal metric is not a sensor metric, so a telemetry-nuisance explanation was not scored.",
        )
    samples = _metric_series(bundle, signal.asset_id, signal.metric)
    stuck = len(samples) >= 4 and _range(samples) <= 0.05
    errors = [item for item in bundle.of_kind("log") if item.asset_id == signal.asset_id and _is_error(item)]
    healthy = _healthy_operations(bundle, signal.metric)
    score = 7 if stuck and not errors and healthy else 0
    viable = score >= MAINTENANCE_THRESHOLD
    if viable:
        rationale = (
            "The sensor metric is flat across retrieved samples, no error log was retrieved for that asset, "
            "and a related operational metric stays in a narrow positive band."
        )
    else:
        rationale = (
            "Retrieved sensor samples, error logs, or operational metrics do not support a telemetry-only explanation."
        )
    evidence = samples + healthy
    return _hypothesis(
        hypothesis_id="telemetry_nuisance",
        title="Telemetry nuisance",
        score=score,
        priority=50,
        viable=viable,
        false_alarm=True,
        failure_domain="sensing",
        evidence=evidence,
        summary=_join_summary(
            signal,
            evidence,
            "The sensor reading is stuck while retrieved operational throughput stays in a narrow band.",
        ),
        rationale=rationale,
    )


def _resource_exhaustion(signal, bundle):
    graph = _upstream_graph(bundle)
    saturated = {}
    for item in bundle.of_kind("metric"):
        capacity = item.attributes.get("capacity")
        if capacity in (None, 0):
            continue
        if float(item.attributes["value"]) / float(capacity) >= 0.85:
            saturated.setdefault(item.asset_id, []).append(item)
    matched_logs = {}
    for asset_id, samples in saturated.items():
        logs = [
            item
            for item in bundle.of_kind("log")
            if item.asset_id == asset_id and _is_error(item) and _contains(item.detail, RESOURCE_HINTS)
        ]
        if logs:
            matched_logs[asset_id] = (samples, logs)
    if not matched_logs:
        return _hypothesis(
            hypothesis_id="resource_exhaustion",
            title="Resource exhaustion",
            score=0,
            priority=40,
            viable=False,
            false_alarm=False,
            failure_domain="unknown",
            evidence=[],
            summary="",
            rationale="No retrieved metric at or above 85 percent of capacity shares an asset with a resource-pressure error log.",
        )
    chosen = _furthest(set(matched_logs), graph)[0]
    samples, logs = matched_logs[chosen]
    samples = sorted(samples, key=lambda item: item.timestamp)
    downstream = [
        item
        for item in bundle.of_kind("log")
        if item.asset_id != chosen and _is_error(item) and _contains(item.detail, UPSTREAM_HINTS)
    ]
    dependencies = [
        item
        for item in bundle.of_kind("dependency")
        if item.attributes.get("upstream_asset_id") == chosen
        or item.attributes.get("downstream_asset_id") == chosen
    ]
    evidence = [samples[0], logs[0]] + downstream[:3] + dependencies
    first_log = logs[0]
    summary = (
        "Asset {asset} metric {metric} reached {value} against capacity {capacity} at {ts}. "
        "Log {log_id} on that asset says: {detail}"
    ).format(
        asset=chosen,
        metric=samples[0].attributes["metric"],
        value=samples[0].attributes["value"],
        capacity=samples[0].attributes["capacity"],
        ts=samples[0].timestamp,
        log_id=first_log.evidence_id,
        detail=_excerpt(first_log.detail),
    )
    return _hypothesis(
        hypothesis_id="resource_exhaustion",
        title="Resource exhaustion",
        score=9,
        priority=40,
        viable=True,
        false_alarm=False,
        failure_domain=_domain(bundle, chosen, "unknown"),
        evidence=evidence,
        summary=_join_summary(signal, evidence, summary),
        rationale=(
            "Retrieved capacity metrics and an error log on the same asset describe resource pressure. "
            "That asset is the furthest matching upstream asset in the retrieved dependency graph."
        ),
    )


def _upstream_dependency(signal, bundle):
    ancestors = _ancestors(_upstream_graph(bundle), signal.asset_id)
    upstream_logs = [
        item for item in bundle.of_kind("log") if item.asset_id in ancestors and _is_error(item)
    ]
    local_hints = [
        item
        for item in bundle.of_kind("log")
        if item.asset_id == signal.asset_id and _is_error(item) and _contains(item.detail, UPSTREAM_HINTS)
    ]
    assets = []
    for item in upstream_logs:
        if item.asset_id not in assets:
            assets.append(item.asset_id)
    if not assets or not local_hints:
        return _hypothesis(
            hypothesis_id="upstream_dependency",
            title="Upstream dependency",
            score=0,
            priority=20,
            viable=False,
            false_alarm=False,
            failure_domain="unknown",
            evidence=[],
            summary="",
            rationale="Retrieved records do not show both an upstream error and a local error that points upstream.",
        )
    score = 4 + min(3, len(assets))
    furthest = _furthest(set(assets), _upstream_graph(bundle))[0]
    dependencies = [
        item
        for item in bundle.of_kind("dependency")
        if item.attributes.get("upstream_asset_id") in assets
        or item.attributes.get("downstream_asset_id") in assets
    ]
    evidence = upstream_logs + local_hints + dependencies
    return _hypothesis(
        hypothesis_id="upstream_dependency",
        title="Upstream dependency",
        score=score,
        priority=20,
        viable=score >= SUPPORT_THRESHOLD,
        false_alarm=False,
        failure_domain=_domain(bundle, furthest, "unknown"),
        evidence=evidence,
        summary=_join_summary(
            signal,
            evidence,
            "Errors were retrieved on upstream assets {assets}, and the signal asset logged an upstream communication failure.".format(
                assets=", ".join(assets)
            ),
        ),
        rationale="Upstream error logs and a local upstream-communication error were both retrieved.",
    )


def _recent_change(signal, bundle):
    changes = [item for item in bundle.of_kind("change") if item.timestamp <= signal.timestamp]
    if not changes:
        return _hypothesis(
            hypothesis_id="recent_change",
            title="Recent change",
            score=0,
            priority=30,
            viable=False,
            false_alarm=False,
            failure_domain="unknown",
            evidence=[],
            summary="",
            rationale="No change record was retrieved in the lookback window before the signal.",
        )
    change = sorted(changes, key=lambda item: item.timestamp)[-1]
    errors = [
        item
        for item in bundle.of_kind("log")
        if item.asset_id == change.asset_id and _is_error(item) and item.timestamp >= change.timestamp
    ]
    score = 4 + min(4, len(errors)) if errors else 1
    evidence = [change] + errors
    return _hypothesis(
        hypothesis_id="recent_change",
        title="Recent change",
        score=score,
        priority=30,
        viable=bool(errors) and score >= SUPPORT_THRESHOLD,
        false_alarm=False,
        failure_domain=_domain(bundle, change.asset_id, "unknown"),
        evidence=evidence,
        summary=_join_summary(
            signal,
            evidence,
            "Change {change_id} ({change_type}) at {ts} on {asset} precedes {count} retrieved error log(s) on that asset.".format(
                change_id=change.evidence_id,
                change_type=change.attributes.get("change_type", ""),
                ts=change.timestamp,
                asset=change.asset_id,
                count=len(errors),
            ),
        ),
        rationale="A retrieved change is followed by error logs on the same asset."
        if errors
        else "A change was retrieved, but no later error log on that asset was retrieved.",
    )


def _local_component_fault(signal, bundle):
    errors = [item for item in bundle.of_kind("log") if item.asset_id == signal.asset_id and _is_error(item)]
    bonus = 2 if _impact(signal) >= 0.25 else 0
    score = (min(4, len(errors)) + bonus) if errors else 0
    return _hypothesis(
        hypothesis_id="local_component_fault",
        title="Local component fault",
        score=score,
        priority=10,
        viable=bool(errors) and score >= SUPPORT_THRESHOLD,
        false_alarm=False,
        failure_domain=_domain(bundle, signal.asset_id, "unknown"),
        evidence=errors,
        summary=_join_summary(
            signal,
            errors,
            "Error logs were retrieved on the signal asset {asset}.".format(asset=signal.asset_id),
        ),
        rationale="Error logs on the signal asset were retrieved."
        if errors
        else "No error log was retrieved on the signal asset.",
    )


def _insufficient(signal):
    return Hypothesis(
        hypothesis_id="insufficient_evidence",
        title="Insufficient evidence",
        score=0,
        priority=0,
        viable=False,
        false_alarm=False,
        failure_domain="unknown",
        evidence_ids=["signal:input"],
        summary=(
            "Retrieved evidence does not establish a root cause for {metric} on {asset} at {ts}."
        ).format(metric=signal.metric, asset=signal.asset_id, timestamp=signal.timestamp, ts=signal.timestamp),
        chain=[
            ChainLink(
                order=1,
                timestamp=signal.timestamp,
                summary=_symptom(signal),
                evidence_ids=["signal:input"],
            )
        ],
        rejection_reason="No generic hypothesis reached its support threshold on the retrieved records.",
    )


def _hypothesis(
    hypothesis_id,
    title,
    score,
    priority,
    viable,
    false_alarm,
    failure_domain,
    evidence,
    summary,
    rationale,
):
    ordered = _ordered(evidence)
    links = []
    seen = []
    for item in ordered:
        if item.evidence_id in seen:
            continue
        seen.append(item.evidence_id)
        links.append(
            ChainLink(
                order=len(links) + 1,
                timestamp=item.timestamp,
                summary=_describe(item),
                evidence_ids=[item.evidence_id],
            )
        )
    evidence_ids = list(seen)
    if "signal:input" not in evidence_ids:
        evidence_ids.append("signal:input")
    if not links:
        links = [
            ChainLink(
                order=1,
                timestamp="",
                summary=summary or rationale,
                evidence_ids=["signal:input"],
            )
        ]
    return Hypothesis(
        hypothesis_id=hypothesis_id,
        title=title,
        score=float(score),
        priority=priority,
        viable=viable,
        false_alarm=false_alarm,
        failure_domain=failure_domain,
        evidence_ids=evidence_ids,
        summary=summary,
        chain=links,
        rejection_reason=rationale,
    )


def _severity(signal, hypothesis):
    if hypothesis.hypothesis_id == "insufficient_evidence":
        return "none", "Severity is none because the evidence does not establish an incident."
    if hypothesis.false_alarm:
        return "none", "Severity is none because the signal is explained as a false alarm by retrieved records."
    impact = _impact(signal)
    if _ratio_like(signal):
        if impact >= 0.50:
            band = "critical"
        elif impact >= 0.25:
            band = "high"
        elif impact >= 0.10:
            band = "medium"
        else:
            band = "low"
        explanation = (
            "The absolute change in ratio-like metric {metric} is {impact:.2f}. "
            "Bands are critical at 0.50, high at 0.25, and medium at 0.10."
        ).format(metric=signal.metric, impact=impact)
        return band, explanation
    if "throughput" in signal.metric and signal.baseline_value not in (None, 0):
        drop = max(0.0, (float(signal.baseline_value) - float(signal.observed_value)) / abs(float(signal.baseline_value)))
        if drop >= 0.80:
            band = "critical"
        elif drop >= 0.40:
            band = "high"
        elif drop >= 0.15:
            band = "medium"
        else:
            band = "low"
        return band, (
            "Throughput dropped by {drop:.0%} from the supplied baseline. "
            "Bands are critical at 80%, high at 40%, and medium at 15%."
        ).format(drop=drop)
    return "low", "The metric has no ratio or throughput band, so severity stays low."


def _confidence(selected, hypotheses, bundle):
    support = len([item for item in selected.evidence_ids if item != "signal:input"])
    others = [item.score for item in hypotheses if item.hypothesis_id != selected.hypothesis_id]
    runner_up = max(others) if others else 0
    kinds = {item.kind for item in bundle.items}
    completeness = 0
    present = []
    if {"log", "event"} & kinds:
        completeness += 0.34
        present.append("logs or events")
    if "metric" in kinds:
        completeness += 0.33
        present.append("metrics")
    if {"dependency", "maintenance", "change"} & kinds:
        completeness += 0.33
        present.append("topology, maintenance, or change records")
    if selected.hypothesis_id == "insufficient_evidence":
        score = 0.18 + 0.12 * completeness
        explanation = [
            "No hypothesis reached the support threshold.",
            "The highest competing hypothesis score was {score:.1f}.".format(score=runner_up),
            "Confidence stays low because a root cause was not established.",
        ]
    else:
        margin = min(1.0, max(0.0, (selected.score - runner_up) / max(selected.score, 1e-9)))
        score = 0.30 + min(0.28, 0.05 * support) + 0.20 * margin + 0.10 * completeness
        if selected.false_alarm:
            score += 0.05
        explanation = [
            "{count} retrieved record(s) support the selected hypothesis, apart from the input signal.".format(
                count=support
            ),
            "The selected score is {selected:.1f} and the next hypothesis score is {other:.1f}.".format(
                selected=selected.score,
                other=runner_up,
            ),
            "Retrieved context includes {parts}.".format(parts=", ".join(present) if present else "no supporting kinds"),
        ]
    score = round(min(0.92, max(0.15, score)), 2)
    explanation.append("The score is capped at 0.92 because records outside this window were not retrieved.")
    return Confidence(score=score, method=CONFIDENCE_METHOD, explanation=explanation)


def _join_summary(signal, evidence, text):
    if not text:
        text = "Retrieved records support this hypothesis."
    return text + " " + _symptom(signal)


def _symptom(signal):
    baseline = "unknown" if signal.baseline_value is None else signal.baseline_value
    return (
        "The input signal {metric} on {asset} at {ts} observed {value} {unit} against baseline {baseline}."
    ).format(
        metric=signal.metric,
        asset=signal.asset_id,
        ts=signal.timestamp,
        value=signal.observed_value,
        unit=signal.unit,
        baseline=baseline,
    )


def _describe(item):
    if item.kind == "log":
        return (
            "At {ts}, asset {asset} recorded {severity} log {eid} ({component}): {detail}"
        ).format(
            ts=item.timestamp,
            asset=item.asset_id,
            severity=item.attributes.get("severity", ""),
            eid=item.evidence_id,
            component=item.attributes.get("component", ""),
            detail=_excerpt(item.detail),
        )
    if item.kind == "metric":
        capacity = item.attributes.get("capacity")
        return (
            "At {ts}, asset {asset} metric {metric} was {value}{capacity} ({eid})."
        ).format(
            ts=item.timestamp,
            asset=item.asset_id,
            metric=item.attributes.get("metric", ""),
            value=item.attributes.get("value", ""),
            capacity="" if capacity is None else " with capacity {c}".format(c=capacity),
            eid=item.evidence_id,
        )
    if item.kind == "change":
        return "At {ts}, asset {asset} change {eid} type {kind}: {detail}".format(
            ts=item.timestamp,
            asset=item.asset_id,
            eid=item.evidence_id,
            kind=item.attributes.get("change_type", ""),
            detail=_excerpt(item.detail),
        )
    if item.kind == "maintenance":
        return "Maintenance window {eid} for {asset} runs {start} to {end}: {detail}".format(
            eid=item.evidence_id,
            asset=item.asset_id,
            start=item.attributes.get("starts_at", item.timestamp),
            end=item.attributes.get("ends_at", ""),
            detail=_excerpt(item.detail),
        )
    if item.kind == "event":
        return "At {ts}, asset {asset} event {eid} type {kind}: {detail}".format(
            ts=item.timestamp,
            asset=item.asset_id,
            eid=item.evidence_id,
            kind=item.attributes.get("event_type", ""),
            detail=_excerpt(item.detail),
        )
    if item.kind == "dependency":
        return "Dependency {eid}: {detail}".format(eid=item.evidence_id, detail=item.detail)
    return "{eid}: {detail}".format(eid=item.evidence_id, detail=_excerpt(item.detail))


def _ordered(items):
    unique = []
    seen = set()
    for item in items:
        if item.evidence_id in seen:
            continue
        seen.add(item.evidence_id)
        unique.append(item)
    return sorted(unique, key=lambda item: (item.timestamp or "", item.evidence_id))


def _healthy_operations(bundle, signal_metric):
    grouped = {}
    for item in bundle.of_kind("metric"):
        metric = str(item.attributes.get("metric", ""))
        if metric == signal_metric or not _contains(metric, OPERATIONAL_HINTS):
            continue
        grouped.setdefault((item.asset_id, metric), []).append(item)
    healthy = []
    for samples in grouped.values():
        if len(samples) < 3:
            continue
        values = [float(item.attributes["value"]) for item in samples]
        mean = sum(values) / len(values)
        if mean <= 0:
            continue
        if (max(values) - min(values)) / max(abs(mean), 1e-9) < 0.25:
            healthy.extend(samples)
    return healthy


def _metric_series(bundle, asset_id, metric):
    return [
        item
        for item in bundle.of_kind("metric")
        if item.asset_id == asset_id and item.attributes.get("metric") == metric
    ]


def _range(samples):
    values = [float(item.attributes["value"]) for item in samples]
    return max(values) - min(values)


def _upstream_graph(bundle):
    graph = {}
    for item in bundle.of_kind("dependency"):
        graph.setdefault(item.attributes["downstream_asset_id"], set()).add(item.attributes["upstream_asset_id"])
    return graph


def _ancestors(graph, origin):
    seen = set()
    stack = list(graph.get(origin, ()))
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        stack.extend(graph.get(node, ()))
    return seen


def _furthest(asset_ids, graph):
    ordered = sorted(asset_ids)
    furthest = []
    for asset_id in ordered:
        if not any(other != asset_id and other in _ancestors(graph, asset_id) for other in ordered):
            furthest.append(asset_id)
    return furthest or ordered


def _domain(bundle, asset_id, default):
    record = bundle.assets.get(asset_id)
    if record is None:
        return default
    return record.domain


def _is_error(item):
    return str(item.attributes.get("severity", "")).upper() == "ERROR"


def _contains(text, hints):
    lowered = str(text).lower()
    return any(hint in lowered for hint in hints)


def _ratio_like(signal):
    metric = signal.metric.lower()
    return signal.unit.lower() in {"ratio", "percent"} or metric.endswith("_rate") or "packet_loss" in metric


def _impact(signal):
    if signal.baseline_value is None:
        return 0
    observed = float(signal.observed_value)
    baseline = float(signal.baseline_value)
    if signal.unit.lower() == "percent":
        observed /= 100.0
        baseline /= 100.0
    if _ratio_like(signal):
        return abs(observed - baseline)
    if "throughput" in signal.metric and baseline != 0:
        return max(0.0, (baseline - observed) / abs(baseline))
    if baseline == 0:
        return abs(observed)
    return abs(observed - baseline) / abs(baseline)


def _excerpt(text, limit=180):
    compact = " ".join(str(text).split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."
