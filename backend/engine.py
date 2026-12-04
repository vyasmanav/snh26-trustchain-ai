import json
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from audit import build_provenance_records, run_self_audit
from chain import (
    GENESIS_HASH,
    compute_evidence_merkle_root,
    compute_trace_hash,
    trace_body,
)
from db import (
    get_calibration_factor,
    get_case_with_evidence,
    get_effective_calibration_multiplier,
    get_last_trace_hash,
    save_trace,
)
from llm import call_llm_with_meta
from models import (
    ConfidenceBreakdown,
    Conflict,
    PolicyCheck,
    ReasoningStep,
    Trace,
)


class LLMDecisionOutput(BaseModel):
    decision: Literal["APPROVE", "REJECT", "REVIEW"]
    reasoning_steps: list[ReasoningStep]
    missing_info: list[str] = []


SYSTEM_PROMPT = """You are a loan underwriting decision engine.
Given applicant details, evidence items (with IDs, sources, reliability scores, content, and extracted claims), detected conflicts, and policy check results, decide whether to APPROVE, REJECT, or REVIEW the loan application.

Return ONLY valid JSON matching this exact schema:
{
  "decision": "APPROVE" | "REJECT" | "REVIEW",
  "reasoning_steps": [
    {"step": 1, "claim": "...", "cites": ["EV-..."]}
  ],
  "missing_info": ["..."]
}

Rules:
- Every string in "cites" MUST be an exact evidence "id" from the provided evidence list.
- Cite only evidence IDs that directly support each reasoning step.
- List any missing documents or unverified information in "missing_info" (empty list [] if none).
"""


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _evidence_reliability(ev: dict) -> float:
    return float(ev.get("learned_reliability", ev.get("source_reliability", 0.0)))


def detect_conflicts(evidence: list[dict]) -> list[Conflict]:
    """Flag conflicts for any claim field appearing in 2+ evidence items differing by > 15%."""
    by_field: dict[str, list[tuple[str, Any]]] = defaultdict(list)
    for ev in evidence:
        for claim in ev.get("claims", []):
            by_field[claim["field"]].append((ev["id"], claim["value"]))

    conflicts: list[Conflict] = []
    for field, entries in by_field.items():
        if len(entries) < 2:
            continue
        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                id_a, val_a = entries[i]
                id_b, val_b = entries[j]
                if _is_number(val_a) and _is_number(val_b):
                    denom = max(abs(val_a), abs(val_b))
                    if denom == 0:
                        continue
                    diff_ratio = abs(val_a - val_b) / denom
                    if diff_ratio > 0.15:
                        severity = (
                            "HIGH"
                            if diff_ratio >= 0.40
                            else "MEDIUM"
                            if diff_ratio >= 0.25
                            else "LOW"
                        )
                        conflicts.append(
                            Conflict(
                                between=[id_a, id_b],
                                field=field,
                                detail=f"{id_a} reports {val_a} vs {id_b} reports {val_b} ({diff_ratio * 100:.1f}% difference)",
                                severity=severity,  # type: ignore[arg-type]
                            )
                        )
                elif val_a != val_b:
                    conflicts.append(
                        Conflict(
                            between=[id_a, id_b],
                            field=field,
                            detail=f"{id_a} reports {val_a} vs {id_b} reports {val_b}",
                            severity="MEDIUM",
                        )
                    )
    return conflicts


def _most_reliable_claim(evidence: list[dict], field: str) -> Any:
    """Return the claim value for `field` from the evidence item with highest learned reliability."""
    best_rel = -1.0
    best_val = None
    for ev in evidence:
        rel = _evidence_reliability(ev)
        for claim in ev.get("claims", []):
            if claim["field"] == field and rel > best_rel:
                best_rel = rel
                best_val = claim["value"]
    return best_val


POLICY_PROFILES: dict[str, dict[str, float]] = {
    "conservative": {"max_dti": 0.35, "min_score": 700, "min_years": 2.0, "max_lti": 4.0},
    "standard": {"max_dti": 0.40, "min_score": 650, "min_years": 1.0, "max_lti": 5.0},
    "growth": {"max_dti": 0.45, "min_score": 620, "min_years": 0.5, "max_lti": 6.0},
}


def run_policy_checks(
    evidence: list[dict],
    loan_amount: float | None = None,
    policy_profile: str = "standard",
) -> list[PolicyCheck]:
    """Evaluate deterministic underwriting policy checks against the most reliable claims."""
    cfg = POLICY_PROFILES.get(policy_profile, POLICY_PROFILES["standard"])
    max_dti = cfg["max_dti"]
    min_score = int(cfg["min_score"])
    min_years = cfg["min_years"]
    max_lti = cfg["max_lti"]

    income = _most_reliable_claim(evidence, "monthly_income")
    emi = _most_reliable_claim(evidence, "emi")
    credit_score = _most_reliable_claim(evidence, "credit_score")
    employment_years = _most_reliable_claim(evidence, "employment_years")

    emi_ok = (
        _is_number(income)
        and _is_number(emi)
        and income > 0
        and emi <= max_dti * income
    )
    emi_ratio = (emi / income) if (_is_number(income) and _is_number(emi) and income > 0) else None
    emi_margin = round(max_dti - emi_ratio, 4) if emi_ratio is not None else None
    emi_detail = (
        f"DTI {emi_ratio * 100:.1f}% (limit {max_dti * 100:.0f}%)"
        if emi_ratio is not None
        else "Missing monthly_income or emi"
    )

    score_ok = _is_number(credit_score) and credit_score >= min_score
    score_margin = round((credit_score - min_score) / 250.0, 4) if _is_number(credit_score) else None
    score_detail = (
        f"Score {int(credit_score)} (minimum {min_score})"
        if _is_number(credit_score)
        else "Missing credit_score"
    )

    emp_ok = _is_number(employment_years) and employment_years >= min_years
    emp_margin = round(min(1.0, (employment_years - min_years) / 5.0), 4) if _is_number(employment_years) else None
    emp_detail = (
        f"Tenure {employment_years} yr(s) (minimum {min_years:g} yr)"
        if _is_number(employment_years)
        else "Missing employment_years"
    )

    checks = [
        PolicyCheck(
            rule=f"EMI <= {int(max_dti * 100)}% of monthly income",
            passed=bool(emi_ok),
            detail=emi_detail,
            margin=emi_margin,
        ),
        PolicyCheck(
            rule=f"credit_score >= {min_score}",
            passed=bool(score_ok),
            detail=score_detail,
            margin=score_margin,
        ),
        PolicyCheck(
            rule=f"employment_years >= {min_years:g}",
            passed=bool(emp_ok),
            detail=emp_detail,
            margin=emp_margin,
        ),
    ]

    if loan_amount is not None:
        annual_income = income * 12 if (_is_number(income) and income > 0) else None
        lti_ratio = (loan_amount / annual_income) if annual_income else None
        lti_ok = lti_ratio is not None and lti_ratio <= max_lti
        lti_margin = round((max_lti - lti_ratio) / max_lti, 4) if lti_ratio is not None else None
        lti_detail = (
            f"Loan-to-Annual-Income {lti_ratio:.2f}x (limit {max_lti:.2f}x)"
            if lti_ratio is not None
            else "Cannot evaluate LTI without monthly_income"
        )
        checks.append(
            PolicyCheck(
                rule=f"Loan-to-Annual-Income <= {max_lti:.1f}x",
                passed=bool(lti_ok),
                detail=lti_detail,
                margin=lti_margin,
            )
        )

    present_fields = {
        c["field"] for ev in evidence for c in ev.get("claims", [])
    }
    required = {"monthly_income", "emi", "credit_score", "employment_years"}
    missing_req = sorted(required - present_fields)
    checks.append(
        PolicyCheck(
            rule="Critical underwriting claims present",
            passed=len(missing_req) == 0,
            detail=(
                "All 4 core underwriting fields verified"
                if not missing_req
                else f"Missing fields: {', '.join(missing_req)}"
            ),
            margin=round((4 - len(missing_req)) / 4.0, 4),
        )
    )

    return checks


def _validate_llm_output(raw: dict, valid_ids: set[str]) -> LLMDecisionOutput:
    parsed = LLMDecisionOutput.model_validate(raw)
    for step in parsed.reasoning_steps:
        for cite in step.cites:
            if cite not in valid_ids:
                raise ValueError(f"Invalid evidence citation ID: {cite}")
    return parsed


def _build_cache_compatible_evidence(evidence: list[dict]) -> list[dict]:
    """Strip extended fields before hashing/calling Gemini so seeded llm_cache keys remain valid."""
    return [
        {
            "id": ev["id"],
            "type": ev["type"],
            "source": ev["source"],
            "source_reliability": ev.get("raw_reliability", ev["source_reliability"]),
            "timestamp": ev["timestamp"],
            "content": ev["content"],
            "claims": ev.get("claims", []),
        }
        for ev in evidence
    ]


def _deterministic_fallback_decision(
    case: dict,
    conflicts: list[Conflict],
    policy_checks: list[PolicyCheck],
) -> LLMDecisionOutput:
    """Resilient structured fallback when Gemini API is unavailable or rate-limited."""
    evidence = case["evidence"]
    failed = [p for p in policy_checks if not p.passed]
    present_fields = {c["field"] for ev in evidence for c in ev.get("claims", [])}
    missing_info: list[str] = []
    for field in ("monthly_income", "emi", "credit_score", "employment_years"):
        if field not in present_fields:
            missing_info.append(f"Missing verified {field.replace('_', ' ')}")

    if len(failed) >= 2:
        decision: Literal["APPROVE", "REJECT", "REVIEW"] = "REJECT"
    elif conflicts or missing_info or len(failed) == 1:
        decision = "REVIEW"
    else:
        decision = "APPROVE"

    steps: list[ReasoningStep] = []
    for idx, ev in enumerate(evidence[:4], start=1):
        claim_text = ev.get("content") or f"Evaluated {ev['type']} from {ev['source']}."
        steps.append(ReasoningStep(step=idx, claim=claim_text, cites=[ev["id"]]))

    return LLMDecisionOutput(
        decision=decision,
        reasoning_steps=steps,
        missing_info=missing_info,
    )


def _call_llm_with_retry(
    case: dict,
    conflicts: list[Conflict],
    policy_checks: list[PolicyCheck],
) -> tuple[LLMDecisionOutput, str, bool]:
    valid_ids = {ev["id"] for ev in case["evidence"]}
    # Keep baseline payload shape compatible with pre-warmed llm_cache keys.
    base_conflicts = [
        {"between": c.between, "field": c.field, "detail": c.detail}
        for c in conflicts
    ]
    base_policies = [
        {"rule": p.rule, "passed": p.passed}
        for p in policy_checks[:3]
    ]
    payload = {
        "case_id": case["case_id"],
        "applicant_name": case["applicant_name"],
        "loan_amount": case["loan_amount"],
        "evidence": _build_cache_compatible_evidence(case["evidence"]),
        "conflicts": base_conflicts,
        "policy_checks": base_policies,
    }
    user_prompt = json.dumps(payload, indent=2)

    last_err: Exception | None = None
    for attempt in range(2):
        prompt = user_prompt
        if attempt == 1:
            prompt += (
                f"\n\nPrevious response was invalid ({last_err}). "
                f"Return valid JSON matching the schema, and use ONLY these evidence IDs in cites: {sorted(valid_ids)}."
            )
        try:
            raw, model_used, cache_hit = call_llm_with_meta(SYSTEM_PROMPT, prompt)
            return _validate_llm_output(raw, valid_ids), model_used, cache_hit
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            last_err = exc
            if attempt == 1:
                break
        except Exception:
            break

    return (
        _deterministic_fallback_decision(case, conflicts, policy_checks),
        "deterministic-auditor-v1",
        False,
    )


def compute_confidence_breakdown(
    evidence: list[dict],
    reasoning_steps: list[ReasoningStep],
    conflicts: list[Conflict],
    missing_info: list[str],
    policy_checks: list[PolicyCheck],
    calibration_factor: float,
) -> ConfidenceBreakdown:
    """Compute calibrated confidence score and decompose epistemic vs aleatoric uncertainty."""
    total_rel = sum(_evidence_reliability(ev) for ev in evidence)
    cited_ids = {cite for step in reasoning_steps for cite in step.cites}
    supporting_rel = sum(
        _evidence_reliability(ev)
        for ev in evidence
        if ev["id"] in cited_ids
    )
    evidence_coverage = (supporting_rel / total_rel) if total_rel > 0 else 0.0

    cited_items = [ev for ev in evidence if ev["id"] in cited_ids]
    source_trust = (
        sum(_evidence_reliability(ev) for ev in cited_items) / len(cited_items)
        if cited_items
        else 0.0
    )

    conflict_penalty = 0.0
    for conflict in conflicts:
        if conflict.severity == "HIGH":
            conflict_penalty += 0.14
        elif conflict.severity == "MEDIUM":
            conflict_penalty += 0.10
        else:
            conflict_penalty += 0.07
    conflict_penalty = min(0.60, round(conflict_penalty, 4))

    present_fields = {c["field"] for ev in evidence for c in ev.get("claims", [])}
    missing_critical_count = sum(
        1
        for field in ("monthly_income", "emi", "credit_score", "employment_years")
        if field not in present_fields
    )
    missing_penalty = min(0.40, round(0.05 * len(missing_info) + 0.08 * missing_critical_count, 4))

    margins = [abs(p.margin) for p in policy_checks if p.margin is not None]
    if margins:
        # Tight margins near zero imply boundary uncertainty; clamp each margin contribution to [0, 1].
        norm_margins = [min(1.0, max(0.0, m * 2.5)) for m in margins]
        policy_margin_score = round(sum(norm_margins) / len(norm_margins), 4)
    else:
        policy_margin_score = 0.5

    raw = max(0.0, min(1.0, evidence_coverage - conflict_penalty - missing_penalty))
    calibrated = max(0.0, min(1.0, round(raw * calibration_factor, 4)))

    # Epistemic uncertainty reflects missing data, low trust, and incomplete coverage.
    epistemic = max(
        0.0,
        min(
            1.0,
            round(
                0.45 * (1.0 - evidence_coverage)
                + 0.35 * (1.0 - source_trust)
                + 0.20 * min(1.0, len(missing_info) / 3.0),
                4,
            ),
        ),
    )

    # Aleatoric uncertainty reflects conflicting observations and narrow policy margins.
    aleatoric = max(
        0.0,
        min(
            1.0,
            round(
                0.60 * min(1.0, len(conflicts) / 2.0)
                + 0.40 * (1.0 - policy_margin_score),
                4,
            ),
        ),
    )

    return ConfidenceBreakdown(
        evidence_coverage=round(evidence_coverage, 4),
        source_trust_score=round(source_trust, 4),
        conflict_penalty=round(conflict_penalty, 4),
        missing_info_penalty=round(missing_penalty, 4),
        policy_margin_score=policy_margin_score,
        epistemic_uncertainty=epistemic,
        aleatoric_uncertainty=aleatoric,
        calibration_multiplier=round(calibration_factor, 4),
        raw_score=round(raw, 4),
        calibrated_score=calibrated,
    )


def compute_confidence(
    evidence: list[dict],
    reasoning_steps: list[ReasoningStep],
    conflicts: list[Conflict],
    missing_info: list[str],
    calibration_factor: float,
) -> float:
    """Backward-compatible wrapper returning the calibrated confidence scalar."""
    breakdown = compute_confidence_breakdown(
        evidence=evidence,
        reasoning_steps=reasoning_steps,
        conflicts=conflicts,
        missing_info=missing_info,
        policy_checks=[],
        calibration_factor=calibration_factor,
    )
    return breakdown.calibrated_score


def classify_risk_and_outcome(
    decision: str,
    confidence: float,
    policy_checks: list[PolicyCheck],
    conflicts: list[Conflict],
) -> tuple[Literal["REPAID", "DEFAULTED", "UNCERTAIN"], float, Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]]:
    failed_count = sum(1 for p in policy_checks if not p.passed)
    if decision == "APPROVE":
        default_prob = max(0.04, min(0.65, round(0.12 + 0.12 * failed_count + 0.08 * len(conflicts) + (1.0 - confidence) * 0.25, 4)))
        predicted: Literal["REPAID", "DEFAULTED", "UNCERTAIN"] = "REPAID" if default_prob < 0.45 else "UNCERTAIN"
    elif decision == "REJECT":
        default_prob = max(0.45, min(0.96, round(0.55 + 0.10 * failed_count + 0.05 * len(conflicts), 4)))
        predicted = "DEFAULTED"
    else:
        default_prob = max(0.20, min(0.75, round(0.32 + 0.09 * failed_count + 0.08 * len(conflicts), 4)))
        predicted = "UNCERTAIN"

    if default_prob >= 0.70 or failed_count >= 3:
        tier: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "CRITICAL"
    elif default_prob >= 0.45 or failed_count >= 2:
        tier = "HIGH"
    elif default_prob >= 0.22 or conflicts or failed_count == 1:
        tier = "MEDIUM"
    else:
        tier = "LOW"

    return predicted, default_prob, tier


def decide_case_with_meta(
    case_id: str,
    policy_profile: str = "standard",
) -> tuple[Trace, bool]:
    """Run conflict detection, policy checks, LLM decision, self-audit, and save chained Trace."""
    case = get_case_with_evidence(case_id)
    if not case:
        raise LookupError(f"Case not found: {case_id}")

    conflicts = detect_conflicts(case["evidence"])
    policy_checks = run_policy_checks(
        case["evidence"],
        case.get("loan_amount"),
        policy_profile=policy_profile,
    )

    llm_out, model_used, cache_hit = _call_llm_with_retry(case, conflicts, policy_checks)

    evidence_used: list[str] = []
    seen: set[str] = set()
    for step in llm_out.reasoning_steps:
        for cite in step.cites:
            if cite not in seen:
                seen.add(cite)
                evidence_used.append(cite)

    preliminary_breakdown = compute_confidence_breakdown(
        evidence=case["evidence"],
        reasoning_steps=llm_out.reasoning_steps,
        conflicts=conflicts,
        missing_info=llm_out.missing_info,
        policy_checks=policy_checks,
        calibration_factor=get_calibration_factor(),
    )
    calibration_factor = get_effective_calibration_multiplier(preliminary_breakdown.raw_score)
    breakdown = compute_confidence_breakdown(
        evidence=case["evidence"],
        reasoning_steps=llm_out.reasoning_steps,
        conflicts=conflicts,
        missing_info=llm_out.missing_info,
        policy_checks=policy_checks,
        calibration_factor=calibration_factor,
    )

    initial_decision = llm_out.decision
    self_audit = run_self_audit(
        case=case,
        evidence=case["evidence"],
        reasoning_steps=llm_out.reasoning_steps,
        conflicts=conflicts,
        policy_checks=policy_checks,
        decision=initial_decision,
        confidence=breakdown.calibrated_score,
        breakdown=breakdown,
    )

    final_decision: Literal["APPROVE", "REJECT", "REVIEW"] = (
        "REVIEW" if self_audit.guardrail_triggered else initial_decision
    )
    # Keep REVIEW verdicts bounded below high-certainty thresholds when info is incomplete or conflicted.
    if final_decision == "REVIEW" and breakdown.calibrated_score > 0.72:
        breakdown = breakdown.model_copy(update={"calibrated_score": 0.72})

    predicted_outcome, default_prob, risk_tier = classify_risk_and_outcome(
        decision=final_decision,
        confidence=breakdown.calibrated_score,
        policy_checks=policy_checks,
        conflicts=conflicts,
    )
    provenance = build_provenance_records(case["evidence"], seen)
    merkle_root = compute_evidence_merkle_root(case["evidence"])
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    prev_hash = get_last_trace_hash() or GENESIS_HASH
    trace_dict: dict[str, Any] = {
        "trace_id": f"TRC-{uuid.uuid4().hex[:8].upper()}",
        "prev_hash": prev_hash,
        "decision": final_decision,
        "initial_decision": initial_decision,
        "confidence": breakdown.calibrated_score,
        "predicted_outcome": predicted_outcome,
        "default_probability": default_prob,
        "risk_tier": risk_tier,
        "evidence_used": evidence_used,
        "reasoning_steps": [s.model_dump() for s in llm_out.reasoning_steps],
        "conflicts": [c.model_dump() for c in conflicts],
        "missing_info": llm_out.missing_info,
        "policy_checks": [p.model_dump() for p in policy_checks],
        "confidence_breakdown": breakdown.model_dump(),
        "self_audit": self_audit.model_dump(),
        "provenance": [p.model_dump() for p in provenance],
        "evidence_merkle_root": merkle_root,
        "llm_model": model_used,
        "created_at": created_at,
    }
    trace_dict["hash"] = compute_trace_hash(trace_body(trace_dict), prev_hash)

    trace = Trace.model_validate(trace_dict)
    save_trace(trace.model_dump(), case_id=case_id)
    return trace, cache_hit


def decide_case(case_id: str, policy_profile: str = "standard") -> Trace:
    """Run conflict detection, policy checks, LLM decision, confidence formula, and save chained Trace."""
    trace, _ = decide_case_with_meta(case_id, policy_profile=policy_profile)
    return trace
