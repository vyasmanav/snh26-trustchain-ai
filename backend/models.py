from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class Claim(BaseModel):
    field: str
    value: Any


class Evidence(BaseModel):
    id: str
    type: str
    source: str
    source_reliability: float = Field(ge=0.0, le=1.0)
    raw_reliability: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    learned_reliability: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    timestamp: str
    content: str
    claims: list[Claim] = []


class EvidenceInput(BaseModel):
    id: Optional[str] = None
    type: str
    source: str
    source_reliability: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    timestamp: Optional[str] = None
    content: str
    claims: list[Claim] = []


class CreateCaseRequest(BaseModel):
    case_id: Optional[str] = None
    applicant_name: str = Field(min_length=1, max_length=120)
    loan_amount: float = Field(gt=0)
    evidence: list[EvidenceInput] = Field(min_length=1)
    auto_decide: bool = True


class ReasoningStep(BaseModel):
    step: int
    claim: str
    cites: list[str] = []


class Conflict(BaseModel):
    between: list[str]
    field: str
    detail: str
    severity: Optional[Literal["LOW", "MEDIUM", "HIGH"]] = None


class PolicyCheck(BaseModel):
    rule: str
    passed: bool
    detail: str = ""
    margin: Optional[float] = None


class ConfidenceBreakdown(BaseModel):
    evidence_coverage: float = Field(ge=0.0, le=1.0)
    source_trust_score: float = Field(ge=0.0, le=1.0)
    conflict_penalty: float = Field(ge=0.0, le=1.0)
    missing_info_penalty: float = Field(ge=0.0, le=1.0)
    policy_margin_score: float = Field(ge=0.0, le=1.0)
    epistemic_uncertainty: float = Field(ge=0.0, le=1.0)
    aleatoric_uncertainty: float = Field(ge=0.0, le=1.0)
    calibration_multiplier: float = Field(ge=0.1, le=2.0)
    raw_score: float = Field(ge=0.0, le=1.0)
    calibrated_score: float = Field(ge=0.0, le=1.0)


class SelfAuditReport(BaseModel):
    audit_verdict: Literal["SOUND", "CAUTION", "FLAGGED_FOR_REVIEW"]
    audit_risk_score: int = Field(ge=0, le=100)
    citation_integrity: str
    devils_advocate: str
    ignored_evidence: list[str] = []
    reliability_inversions: list[str] = []
    guardrail_triggered: bool = False
    guardrail_reason: Optional[str] = None
    findings: list[str] = []


class ProvenanceRecord(BaseModel):
    evidence_id: str
    source: str
    origin_type: str
    verification_status: Literal["VERIFIED", "PARTIAL", "UNVERIFIED"]
    raw_reliability: float = Field(ge=0.0, le=1.0)
    learned_reliability: float = Field(ge=0.0, le=1.0)
    reliability_delta: float
    used_in_reasoning: bool


class CounterfactualRequest(BaseModel):
    resolve_conflicts: bool = False
    drop_unreliable_sources: bool = False
    supply_missing_info: bool = False
    policy_profile: Literal["standard", "conservative", "growth"] = "standard"
    monthly_income: Optional[float] = Field(default=None, gt=0)
    emi: Optional[float] = Field(default=None, ge=0)
    credit_score: Optional[float] = Field(default=None, ge=300, le=900)
    employment_years: Optional[float] = Field(default=None, ge=0)
    loan_amount: Optional[float] = Field(default=None, gt=0)


class ExtractClaimsRequest(BaseModel):
    text: str = Field(min_length=3, max_length=4000)


class StressTestRequest(BaseModel):
    max_dti_pct: float = Field(default=40.0, ge=15.0, le=70.0)
    min_credit_score: int = Field(default=650, ge=450, le=850)
    min_employment_years: float = Field(default=1.0, ge=0.0, le=10.0)
    max_lti: float = Field(default=5.0, ge=1.0, le=12.0)


class RecallScanRequest(BaseModel):
    faulty_source: Optional[str] = None
    faulty_evidence_id: Optional[str] = None
    reliability_threshold: float = Field(default=0.60, ge=0.1, le=0.95)


class Trace(BaseModel):
    trace_id: str
    prev_hash: str
    decision: Literal["APPROVE", "REJECT", "REVIEW"]
    initial_decision: Optional[Literal["APPROVE", "REJECT", "REVIEW"]] = None
    confidence: float = Field(ge=0.0, le=1.0)
    predicted_outcome: Optional[Literal["REPAID", "DEFAULTED", "UNCERTAIN"]] = None
    default_probability: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    risk_tier: Optional[Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]] = None
    evidence_used: list[str] = []
    reasoning_steps: list[ReasoningStep] = []
    conflicts: list[Conflict] = []
    missing_info: list[str] = []
    policy_checks: list[PolicyCheck] = []
    confidence_breakdown: Optional[ConfidenceBreakdown] = None
    self_audit: Optional[SelfAuditReport] = None
    provenance: list[ProvenanceRecord] = []
    evidence_merkle_root: Optional[str] = None
    hash: str
    llm_model: Optional[str] = None
    created_at: Optional[str] = None


class Outcome(BaseModel):
    trace_id: str
    actual: Literal["REPAID", "DEFAULTED"]
    error_attribution: list[str] = []
    recalled_count: int = 0
    recalled_trace_ids: list[str] = []
