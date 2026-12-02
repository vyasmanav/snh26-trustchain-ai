from typing import Any, Literal
from pydantic import BaseModel, Field


class Claim(BaseModel):
    field: str
    value: Any


class Evidence(BaseModel):
    id: str
    type: str
    source: str
    source_reliability: float = Field(ge=0.0, le=1.0)
    timestamp: str
    content: str
    claims: list[Claim] = []


class ReasoningStep(BaseModel):
    step: int
    claim: str
    cites: list[str] = []


class Conflict(BaseModel):
    between: list[str]
    field: str
    detail: str


class PolicyCheck(BaseModel):
    rule: str
    passed: bool


class Trace(BaseModel):
    trace_id: str
    prev_hash: str
    decision: Literal["APPROVE", "REJECT", "REVIEW"]
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_used: list[str] = []
    reasoning_steps: list[ReasoningStep] = []
    conflicts: list[Conflict] = []
    missing_info: list[str] = []
    policy_checks: list[PolicyCheck] = []
    hash: str


class Outcome(BaseModel):
    trace_id: str
    actual: Literal["REPAID", "DEFAULTED"]
    error_attribution: list[str] = []
