import json
from typing import Any

from audit import simulate_counterfactual
from db import (
    get_all_source_reliabilities,
    get_calibration_factor,
    get_case_id_for_trace,
    get_case_with_evidence,
    get_conn,
    get_courtroom_transcript,
    get_effective_calibration_multiplier,
    get_outcome,
    get_trace,
    list_traces,
    save_courtroom_transcript,
)
from engine import (
    _is_number,
    _most_reliable_claim,
    compute_confidence_breakdown,
    detect_conflicts,
    run_policy_checks,
)
from llm import call_llm_with_meta
from models import Conflict, CounterfactualRequest, PolicyCheck, ReasoningStep
from seed import DEFAULT_SOURCE_RELIABILITY

COURTROOM_SYSTEM_PROMPT = """You are orchestrating an AI Audit Courtroom with 3 specialized agents reviewing a loan decision:
1. Prosecutor (challenges the decision using conflicts, weak sources, missing info, or narrow margins)
2. Defense Counsel (defends the decision using verified evidence, passing checks, and corroboration)
3. Judge & Investigator (cross-examines both sides and issues a ruling: UPHOLD, REMAND_FOR_REVIEW, or OVERTURN_TO_REVIEW)

Return ONLY valid JSON matching this schema:
{
  "prosecutor": {
    "opening_argument": "...",
    "key_exhibits": ["EV-..."],
    "rebuttals": ["...", "..."]
  },
  "defense": {
    "opening_argument": "...",
    "key_exhibits": ["EV-..."],
    "rebuttals": ["...", "..."]
  },
  "investigator": {
    "ruling": "UPHOLD" | "REMAND_FOR_REVIEW" | "OVERTURN_TO_REVIEW",
    "cross_examination_questions": ["...", "..."],
    "required_evidence": ["..."],
    "final_opinion": "..."
  }
}
Every exhibit in key_exhibits MUST be an exact evidence ID from the input."""


def _deterministic_courtroom(
    case: dict[str, Any],
    trace: dict[str, Any],
    outcome: dict[str, Any] | None,
) -> dict[str, Any]:
    evidence = case.get("evidence", [])
    ev_ids = [ev["id"] for ev in evidence]
    weak_evs = [
        ev
        for ev in evidence
        if float(ev.get("learned_reliability", ev.get("source_reliability", 0.5))) < 0.65
    ]
    strong_evs = [
        ev
        for ev in evidence
        if float(ev.get("learned_reliability", ev.get("source_reliability", 0.5))) >= 0.80
    ]
    conflicts = trace.get("conflicts", [])
    missing = trace.get("missing_info", [])
    failed_policies = [p for p in trace.get("policy_checks", []) if not p.get("passed", True)]
    passed_policies = [p for p in trace.get("policy_checks", []) if p.get("passed", True)]
    decision = trace["decision"]
    confidence = float(trace["confidence"])
    breakdown = trace.get("confidence_breakdown") or {}
    self_audit = trace.get("self_audit") or {}

    prosecutor_exhibits = [
        eid
        for c in conflicts
        for eid in c.get("between", [])
        if eid in ev_ids
    ] or [ev["id"] for ev in weak_evs] or ev_ids[:2]

    prosecutor_rebuttals: list[str] = []
    if conflicts:
        c0 = conflicts[0]
        prosecutor_rebuttals.append(
            f"Material contradiction on {c0['field']}: {c0['detail']}."
        )
    if failed_policies:
        prosecutor_rebuttals.append(
            f"{len(failed_policies)} policy rule(s) failed: "
            + ", ".join(f"{p['rule']} ({p.get('detail', '')})" for p in failed_policies[:2])
            + "."
        )
    if missing:
        prosecutor_rebuttals.append(
            f"Unverified gaps remain: {'; '.join(missing[:2])}."
        )
    if weak_evs:
        prosecutor_rebuttals.append(
            f"Low-trust source(s) present: {', '.join(e['id'] + ' (' + e['source'] + ')' for e in weak_evs)}."
        )
    if not prosecutor_rebuttals:
        prosecutor_rebuttals.append(
            f"Even with passing checks, aleatoric uncertainty ({breakdown.get('aleatoric_uncertainty', 0.05) * 100:.0f}%) and unrecorded external debt pose residual default risk."
        )

    prosecutor_opening = (
        f"The {decision} decision at {confidence * 100:.1f}% confidence overlooks "
        f"{len(conflicts)} conflict(s), {len(failed_policies)} failed policy check(s), and "
        f"{len(missing)} missing verification item(s) for {case['applicant_name']}."
    )

    defense_exhibits = [ev["id"] for ev in strong_evs] or ev_ids[:2]
    defense_rebuttals: list[str] = []
    if passed_policies:
        defense_rebuttals.append(
            f"{len(passed_policies)}/{len(trace.get('policy_checks', []))} underwriting rules passed: "
            + ", ".join(p["rule"] for p in passed_policies[:3])
            + "."
        )
    if strong_evs:
        defense_rebuttals.append(
            f"High-trust institutional records corroborate the core metrics: "
            + ", ".join(
                f"{e['id']} ({e['source']} {round(float(e.get('learned_reliability', e['source_reliability'])) * 100)}%)"
                for e in strong_evs[:3]
            )
            + "."
        )
    if decision == "REVIEW":
        defense_rebuttals.append(
            "Escalating to REVIEW appropriately prevented premature capital deployment under uncertainty."
        )
    elif decision == "REJECT" and failed_policies:
        defense_rebuttals.append(
            "Policy failure threshold was breached on verified bureau/bank evidence, justifying REJECT."
        )

    defense_opening = (
        f"The {decision} verdict is grounded in {len(trace.get('evidence_used', []))} cited records "
        f"with source trust averaging {breakdown.get('source_trust_score', 0.8) * 100:.0f}% "
        f"and calibrated confidence {confidence * 100:.1f}%."
    )

    audit_risk = int(self_audit.get("audit_risk_score", 20))
    if self_audit.get("guardrail_triggered") or (decision == "APPROVE" and (conflicts or failed_policies)):
        ruling = "OVERTURN_TO_REVIEW"
    elif audit_risk >= 40 or (decision in ("APPROVE", "REJECT") and confidence < 0.50):
        ruling = "REMAND_FOR_REVIEW"
    else:
        ruling = "UPHOLD"

    burden_score = max(
        5,
        min(
            98,
            round(
                confidence * 65
                + (100 - audit_risk) * 0.35
                - (10 if conflicts else 0)
            ),
        ),
    )

    questions = [
        f"Does {case['applicant_name']}'s primary bank feed corroborate the declared income?"
        if conflicts
        else "Are there off-bureau liabilities not captured in the 6-month bank statement?",
        "Would tightening DTI to 35% alter the risk classification for this loan amount?",
    ]
    required_ev = list(missing) if missing else (
        ["Independent payroll / tax verification to close income discrepancy"]
        if conflicts
        else ["No additional documents required for standard audit"]
    )

    outcome_note = (
        f" Post-decision actual outcome was recorded as {outcome['actual']}."
        if outcome
        else ""
    )
    final_opinion = (
        f"Tribunal rules {ruling} on {trace['trace_id']} ({decision}, burden-of-proof {burden_score}%). "
        + (
            "Conflicting or unverified evidence prevents a high-certainty automated ruling."
            if ruling != "UPHOLD"
            else "Evidence provenance and policy margins sufficiently support the recorded verdict."
        )
        + outcome_note
    )

    return {
        "mode": "deterministic-tribunal",
        "prosecutor": {
            "agent": "Prosecutor (Risk Challenger)",
            "stance": f"Challenges {decision}",
            "opening_argument": prosecutor_opening,
            "key_exhibits": list(dict.fromkeys(prosecutor_exhibits)),
            "rebuttals": prosecutor_rebuttals,
        },
        "defense": {
            "agent": "Defense Counsel (Decision Advocate)",
            "stance": f"Defends {decision}",
            "opening_argument": defense_opening,
            "key_exhibits": list(dict.fromkeys(defense_exhibits)),
            "rebuttals": defense_rebuttals,
        },
        "investigator": {
            "agent": "Judge & Investigator (Arbiter)",
            "ruling": ruling,
            "burden_of_proof_score": burden_score,
            "cross_examination_questions": questions,
            "required_evidence": required_ev,
            "final_opinion": final_opinion,
        },
    }


def run_ai_courtroom(trace_id: str, force_refresh: bool = False) -> dict[str, Any]:
    """Run 3-agent AI Courtroom tribunal (Prosecutor, Defense, Judge) on a decision trace."""
    if not force_refresh:
        cached = get_courtroom_transcript(trace_id)
        if cached is not None:
            return cached

    trace = get_trace(trace_id)
    if not trace:
        raise LookupError(f"Trace not found: {trace_id}")
    case_id = get_case_id_for_trace(trace_id)
    case = get_case_with_evidence(case_id) if case_id else None
    if not case:
        raise LookupError(f"Case not found for trace: {trace_id}")
    outcome = get_outcome(trace_id)

    valid_ids = {ev["id"] for ev in case["evidence"]}
    base = _deterministic_courtroom(case, trace, outcome)

    prompt = json.dumps(
        {
            "case_id": case["case_id"],
            "applicant_name": case["applicant_name"],
            "loan_amount": case["loan_amount"],
            "decision": trace["decision"],
            "confidence": trace["confidence"],
            "evidence": case["evidence"],
            "conflicts": trace.get("conflicts", []),
            "missing_info": trace.get("missing_info", []),
            "policy_checks": trace.get("policy_checks", []),
            "self_audit": trace.get("self_audit"),
        },
        indent=2,
    )

    try:
        raw, model_used, _ = call_llm_with_meta(COURTROOM_SYSTEM_PROMPT, prompt)
        pros = raw.get("prosecutor", {})
        defn = raw.get("defense", {})
        inv = raw.get("investigator", {})
        p_ex = [x for x in pros.get("key_exhibits", []) if x in valid_ids]
        d_ex = [x for x in defn.get("key_exhibits", []) if x in valid_ids]
        ruling = inv.get("ruling")
        if ruling not in ("UPHOLD", "REMAND_FOR_REVIEW", "OVERTURN_TO_REVIEW"):
            ruling = base["investigator"]["ruling"]

        if pros.get("opening_argument") and defn.get("opening_argument") and inv.get("final_opinion"):
            base["mode"] = f"ai-courtroom ({model_used})"
            base["prosecutor"]["opening_argument"] = pros["opening_argument"]
            if p_ex:
                base["prosecutor"]["key_exhibits"] = p_ex
            if isinstance(pros.get("rebuttals"), list) and pros["rebuttals"]:
                base["prosecutor"]["rebuttals"] = [str(r) for r in pros["rebuttals"][:4]]

            base["defense"]["opening_argument"] = defn["opening_argument"]
            if d_ex:
                base["defense"]["key_exhibits"] = d_ex
            if isinstance(defn.get("rebuttals"), list) and defn["rebuttals"]:
                base["defense"]["rebuttals"] = [str(r) for r in defn["rebuttals"][:4]]

            base["investigator"]["ruling"] = ruling
            if isinstance(inv.get("cross_examination_questions"), list) and inv["cross_examination_questions"]:
                base["investigator"]["cross_examination_questions"] = [
                    str(q) for q in inv["cross_examination_questions"][:3]
                ]
            if isinstance(inv.get("required_evidence"), list) and inv["required_evidence"]:
                base["investigator"]["required_evidence"] = [
                    str(r) for r in inv["required_evidence"][:3]
                ]
            base["investigator"]["final_opinion"] = inv["final_opinion"]
    except Exception:
        # Keep deterministic multi-agent tribunal when Gemini is unavailable or rate-limited.
        pass

    result = {
        "trace_id": trace_id,
        "case_id": case_id,
        "applicant_name": case["applicant_name"],
        "decision": trace["decision"],
        "confidence": trace["confidence"],
        **base,
    }
    save_courtroom_transcript(trace_id, result)
    return result


def discover_tipping_points(trace_id: str) -> dict[str, Any]:
    """Automatically compute minimal counterfactual interventions that alter decision or confidence."""
    trace = get_trace(trace_id)
    if not trace:
        raise LookupError(f"Trace not found: {trace_id}")
    case_id = get_case_id_for_trace(trace_id)
    if not case_id:
        raise LookupError(f"Case link not found for trace: {trace_id}")
    case = get_case_with_evidence(case_id)
    if not case:
        raise LookupError(f"Case not found: {case_id}")

    ev = case["evidence"]
    income = _most_reliable_claim(ev, "monthly_income")
    emi = _most_reliable_claim(ev, "emi")
    score = _most_reliable_claim(ev, "credit_score")
    emp_years = _most_reliable_claim(ev, "employment_years")
    conflicts = trace.get("conflicts", [])
    missing = trace.get("missing_info", [])

    candidates: list[tuple[str, CounterfactualRequest]] = []
    if conflicts:
        candidates.append(
            (
                "Resolve conflicting claims (trust highest-reliability source)",
                CounterfactualRequest(resolve_conflicts=True, drop_unreliable_sources=True),
            )
        )
    if missing:
        candidates.append(
            (
                "Supply missing verification documents",
                CounterfactualRequest(supply_missing_info=True, resolve_conflicts=bool(conflicts)),
            )
        )
    if _is_number(score) and score < 650:
        candidates.append(
            (
                f"Raise credit score from {int(score)} to 650 (+{650 - int(score)} pts)",
                CounterfactualRequest(
                    credit_score=650,
                    resolve_conflicts=bool(conflicts),
                    supply_missing_info=bool(missing),
                ),
            )
        )
    if _is_number(income) and _is_number(emi) and income > 0 and emi > 0.40 * income:
        target_emi = int(income * 0.40)
        candidates.append(
            (
                f"Reduce monthly EMI from {int(emi):,} to {target_emi:,} (40% DTI cap)",
                CounterfactualRequest(
                    emi=target_emi,
                    resolve_conflicts=bool(conflicts),
                    supply_missing_info=bool(missing),
                ),
            )
        )
    if _is_number(emp_years) and emp_years < 1:
        candidates.append(
            (
                "Meet minimum 1.0 year employment tenure",
                CounterfactualRequest(
                    employment_years=1.0,
                    resolve_conflicts=bool(conflicts),
                    supply_missing_info=bool(missing),
                ),
            )
        )
    if trace["decision"] == "APPROVE":
        candidates.append(
            (
                "Stress test under Conservative Policy (DTI <= 35%, Score >= 700)",
                CounterfactualRequest(policy_profile="conservative"),
            )
        )
    if not candidates:
        candidates.append(
            (
                "Test Conservative Policy sensitivity (DTI <= 35%, Score >= 700)",
                CounterfactualRequest(policy_profile="conservative"),
            )
        )

    tipping_points: list[dict[str, Any]] = []
    for label, req in candidates:
        sim = simulate_counterfactual(case, trace, req)
        tipping_points.append(
            {
                "label": label,
                "request": req.model_dump(exclude_none=True),
                "simulated_decision": sim["simulated_decision"],
                "decision_changed": sim["decision_changed"],
                "simulated_confidence": sim["simulated_confidence"],
                "confidence_delta": sim["confidence_delta"],
                "summary": sim["summary"],
            }
        )

    return {
        "trace_id": trace_id,
        "baseline_decision": trace["decision"],
        "baseline_confidence": trace["confidence"],
        "tipping_points": tipping_points,
    }


def run_decision_recall(
    faulty_source: str | None = None,
    faulty_evidence_id: str | None = None,
    reliability_threshold: float = 0.60,
) -> dict[str, Any]:
    """Scan all historical traces to recall decisions relying on faulty or degraded evidence."""
    traces = list_traces()
    learned_map = get_all_source_reliabilities()

    if faulty_source:
        flagged_sources = [faulty_source]
    elif faulty_evidence_id:
        flagged_sources = []
    else:
        flagged_sources = [
            src for src, rel in sorted(learned_map.items()) if rel < reliability_threshold
        ]

    recalled: list[dict[str, Any]] = []
    for trace in traces:
        tid = trace["trace_id"]
        case_id = get_case_id_for_trace(tid)
        if not case_id:
            continue
        case = get_case_with_evidence(case_id)
        if not case:
            continue

        matched_ev = []
        for ev in case["evidence"]:
            if faulty_evidence_id and ev["id"] == faulty_evidence_id:
                matched_ev.append(ev)
            elif faulty_source and ev["source"] == faulty_source:
                matched_ev.append(ev)
            elif not faulty_source and not faulty_evidence_id and ev["source"] in flagged_sources:
                matched_ev.append(ev)

        if not matched_ev:
            continue

        matched_ids = {ev["id"] for ev in matched_ev}
        cited_ids = set(trace.get("evidence_used", []))
        used_in_reasoning = len(matched_ids & cited_ids) > 0

        # Simulate quarantining the faulty evidence items to measure decision blast radius.
        remaining_ev = [ev for ev in case["evidence"] if ev["id"] not in matched_ids]
        if remaining_ev:
            rem_conflicts = detect_conflicts(remaining_ev)
            rem_policies = run_policy_checks(remaining_ev, case.get("loan_amount"))
            rem_steps = [
                ReasoningStep(
                    step=s["step"],
                    claim=s["claim"],
                    cites=[c for c in s.get("cites", []) if c not in matched_ids],
                )
                for s in trace.get("reasoning_steps", [])
            ]
            if not any(s.cites for s in rem_steps):
                rem_steps = [
                    ReasoningStep(
                        step=1,
                        claim="Quarantine re-evaluation without compromised evidence.",
                        cites=[e["id"] for e in remaining_ev],
                    )
                ]
            cal = get_calibration_factor()
            rem_breakdown = compute_confidence_breakdown(
                evidence=remaining_ev,
                reasoning_steps=rem_steps,
                conflicts=rem_conflicts,
                missing_info=trace.get("missing_info", []),
                policy_checks=rem_policies,
                calibration_factor=cal,
            )
            failed_count = sum(1 for p in rem_policies if not p.passed)
            if failed_count >= 2:
                quarantine_decision = "REJECT"
            elif rem_conflicts or failed_count == 1:
                quarantine_decision = "REVIEW"
            else:
                quarantine_decision = "APPROVE"
            quarantine_conf = rem_breakdown.calibrated_score
        else:
            quarantine_decision = "REVIEW"
            quarantine_conf = 0.25

        decision_changed = quarantine_decision != trace["decision"]
        conf_shift = round(quarantine_conf - float(trace["confidence"]), 4)

        if trace["decision"] == "APPROVE" and (used_in_reasoning or decision_changed):
            severity = "CRITICAL"
            action = "REVOKE_AND_REUNDERWRITE"
        elif used_in_reasoning or abs(conf_shift) >= 0.10 or decision_changed:
            severity = "HIGH"
            action = "ESCALATE_TO_REVIEW"
        else:
            severity = "MODERATE"
            action = "AUDIT_LOG_NOTICE"

        recalled.append(
            {
                "trace_id": tid,
                "case_id": case_id,
                "applicant_name": case["applicant_name"],
                "original_decision": trace["decision"],
                "original_confidence": trace["confidence"],
                "quarantined_decision": quarantine_decision,
                "quarantined_confidence": quarantine_conf,
                "decision_changed": decision_changed,
                "confidence_shift": conf_shift,
                "used_in_reasoning": used_in_reasoning,
                "affected_evidence": [
                    {
                        "id": ev["id"],
                        "source": ev["source"],
                        "learned_reliability": ev.get("learned_reliability", ev["source_reliability"]),
                    }
                    for ev in matched_ev
                ],
                "severity": severity,
                "recommended_action": action,
            }
        )

    severity_rank = {"CRITICAL": 0, "HIGH": 1, "MODERATE": 2}
    recalled.sort(key=lambda r: (severity_rank.get(r["severity"], 3), -abs(r["confidence_shift"])))

    return {
        "flagged_sources": flagged_sources,
        "faulty_evidence_id": faulty_evidence_id,
        "reliability_threshold": reliability_threshold,
        "total_traces_scanned": len(traces),
        "affected_count": len(recalled),
        "critical_count": sum(1 for r in recalled if r["severity"] == "CRITICAL"),
        "recalled_traces": recalled,
    }


def get_decision_time_machine(case_id: str) -> dict[str, Any]:
    """Return chronological trace snapshots and Untrained-Baseline vs Learned-Now comparison."""
    case = get_case_with_evidence(case_id)
    if not case:
        raise LookupError(f"Case not found: {case_id}")

    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT t.seq, t.trace_id
            FROM traces t
            JOIN case_traces ct ON ct.trace_id = t.trace_id
            WHERE ct.case_id = ?
            ORDER BY t.seq ASC
            """,
            (case_id,),
        ).fetchall()

    snapshots: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, start=1):
        trace = get_trace(row["trace_id"])
        if not trace:
            continue
        outcome = get_outcome(trace["trace_id"])
        snapshots.append(
            {
                "version": idx,
                "seq": row["seq"],
                "trace_id": trace["trace_id"],
                "decision": trace["decision"],
                "confidence": trace["confidence"],
                "risk_tier": trace.get("risk_tier"),
                "predicted_outcome": trace.get("predicted_outcome"),
                "actual_outcome": outcome["actual"] if outcome else None,
                "audit_verdict": (trace.get("self_audit") or {}).get("audit_verdict"),
                "audit_risk_score": (trace.get("self_audit") or {}).get("audit_risk_score"),
                "created_at": trace.get("created_at"),
                "llm_model": trace.get("llm_model"),
                "confidence_breakdown": trace.get("confidence_breakdown"),
            }
        )

    # Compare Untrained Initial Weights (t=0) vs Current Learned Trust Engine (t=now).
    latest_trace = get_trace(rows[-1]["trace_id"]) if rows else None
    baseline_ev = [
        {
            **ev,
            "learned_reliability": float(
                DEFAULT_SOURCE_RELIABILITY.get(ev["source"], ev.get("raw_reliability", ev["source_reliability"]))
            ),
        }
        for ev in case["evidence"]
    ]
    learned_ev = case["evidence"]

    steps = [
        ReasoningStep.model_validate(s)
        for s in (latest_trace.get("reasoning_steps", []) if latest_trace else [])
    ]
    if not steps:
        steps = [
            ReasoningStep(
                step=1,
                claim="Evaluated available evidence records.",
                cites=[ev["id"] for ev in case["evidence"]],
            )
        ]

    conflicts = detect_conflicts(case["evidence"])
    policies = run_policy_checks(case["evidence"], case.get("loan_amount"))
    missing = latest_trace.get("missing_info", []) if latest_trace else []

    baseline_breakdown = compute_confidence_breakdown(
        evidence=baseline_ev,
        reasoning_steps=steps,
        conflicts=conflicts,
        missing_info=missing,
        policy_checks=policies,
        calibration_factor=1.0,
    )
    current_cal = get_calibration_factor()
    effective_cal = get_effective_calibration_multiplier(baseline_breakdown.raw_score)
    learned_breakdown = compute_confidence_breakdown(
        evidence=learned_ev,
        reasoning_steps=steps,
        conflicts=conflicts,
        missing_info=missing,
        policy_checks=policies,
        calibration_factor=effective_cal,
    )

    if latest_trace and latest_trace["decision"] == "REVIEW":
        if baseline_breakdown.calibrated_score > 0.72:
            baseline_breakdown = baseline_breakdown.model_copy(update={"calibrated_score": 0.72})
        if learned_breakdown.calibrated_score > 0.72:
            learned_breakdown = learned_breakdown.model_copy(update={"calibrated_score": 0.72})

    learned_map = get_all_source_reliabilities()
    weight_shifts = []
    seen_src: set[str] = set()
    for ev in case["evidence"]:
        src = ev["source"]
        if src in seen_src:
            continue
        seen_src.add(src)
        base_rel = float(DEFAULT_SOURCE_RELIABILITY.get(src, ev["source_reliability"]))
        now_rel = float(learned_map.get(src, base_rel))
        weight_shifts.append(
            {
                "source": src,
                "baseline_reliability": round(base_rel, 4),
                "learned_reliability": round(now_rel, 4),
                "delta": round(now_rel - base_rel, 4),
            }
        )

    return {
        "case_id": case_id,
        "applicant_name": case["applicant_name"],
        "loan_amount": case["loan_amount"],
        "snapshot_count": len(snapshots),
        "snapshots": snapshots,
        "era_comparison": {
            "baseline_confidence": baseline_breakdown.calibrated_score,
            "learned_confidence": learned_breakdown.calibrated_score,
            "confidence_delta": round(
                learned_breakdown.calibrated_score - baseline_breakdown.calibrated_score, 4
            ),
            "current_calibration_factor": current_cal,
            "baseline_breakdown": baseline_breakdown.model_dump(),
            "learned_breakdown": learned_breakdown.model_dump(),
            "source_weight_shifts": weight_shifts,
        },
    }
