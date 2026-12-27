"""Reusable, read-only, agent-based investigation workflow.

The agent runs a fixed sequence of steps. Each step reads from the previous
step's output on an InvestigationContext and appends a trace entry. Evidence is
only ever read through EvidenceRepository (SQLite mode=ro + SELECT-only
authorizer); the only write is the agent's own case file in investigation_cases.
"""

import json
import math
import uuid
from dataclasses import asdict, dataclass, field
from typing import Callable, List, Optional

from nexus.config import Settings
from nexus.db import CaseLog, EvidenceRepository
from nexus.gemini import GeminiAnalyst
from nexus.planner import InvestigationPlanner
from nexus.tools import InvestigationTools
from nexus.masking import empty_counts, mask_mapping, mask_text, merge_counts
from nexus.models import AbnormalSignal, DiagnosisInput, EvidenceBundle, EvidenceItem, InvestigationReport
from nexus.reasoning import _impact, _ratio_like, allowed_evidence_ids, diagnose
from nexus.report import DATA_CLASSIFICATION, build_timeline, confidence_label, report_to_markdown
from nexus.timeutil import format_timestamp, now_timestamp, parse_timestamp

REPORT_VERSION = "1.0"
LOCAL_ANALYST = "local-evidence-engine"
ABNORMAL_THRESHOLD = 0.10


class InvalidSignalError(ValueError):
    """Raised when the abnormal signal cannot be investigated as supplied."""


@dataclass
class InvestigationContext:
    signal: AbnormalSignal
    case_id: str
    started_at: str
    clean_signal: dict = field(default_factory=dict)
    bundle: Optional[EvidenceBundle] = None
    asset_known: bool = True
    masking_counts: dict = field(default_factory=empty_counts)
    anomaly: dict = field(default_factory=dict)
    diagnosis: dict = field(default_factory=dict)
    ai_review: dict = field(default_factory=dict)
    planner_result: dict = field(default_factory=dict)
    report: Optional[InvestigationReport] = None
    markdown: str = ""
    limitations: List[str] = field(default_factory=list)
    trace: List[dict] = field(default_factory=list)

    def log(self, name, detail):
        self.trace.append({"name": name, "detail": detail})


@dataclass
class Step:
    name: str
    run: Callable[["InvestigationAgent", InvestigationContext], str]


class InvestigationAgent:
    """Orchestrates the investigation. Reuse one instance for many signals."""

    def __init__(self, settings: Settings, analyst: Optional[GeminiAnalyst] = None, save_cases=True):
        self.settings = settings
        self.analyst = analyst if analyst is not None else GeminiAnalyst(
            settings.gemini_api_key, settings.gemini_model
        )
        self.save_cases = save_cases
        self.steps = [
            Step("Signal intake", InvestigationAgent._intake),
            Step("Evidence collection (read-only)", InvestigationAgent._collect),
            Step("Sensitive data masking", InvestigationAgent._mask),
            Step("Autonomous investigation", InvestigationAgent._plan),
            Step("Anomaly check", InvestigationAgent._anomaly),
            Step("Hypothesis scoring and diagnosis", InvestigationAgent._diagnose),
            Step("AI analyst review", InvestigationAgent._review),
            Step("Report assembly", InvestigationAgent._assemble),
            Step("Case file storage", InvestigationAgent._store),
        ]

    def investigate(self, signal: AbnormalSignal) -> InvestigationReport:
        context = InvestigationContext(
            signal=signal,
            case_id="NX-" + uuid.uuid4().hex[:10].upper(),
            started_at=now_timestamp(),
        )
        for step in self.steps:
            detail = step.run(self, context)
            context.log(step.name, detail)
        return context.report

    # -- steps -------------------------------------------------------------

    def _intake(self, ctx):
        signal = ctx.signal
        asset_id = str(signal.asset_id or "").strip()
        metric = str(signal.metric or "").strip()
        unit = str(signal.unit or "").strip() or "unitless"
        if not asset_id:
            raise InvalidSignalError("Asset id is required.")
        if not metric:
            raise InvalidSignalError("Metric name is required.")
        observed = _number(signal.observed_value, "Observed value")
        baseline = None if signal.baseline_value in (None, "") else _number(signal.baseline_value, "Baseline value")
        try:
            timestamp = format_timestamp(parse_timestamp(signal.timestamp))
        except (TypeError, ValueError):
            raise InvalidSignalError("Timestamp must be ISO-8601 UTC, e.g. 2026-06-15T10:15:00Z.")
        description, counts = mask_text(signal.description or "")
        ctx.masking_counts = merge_counts(ctx.masking_counts, counts)
        ctx.clean_signal = {
            "label": signal.signal_id,
            "source": signal.source,
            "asset_id": asset_id,
            "metric": metric,
            "observed_value": observed,
            "baseline_value": baseline,
            "unit": unit,
            "timestamp": timestamp,
            "description": description,
        }
        return "Validated {metric} on {asset} at {ts}.".format(metric=metric, asset=asset_id, ts=timestamp)

    def _collect(self, ctx):
        s = ctx.clean_signal
        with EvidenceRepository(self.settings.db_path) as repo:
            ctx.bundle = repo.collect(s["asset_id"], s["timestamp"], self.settings)
        ctx.asset_known = s["asset_id"] in ctx.bundle.assets
        if not ctx.asset_known:
            ctx.limitations.append(
                "Asset {a} is not in the synthetic asset inventory, so no topology was retrieved.".format(a=s["asset_id"])
            )
        kinds = {}
        for item in ctx.bundle.items:
            kinds[item.kind] = kinds.get(item.kind, 0) + 1
        summary = ", ".join("{k}={n}".format(k=k, n=n) for k, n in sorted(kinds.items())) or "none"
        return (
            "SELECT-only queries on a mode=ro connection; {n} records across {a} asset(s) in scope ({s}). "
            "Window: -{lb} to +{la} min (changes -{cl} min)."
        ).format(
            n=len(ctx.bundle.items),
            a=len(ctx.bundle.assets) or 1,
            s=summary,
            lb=self.settings.evidence_lookback_minutes,
            la=self.settings.evidence_lookahead_minutes,
            cl=self.settings.change_lookback_minutes,
        )

    def _mask(self, ctx):
        masked_items = []
        counts = empty_counts()
        for item in ctx.bundle.items:
            detail, c1 = mask_text(item.detail)
            attributes, c2 = mask_mapping(dict(item.attributes))
            counts = merge_counts(counts, c1, c2)
            masked_items.append(
                EvidenceItem(
                    evidence_id=item.evidence_id,
                    kind=item.kind,
                    timestamp=item.timestamp,
                    asset_id=item.asset_id,
                    detail=detail,
                    attributes=attributes,
                )
            )
        ctx.bundle = EvidenceBundle(items=masked_items, assets=ctx.bundle.assets)
        ctx.masking_counts = merge_counts(ctx.masking_counts, counts)
        total = sum(ctx.masking_counts.values())
        return "Masked {t} sensitive value(s) before reasoning, display, storage, and any model call.".format(t=total)
    
    def _plan(self, ctx):
        signal = ctx.clean_signal

        tools = InvestigationTools(
            self.settings,
            signal["asset_id"],
            signal["timestamp"],
        )

        planner = InvestigationPlanner(
            api_key=self.settings.gemini_api_key,
            model=self.settings.gemini_model,
            max_steps=7,
        )

        result = planner.run(signal, tools)

        ctx.planner_result = result
        selected_ids = {
            record["evidence_id"]
            for record in result["evidence"]
        }

        selected_items = [
            item for item in ctx.bundle.items
            if item.evidence_id in selected_ids
        ]

        ctx.bundle = EvidenceBundle(
            items=selected_items,
            assets=ctx.bundle.assets,
        )

        if not selected_items:
            ctx.limitations.append(
                "The autonomous planner retrieved no usable evidence."
            )
        for entry in result["investigation_trace"]:
            ctx.log(
                "Investigation: " + entry["tool"],
                json.dumps(entry),
            )

        return (
            "Planner completed with status: "
            + result["status"]
            + ". Tool calls: "
            + str(result["tool_usage"]["tool_call_total"])
        )


    def _anomaly(self, ctx):
        s = ctx.clean_signal
        di = _diagnosis_input(s)
        if s["baseline_value"] is None:
            ctx.anomaly = {
                "baseline_supplied": False,
                "deviation": None,
                "abnormal": None,
                "note": "No baseline supplied; deviation could not be measured.",
            }
            ctx.limitations.append("No baseline was supplied, so the size of the deviation is unknown.")
        else:
            impact = _impact(di)
            if _ratio_like(di):
                kind = "absolute ratio change"
            elif "throughput" in s["metric"]:
                kind = "relative drop"
            else:
                kind = "relative change"
            abnormal = impact >= ABNORMAL_THRESHOLD
            ctx.anomaly = {
                "baseline_supplied": True,
                "deviation": round(impact, 4),
                "deviation_kind": kind,
                "abnormal": abnormal,
                "threshold": ABNORMAL_THRESHOLD,
                "note": "{kind} of {v:.2f} versus baseline ({state} the {t:.2f} threshold).".format(
                    kind=kind.capitalize(), v=impact, state="meets" if abnormal else "below", t=ABNORMAL_THRESHOLD
                ),
            }
        return ctx.anomaly["note"]

    def _diagnose(self, ctx):
        ctx.diagnosis = diagnose(_diagnosis_input(ctx.clean_signal), ctx.bundle)
        if ctx.anomaly.get("abnormal") is False and ctx.diagnosis["verdict"] == "incident":
            ctx.limitations.append("The deviation is below the abnormal threshold; treat the incident verdict with care.")
        h = ctx.diagnosis["hypothesis"]
        return "Scored {n} generic hypotheses; selected '{t}' (score {s:.1f}); verdict {v}.".format(
            n=len(ctx.diagnosis["alternatives"]) + (0 if h.hypothesis_id == "insufficient_evidence" else 1),
            t=h.title,
            s=h.score,
            v=ctx.diagnosis["verdict"],
        )

    def _review(self, ctx):
        if not self.analyst.enabled:
            ctx.ai_review = {
                "status": "skipped",
                "model": None,
                "error": "Gemini API key not configured; local evidence-based engine used.",
            }
            return ctx.ai_review["error"]
        d = ctx.diagnosis
        h = d["hypothesis"]
        payload = {
            "data_classification": DATA_CLASSIFICATION,
            "signal": ctx.clean_signal,
            "engine_result": {
                "verdict": d["verdict"],
                "severity": d["severity"],
                "failure_domain": d["failure_domain"],
                "root_cause": h.title,
                "summary": h.summary,
                "supporting_evidence_ids": h.evidence_ids,
                "alternatives": [
                    {"title": a.title, "score": a.score, "viable": a.viable, "reason": a.rejection_reason}
                    for a in d["alternatives"]
                ],
            },
            "evidence": [_evidence_dict(item) for item in ctx.bundle.items],
        }
        ctx.ai_review = self.analyst.review(payload, allowed_evidence_ids(ctx.bundle))
        status = ctx.ai_review["status"]
        if status == "accepted":
            return "Gemini ({m}) narrative accepted; all {n} cited evidence ids were retrieved.".format(
                m=ctx.ai_review["model"], n=len(ctx.ai_review["cited_evidence_ids"])
            )
        ctx.limitations.append(
            "Gemini review not used ({s}); the local evidence engine result stands.".format(s=status)
        )
        return "Gemini review {s}: {e}".format(s=status, e=ctx.ai_review.get("error"))

    def _assemble(self, ctx):
        d = ctx.diagnosis
        h = d["hypothesis"]
        conf = d["confidence"]
        score = conf.score
        explanation = list(conf.explanation)
       
        review = dict(ctx.ai_review)

        planner = ctx.planner_result
        planner_calls = planner.get("model_calls", 0)
        planner_tokens = planner.get("known_total_tokens", 0)

        review_calls = review.get("model_calls", 0)
        review_usage = review.get("usage", {})
        review_tokens = review_usage.get("total_tokens")

        tokens_complete = (
            planner.get("token_usage_complete", True)
            and (
                review_calls == 0
                or review_tokens is not None
            )
        )

        review["planner"] = {
            "status": planner.get("status"),
            "investigation_trace": planner.get(
                "investigation_trace", []
            ),
            "tool_usage": planner.get("tool_usage", {}),
            "model": planner.get("model"),
            "model_calls": planner_calls,
            "known_total_tokens": planner_tokens,
            "read_only": planner.get("read_only", False),
        }

        review["usage_summary"] = {
            "model": self.settings.gemini_model,
            "planner_model_calls": planner_calls,
            "review_model_calls": review_calls,
            "total_model_calls": planner_calls + review_calls,
            "planner_tool_calls": planner.get(
                "tool_usage", {}
            ).get("tool_call_total", 0),
            "known_total_tokens": (
                planner_tokens + (review_tokens or 0)
            ),
            "token_usage_complete": tokens_complete,
            "successful_calls": planner.get("successful_calls", 0) + int(review_usage.get("model_version") is not None or review_tokens is not None),
            "known_input_tokens": planner.get("input_tokens", 0) + (review_usage.get("input_tokens") or 0),
            "known_output_tokens": planner.get("output_tokens", 0) + (review_usage.get("output_tokens") or 0),
            "temperature": 0.2,
            "seed": None,
            "external_services": (
                ["Google Gemini API"]
                if planner_calls + review_calls > 0
                else []
            ),
        }

        accepted = review.get("status") == "accepted"
        if accepted and review.get("agrees_with_engine") is False:
            score = round(max(0.15, score - 0.10), 2)
            explanation.append("Lowered by 0.10 because the AI analyst review disagreed with the evidence engine.")
        elif accepted:
            explanation.append("The AI analyst review agreed with the evidence engine using only retrieved evidence.")
        chain_ids = set()
        for link in h.chain:
            chain_ids.update(link.evidence_ids)
        mode = "gemini-assisted" if accepted else "local-fallback"
        analyst = LOCAL_ANALYST + (" + gemini:" + str(review.get("model")) if accepted else "")
        limitations = [
            "All records are synthetic demo data; this is not a real incident.",
            "Only evidence within the retrieval window and dependency scope was examined.",
        ] + ctx.limitations
        ctx.report = InvestigationReport(
            report_version=REPORT_VERSION,
            case_id=ctx.case_id,
            generated_at=now_timestamp(),
            data_classification=DATA_CLASSIFICATION,
            investigation_mode=mode,
            analyst=analyst,
            signal=ctx.clean_signal,
            verdict=d["verdict"],
            severity=d["severity"],
            severity_explanation=d["severity_explanation"],
            failure_domain=d["failure_domain"],
            root_cause={
                "hypothesis_id": h.hypothesis_id,
                "title": h.title,
                "summary": h.summary,
                "failure_domain": d["failure_domain"],
                "evidence_ids": h.evidence_ids,
            },
            causal_chain=[asdict(link) for link in h.chain],
            ruled_out=[
                {
                    "hypothesis_id": a.hypothesis_id,
                    "title": a.title,
                    "score": a.score,
                    "viable": a.viable,
                    "false_alarm": a.false_alarm,
                    "reason": a.rejection_reason,
                }
                for a in d["alternatives"]
            ],
            confidence={
                "score": score,
                "label": confidence_label(score),
                "method": conf.method,
                "explanation": explanation,
            },
            evidence=[_evidence_dict(item) for item in ctx.bundle.items],
            masking={
                "applied": True,
                "counts": ctx.masking_counts,
                "note": (
                    "Secrets, emails, phone numbers, and personal names are masked before "
                    "display, storage, and model calls."
                ),
            },
            limitations=limitations,
            trace=[],
            narrative=review.get("narrative") if accepted else None,
            anomaly=ctx.anomaly,
            timeline=build_timeline(ctx.clean_signal, ctx.bundle.items, chain_ids),
            ai_review=review,
        )
        return "Built report {c}: {v}, severity {s}, confidence {p:.2f}.".format(
            c=ctx.case_id, v=ctx.report.verdict, s=ctx.report.severity, p=score
        )

    def _store(self, ctx):
        if self.save_cases:
            detail = "Inserted case {c} into investigation_cases (evidence tables untouched).".format(c=ctx.case_id)
        else:
            detail = "Case storage disabled for this run."
        ctx.report.trace = list(ctx.trace) + [{"name": "Case file storage", "detail": detail}]
        ctx.markdown = report_to_markdown(ctx.report.to_dict())
        if self.save_cases:
            with CaseLog(self.settings.db_path) as log:
                log.save(
                    ctx.case_id,
                    ctx.report.generated_at,
                    json.dumps(ctx.clean_signal),
                    json.dumps(ctx.report.to_dict()),
                    ctx.markdown,
                )
        return detail


def investigate(settings, signal, analyst=None, save_cases=True):
    """Convenience wrapper returning (report_dict, markdown)."""
    report = InvestigationAgent(settings, analyst=analyst, save_cases=save_cases).investigate(signal)
    data = report.to_dict()
    return data, report_to_markdown(data)


def _diagnosis_input(s):
    return DiagnosisInput(
        asset_id=s["asset_id"],
        metric=s["metric"],
        observed_value=s["observed_value"],
        baseline_value=s["baseline_value"],
        unit=s["unit"],
        timestamp=s["timestamp"],
    )


def _evidence_dict(item):
    return {
        "evidence_id": item.evidence_id,
        "kind": item.kind,
        "timestamp": item.timestamp,
        "asset_id": item.asset_id,
        "detail": item.detail,
        "attributes": item.attributes,
    }


def _number(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise InvalidSignalError("{l} must be a number.".format(l=label))
    if math.isnan(number) or math.isinf(number):
        raise InvalidSignalError("{l} must be a finite number.".format(l=label))
    return number
