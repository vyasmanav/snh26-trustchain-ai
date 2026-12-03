from collections import defaultdict
from typing import Any

from models import (
    ConfidenceBreakdown,
    Conflict,
    CounterfactualRequest,
    PolicyCheck,
    ProvenanceRecord,
    ReasoningStep,
    SelfAuditReport,
)

SOURCE_ORIGIN_LABELS = {
    "credit_bureau": "Verified Credit Bureau",
    "bank": "Direct Bank Feed",
    "id_provider": "KYC / Identity Registry",
    "salary_slip": "Employer Payroll Document",
    "tax_return": "Official Tax Filing",
    "applicant_stated": "Self-Attested Declaration",
}


def _verification_status(learned_rel: float) -> str:
    if learned_rel >= 0.80:
        return "VERIFIED"
    if learned_rel >= 0.55:
        return "PARTIAL"
    return "UNVERIFIED"


def build_provenance_records(
    evidence: list[dict[str, Any]],
    cited_ids: set[str],
) -> list[ProvenanceRecord]:
    """Build per-evidence provenance records comparing baseline vs learned reliability."""
    records: list[ProvenanceRecord] = []
    for ev in evidence:
        raw_rel = float(ev.get("raw_reliability", ev.get("source_reliability", 0.5)))
        learned_rel = float(ev.get("learned_reliability", raw_rel))
        records.append(
            ProvenanceRecord(
                evidence_id=ev["id"],
                source=ev["source"],
                origin_type=SOURCE_ORIGIN_LABELS.get(
                    ev["source"], f"External Source ({ev['source']})"
                ),
                verification_status=_verification_status(learned_rel),  # type: ignore[arg-type]
                raw_reliability=round(raw_rel, 4),
                learned_reliability=round(learned_rel, 4),
                reliability_delta=round(learned_rel - raw_rel, 4),
                used_in_reasoning=ev["id"] in cited_ids,
            )
        )
    return records


def build_claim_provenance_matrix(
    evidence: list[dict[str, Any]],
    conflicts: list[dict[str, Any]] | list[Conflict],
) -> list[dict[str, Any]]:
    """Summarize each extracted claim field across sources, winning value, and conflict status."""
    conflict_fields = {
        c["field"] if isinstance(c, dict) else c.field for c in conflicts
    }
    by_field: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for ev in evidence:
        learned_rel = float(
            ev.get("learned_reliability", ev.get("source_reliability", 0.0))
        )
        for claim in ev.get("claims", []):
            by_field[claim["field"]].append(
                {
                    "evidence_id": ev["id"],
                    "source": ev["source"],
                    "value": claim["value"],
                    "learned_reliability": round(learned_rel, 4),
                }
            )

    matrix: list[dict[str, Any]] = []
    for field, entries in sorted(by_field.items()):
        sorted_entries = sorted(
            entries, key=lambda item: item["learned_reliability"], reverse=True
        )
        winner = sorted_entries[0] if sorted_entries else None
        matrix.append(
            {
                "field": field,
                "authoritative_value": winner["value"] if winner else None,
                "authoritative_source": winner["source"] if winner else None,
                "authoritative_evidence_id": winner["evidence_id"] if winner else None,
                "has_conflict": field in conflict_fields,
                "observations": sorted_entries,
            }
        )
    return matrix


def run_self_audit(
    case: dict[str, Any],
    evidence: list[dict[str, Any]],
    reasoning_steps: list[ReasoningStep],
    conflicts: list[Conflict],
    policy_checks: list[PolicyCheck],
    decision: str,
    confidence: float,
    breakdown: ConfidenceBreakdown,
) -> SelfAuditReport:
    """Perform an automated second-pass critique of the AI decision trace."""
    ev_by_id = {ev["id"]: ev for ev in evidence}
    cited_ids = {cite for step in reasoning_steps for cite in step.cites}

    ignored_evidence: list[str] = []
    for ev in evidence:
        learned_rel = float(
            ev.get("learned_reliability", ev.get("source_reliability", 0.0))
        )
        if learned_rel >= 0.75 and ev.get("claims") and ev["id"] not in cited_ids:
            ignored_evidence.append(ev["id"])

    reliability_inversions: list[str] = []
    for conflict in conflicts:
        if len(conflict.between) < 2:
            continue
        id_a, id_b = conflict.between[0], conflict.between[1]
        ev_a = ev_by_id.get(id_a)
        ev_b = ev_by_id.get(id_b)
        if not ev_a or not ev_b:
            continue
        rel_a = float(ev_a.get("learned_reliability", ev_a.get("source_reliability", 0.0)))
        rel_b = float(ev_b.get("learned_reliability", ev_b.get("source_reliability", 0.0)))
        if rel_a < rel_b and id_a in cited_ids and id_b not in cited_ids:
            reliability_inversions.append(
                f"{conflict.field}: cited {id_a} ({ev_a['source']} {rel_a:.2f}) over {id_b} ({ev_b['source']} {rel_b:.2f})"
            )
        elif rel_b < rel_a and id_b in cited_ids and id_a not in cited_ids:
            reliability_inversions.append(
                f"{conflict.field}: cited {id_b} ({ev_b['source']} {rel_b:.2f}) over {id_a} ({ev_a['source']} {rel_a:.2f})"
            )

    failed_policies = [p for p in policy_checks if not p.passed]
    high_conflicts = [c for c in conflicts if c.severity == "HIGH"]
    findings: list[str] = []
    risk_score = 8

    if not cited_ids:
        risk_score += 25
        findings.append("Reasoning chain lacks any cited evidence IDs.")

    if ignored_evidence:
        risk_score += min(20, 10 * len(ignored_evidence))
        findings.append(
            f"Unused high-reliability evidence with quantitative claims: {', '.join(ignored_evidence)}."
        )

    if reliability_inversions:
        risk_score += 18
        findings.extend(reliability_inversions)

    for conflict in conflicts:
        if conflict.severity == "HIGH":
            risk_score += 22
        elif conflict.severity == "MEDIUM":
            risk_score += 14
        else:
            risk_score += 7
        findings.append(f"Unresolved conflict on {conflict.field}: {conflict.detail}.")

    if failed_policies:
        if decision == "APPROVE":
            risk_score += 26 * len(failed_policies)
            findings.append(
                f"APPROVE issued despite {len(failed_policies)} failed policy constraint(s): "
                + ", ".join(p.rule for p in failed_policies)
                + "."
            )
        else:
            risk_score += 6 * len(failed_policies)
            findings.append(
                f"Policy constraints failed: {', '.join(p.rule for p in failed_policies)}."
            )

    if breakdown.epistemic_uncertainty >= 0.45:
        risk_score += 12
        findings.append(
            f"Elevated epistemic uncertainty ({breakdown.epistemic_uncertainty:.0%}) due to missing or low-trust records."
        )

    if decision in ("APPROVE", "REJECT") and confidence < 0.55:
        risk_score += 15
        findings.append(
            f"Definitive {decision} issued with sub-55% calibrated confidence ({confidence:.1%})."
        )

    risk_score = max(0, min(100, risk_score))

    guardrail_triggered = False
    guardrail_reason = None
    if decision == "APPROVE" and (
        len(failed_policies) >= 2
        or (len(failed_policies) >= 1 and len(high_conflicts) >= 1)
    ):
        guardrail_triggered = True
        guardrail_reason = (
            "Self-audit guardrail blocked automatic APPROVE due to multiple policy failures "
            "or unverified high-severity conflict; escalated to REVIEW."
        )
        findings.append(guardrail_reason)

    if risk_score >= 55 or guardrail_triggered:
        verdict = "FLAGGED_FOR_REVIEW"
    elif risk_score >= 25:
        verdict = "CAUTION"
    else:
        verdict = "SOUND"

    if not findings:
        findings.append(
            "All quantitative claims corroborate across verified sources with passing policy margins."
        )

    # Build a concrete Devil's Advocate counter-argument.
    if decision == "APPROVE":
        if conflicts:
            devils_advocate = (
                f"Counter-case against APPROVE for {case['applicant_name']}: "
                f"{conflicts[0].field} exhibits a material discrepancy ({conflicts[0].detail}), "
                f"and epistemic uncertainty is {breakdown.epistemic_uncertainty:.0%}."
            )
        elif breakdown.policy_margin_score < 0.6:
            devils_advocate = (
                f"Counter-case against APPROVE: numeric margins near underwriting thresholds are narrow "
                f"(margin score {breakdown.policy_margin_score:.0%}); an adverse income shock could trigger default."
            )
        else:
            devils_advocate = (
                f"Counter-case against APPROVE: even with clean bureau/bank checks, external macro or undisclosed "
                f"liabilities remain unobservable (aleatoric risk {breakdown.aleatoric_uncertainty:.0%})."
            )
    elif decision == "REJECT":
        if failed_policies and len(failed_policies) == 1:
            devils_advocate = (
                f"Counter-case against REJECT: only one rule failed ({failed_policies[0].rule}); "
                f"manual verification or collateral could convert this applicant into a performing loan."
            )
        else:
            devils_advocate = (
                f"Counter-case against REJECT: source weights may under-value informal or bonus cash flows "
                f"(epistemic uncertainty {breakdown.epistemic_uncertainty:.0%})."
            )
    else:
        devils_advocate = (
            f"Manual REVIEW justification check: resolving {len(conflicts)} conflict(s) and supplying "
            f"missing verification would tighten confidence from {confidence:.0%} toward an automated verdict."
        )

    if not cited_ids:
        citation_integrity = "UNVERIFIED — No evidence IDs cited"
    elif reliability_inversions:
        citation_integrity = "WARNING — Reliability inversion detected"
    elif ignored_evidence:
        citation_integrity = f"PARTIAL — {len(ignored_evidence)} high-trust item(s) uncited"
    else:
        citation_integrity = f"VERIFIED — {len(cited_ids)}/{len(evidence)} evidence items grounded"

    return SelfAuditReport(
        audit_verdict=verdict,  # type: ignore[arg-type]
        audit_risk_score=risk_score,
        citation_integrity=citation_integrity,
        devils_advocate=devils_advocate,
        ignored_evidence=ignored_evidence,
        reliability_inversions=reliability_inversions,
        guardrail_triggered=guardrail_triggered,
        guardrail_reason=guardrail_reason,
        findings=findings,
    )


def simulate_counterfactual(
    case: dict[str, Any],
    trace: dict[str, Any],
    req: CounterfactualRequest,
) -> dict[str, Any]:
    """Simulate how resolving conflicts, dropping weak sources, or changing metrics alters the decision."""
    from engine import (
        classify_risk_and_outcome,
        compute_confidence_breakdown,
        detect_conflicts,
        run_policy_checks,
    )

    sim_case = {
        "case_id": case["case_id"],
        "applicant_name": case["applicant_name"],
        "loan_amount": req.loan_amount if req.loan_amount is not None else case["loan_amount"],
        "evidence": [],
    }

    for ev in case["evidence"]:
        learned_rel = float(ev.get("learned_reliability", ev.get("source_reliability", 0.5)))
        if req.drop_unreliable_sources and learned_rel < 0.60:
            continue
        cloned = {
            **ev,
            "claims": [dict(c) for c in ev.get("claims", [])],
        }
        sim_case["evidence"].append(cloned)

    if not sim_case["evidence"] and case["evidence"]:
        # Always retain at least the highest-reliability item so simulation remains valid.
        best = max(
            case["evidence"],
            key=lambda e: float(e.get("learned_reliability", e.get("source_reliability", 0.5))),
        )
        sim_case["evidence"] = [{**best, "claims": [dict(c) for c in best.get("claims", [])]}]

    # Apply numeric overrides across evidence claims.
    override_fields = {
        "monthly_income": req.monthly_income,
        "emi": req.emi,
        "credit_score": req.credit_score,
        "employment_years": req.employment_years,
    }
    for field, new_val in override_fields.items():
        if new_val is None:
            continue
        found = False
        for ev in sim_case["evidence"]:
            for claim in ev["claims"]:
                if claim["field"] == field:
                    claim["value"] = new_val
                    found = True
        if not found and sim_case["evidence"]:
            sim_case["evidence"][0]["claims"].append({"field": field, "value": new_val})

    if req.resolve_conflicts:
        # Align conflicting claim fields to the highest-reliability source's value.
        best_vals: dict[str, Any] = {}
        best_rels: dict[str, float] = {}
        for ev in sim_case["evidence"]:
            rel = float(ev.get("learned_reliability", ev.get("source_reliability", 0.0)))
            for claim in ev["claims"]:
                f = claim["field"]
                if f not in best_rels or rel > best_rels[f]:
                    best_rels[f] = rel
                    best_vals[f] = claim["value"]
        for ev in sim_case["evidence"]:
            for claim in ev["claims"]:
                if claim["field"] in best_vals:
                    claim["value"] = best_vals[claim["field"]]

    if req.supply_missing_info:
        # Ensure all 4 core fields exist in the simulated evidence set.
        existing_fields = {c["field"] for ev in sim_case["evidence"] for c in ev["claims"]}
        defaults = {
            "monthly_income": req.monthly_income or 80000,
            "emi": req.emi if req.emi is not None else 12000,
            "credit_score": req.credit_score or 720,
            "employment_years": req.employment_years or 3,
        }
        if sim_case["evidence"]:
            for field, val in defaults.items():
                if field not in existing_fields:
                    sim_case["evidence"][0]["claims"].append({"field": field, "value": val})

    sim_conflicts = detect_conflicts(sim_case["evidence"])
    sim_policies = run_policy_checks(
        sim_case["evidence"],
        sim_case["loan_amount"],
        policy_profile=req.policy_profile,
    )
    if req.supply_missing_info:
        sim_missing = []
    elif req.resolve_conflicts:
        conflict_terms = ("conflict", "discrepanc", "mismatch", "inconsisten")
        sim_missing = [
            item
            for item in trace.get("missing_info", [])
            if not any(term in item.lower() for term in conflict_terms)
        ]
    else:
        sim_missing = list(trace.get("missing_info", []))

    sim_steps = [
        ReasoningStep(
            step=s["step"],
            claim=s["claim"],
            cites=[c for c in s.get("cites", []) if any(e["id"] == c for e in sim_case["evidence"])],
        )
        for s in trace.get("reasoning_steps", [])
    ]
    if not any(s.cites for s in sim_steps) and sim_case["evidence"]:
        sim_steps = [
            ReasoningStep(
                step=1,
                claim="Simulated evaluation using remaining verified evidence.",
                cites=[ev["id"] for ev in sim_case["evidence"]],
            )
        ]

    cal_factor = 1.0
    if trace.get("confidence_breakdown"):
        cal_factor = float(trace["confidence_breakdown"].get("calibration_multiplier", 1.0))

    sim_breakdown = compute_confidence_breakdown(
        evidence=sim_case["evidence"],
        reasoning_steps=sim_steps,
        conflicts=sim_conflicts,
        missing_info=sim_missing,
        policy_checks=sim_policies,
        calibration_factor=cal_factor,
    )

    all_passed = all(p.passed for p in sim_policies)
    critical_fail = sum(1 for p in sim_policies if not p.passed) >= 2
    if critical_fail:
        sim_decision = "REJECT"
    elif len(sim_conflicts) > 0 or len(sim_missing) > 0 or not all_passed:
        sim_decision = "REVIEW" if all_passed or len(sim_conflicts) > 0 else "REJECT"
    else:
        sim_decision = "APPROVE"

    if sim_decision == "REVIEW" and sim_breakdown.calibrated_score > 0.72:
        sim_breakdown = sim_breakdown.model_copy(update={"calibrated_score": 0.72})

    predicted_outcome, default_prob, risk_tier = classify_risk_and_outcome(
        decision=sim_decision,
        confidence=sim_breakdown.calibrated_score,
        policy_checks=sim_policies,
        conflicts=sim_conflicts,
    )

    baseline_conf = float(trace["confidence"])
    conf_delta = round(sim_breakdown.calibrated_score - baseline_conf, 4)

    baseline_policy_map = {p["rule"]: p["passed"] for p in trace.get("policy_checks", [])}
    flipped_policies = [
        p.rule
        for p in sim_policies
        if p.rule in baseline_policy_map and baseline_policy_map[p.rule] != p.passed
    ]

    return {
        "trace_id": trace["trace_id"],
        "baseline_decision": trace["decision"],
        "simulated_decision": sim_decision,
        "decision_changed": sim_decision != trace["decision"],
        "baseline_confidence": baseline_conf,
        "simulated_confidence": sim_breakdown.calibrated_score,
        "confidence_delta": conf_delta,
        "simulated_predicted_outcome": predicted_outcome,
        "simulated_default_probability": default_prob,
        "simulated_risk_tier": risk_tier,
        "flipped_policies": flipped_policies,
        "simulated_policy_checks": [p.model_dump() for p in sim_policies],
        "simulated_conflicts": [c.model_dump() for c in sim_conflicts],
        "simulated_breakdown": sim_breakdown.model_dump(),
        "summary": (
            f"Decision shifts {trace['decision']} → {sim_decision} "
            f"with confidence {'+' if conf_delta >= 0 else ''}{conf_delta * 100:.1f}%"
            if sim_decision != trace["decision"]
            else f"Decision remains {sim_decision} with confidence {'+' if conf_delta >= 0 else ''}{conf_delta * 100:.1f}%"
        ),
    }


def run_portfolio_stress_test(
    max_dti_pct: float,
    min_credit_score: int,
    min_employment_years: float,
    max_lti: float,
) -> dict[str, Any]:
    """Re-evaluate all cases under custom underwriting thresholds to measure decision shifts."""
    from db import get_case_with_evidence, get_outcome, get_trace, list_cases
    from engine import _is_number, _most_reliable_claim, detect_conflicts

    max_dti = max_dti_pct / 100.0
    cases = list_cases()
    results: list[dict[str, Any]] = []
    flipped_count = 0
    defaults_caught = 0
    total_defaults = 0

    for c in cases:
        full_case = get_case_with_evidence(c["case_id"])
        if not full_case:
            continue
        ev = full_case["evidence"]
        income = _most_reliable_claim(ev, "monthly_income")
        emi = _most_reliable_claim(ev, "emi")
        score = _most_reliable_claim(ev, "credit_score")
        emp_yrs = _most_reliable_claim(ev, "employment_years")
        conflicts = detect_conflicts(ev)

        dti_ok = _is_number(income) and _is_number(emi) and income > 0 and emi <= max_dti * income
        score_ok = _is_number(score) and score >= min_credit_score
        emp_ok = _is_number(emp_yrs) and emp_yrs >= min_employment_years
        lti_ok = (
            _is_number(income)
            and income > 0
            and (full_case["loan_amount"] / (income * 12)) <= max_lti
        )
        missing_core = sum(
            1 for v in (income, emi, score, emp_yrs) if not _is_number(v)
        )

        failed = sum(1 for ok in (dti_ok, score_ok, emp_ok, lti_ok) if not ok)
        if failed >= 2:
            stress_decision = "REJECT"
        elif failed == 1 or len(conflicts) > 0 or missing_core > 0:
            stress_decision = "REVIEW"
        else:
            stress_decision = "APPROVE"

        baseline_decision = c.get("latest_decision")
        changed = baseline_decision is not None and stress_decision != baseline_decision
        if changed:
            flipped_count += 1

        actual = c.get("latest_outcome")
        if actual == "DEFAULTED":
            total_defaults += 1
            if stress_decision in ("REJECT", "REVIEW"):
                defaults_caught += 1

        trace = get_trace(c["latest_trace_id"]) if c.get("latest_trace_id") else None
        outcome = get_outcome(c["latest_trace_id"]) if c.get("latest_trace_id") else None

        results.append(
            {
                "case_id": c["case_id"],
                "applicant_name": c["applicant_name"],
                "loan_amount": c["loan_amount"],
                "baseline_decision": baseline_decision,
                "stressed_decision": stress_decision,
                "changed": changed,
                "dti_pct": round((emi / income) * 100, 1)
                if (_is_number(income) and _is_number(emi) and income > 0)
                else None,
                "credit_score": int(score) if _is_number(score) else None,
                "employment_years": emp_yrs if _is_number(emp_yrs) else None,
                "lti_ratio": round(full_case["loan_amount"] / (income * 12), 2)
                if (_is_number(income) and income > 0)
                else None,
                "conflicts_count": len(conflicts),
                "actual_outcome": outcome["actual"] if outcome else actual,
                "baseline_confidence": trace["confidence"] if trace else None,
            }
        )

    return {
        "thresholds": {
            "max_dti_pct": max_dti_pct,
            "min_credit_score": min_credit_score,
            "min_employment_years": min_employment_years,
            "max_lti": max_lti,
        },
        "total_cases": len(results),
        "flipped_count": flipped_count,
        "defaults_caught": defaults_caught,
        "total_defaults": total_defaults,
        "decision_counts": {
            "APPROVE": sum(1 for r in results if r["stressed_decision"] == "APPROVE"),
            "REVIEW": sum(1 for r in results if r["stressed_decision"] == "REVIEW"),
            "REJECT": sum(1 for r in results if r["stressed_decision"] == "REJECT"),
        },
        "items": results,
    }
