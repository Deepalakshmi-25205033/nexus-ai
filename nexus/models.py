"""Data records passed between the investigation steps."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class AbnormalSignal:
    """Operator-supplied abnormal signal. The id is a label only and is not a diagnosis key."""

    asset_id: str
    metric: str
    observed_value: float
    unit: str
    timestamp: str
    baseline_value: Optional[float] = None
    description: str = ""
    source: str = "manual"
    signal_id: Optional[str] = None


@dataclass
class DiagnosisInput:
    """Fields the reasoner is allowed to see. Preset ids are intentionally absent."""

    asset_id: str
    metric: str
    observed_value: float
    baseline_value: Optional[float]
    unit: str
    timestamp: str


@dataclass
class EvidenceItem:
    evidence_id: str
    kind: str
    timestamp: str
    asset_id: str
    detail: str
    attributes: Dict[str, object] = field(default_factory=dict)


@dataclass
class AssetRecord:
    asset_id: str
    name: str
    domain: str
    parent_asset_id: Optional[str]


@dataclass
class EvidenceBundle:
    items: List[EvidenceItem]
    assets: Dict[str, AssetRecord]

    def of_kind(self, kind):
        return [item for item in self.items if item.kind == kind]


@dataclass
class ChainLink:
    order: int
    timestamp: str
    summary: str
    evidence_ids: List[str]


@dataclass
class Hypothesis:
    hypothesis_id: str
    title: str
    score: float
    priority: int
    viable: bool
    false_alarm: bool
    failure_domain: str
    evidence_ids: List[str]
    summary: str
    chain: List[ChainLink]
    rejection_reason: str


@dataclass
class Confidence:
    score: float
    method: str
    explanation: List[str]


@dataclass
class Assessment:
    verdict: str
    severity: str
    severity_explanation: str
    failure_domain: str
    hypothesis: Hypothesis
    alternatives: List[Hypothesis]
    confidence: Confidence
    analyst: str
    narrative: Optional[str] = None
    limitations: List[str] = field(default_factory=list)


@dataclass
class TraceStep:
    name: str
    detail: str


@dataclass
class InvestigationReport:
    report_version: str
    case_id: str
    generated_at: str
    data_classification: str
    investigation_mode: str
    analyst: str
    signal: Dict[str, object]
    verdict: str
    severity: str
    severity_explanation: str
    failure_domain: str
    root_cause: Dict[str, object]
    causal_chain: List[Dict[str, object]]
    ruled_out: List[Dict[str, object]]
    confidence: Dict[str, object]
    evidence: List[Dict[str, object]]
    masking: Dict[str, object]
    limitations: List[str]
    trace: List[Dict[str, str]]
    narrative: Optional[str] = None
    anomaly: Dict[str, object] = field(default_factory=dict)
    timeline: List[Dict[str, object]] = field(default_factory=list)
    ai_review: Dict[str, object] = field(default_factory=dict)

    def to_dict(self):
        return {
            "report_version": self.report_version,
            "case_id": self.case_id,
            "generated_at": self.generated_at,
            "data_classification": self.data_classification,
            "investigation_mode": self.investigation_mode,
            "analyst": self.analyst,
            "signal": self.signal,
            "verdict": self.verdict,
            "severity": self.severity,
            "severity_explanation": self.severity_explanation,
            "failure_domain": self.failure_domain,
            "root_cause": self.root_cause,
            "causal_chain": self.causal_chain,
            "ruled_out": self.ruled_out,
            "confidence": self.confidence,
            "evidence": self.evidence,
            "masking": self.masking,
            "limitations": self.limitations,
            "trace": self.trace,
            "narrative": self.narrative,
            "anomaly": self.anomaly,
            "timeline": self.timeline,
            "ai_review": self.ai_review,
        }
