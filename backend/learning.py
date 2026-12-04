import json
from typing import Any, Literal, Optional

from db import (
    get_all_source_reliabilities,
    get_calibration_bins,
    get_calibration_factor,
    get_case_with_evidence,
    get_effective_calibration_multiplier,
    get_evidence_by_ids,
    get_latest_trace_id_for_case,
    get_outcome,
    get_reliability_history,
    get_seed_outcome,
    get_source_reliability,
    get_trace,
    list_outcomes_with_traces,
    save_calibration_bins,
    save_outcome,
    save_recall_alert,
    update_calibration_factor,
    update_source_reliability,
)
from engine import compute_confidence_breakdown
from models import Conflict, Outcome, PolicyCheck, ReasoningStep
from seed import DEFAULT_SOURCE_RELIABILITY


def score_decision(decision: str, actual: str) -> Optional[bool]:
    """Return True if correct, False if wrong, or None for neutral REVIEW."""
    if decision == "REVIEW":
        return None
    if decision == "APPROVE":
        return actual == "REPAID"
    if decision == "REJECT":
        return actual == "DEFAULTED"
    return None


def _cited_evidence_ids(trace: dict) -> list[str]:
    seen: set[str] = set()
    ids: list[str] = []
    for step in trace.get("reasoning_steps", []):
        for cite in step.get("cites", []):
            if cite not in seen:
                seen.add(cite)
                ids.append(cite)
    for cite in trace.get("evidence_used", []):
        if cite not in seen:
            seen.add(cite)
            ids.append(cite)
    return ids


def _recompute_calibration() -> None:
    rows = list_outcomes_with_traces()
    scored = []
    for r in rows:
        res = score_decision(r["decision"], r["actual"])
        if res is not None:
            scored.append((res, float(r["confidence"])))

    if not scored:
        save_calibration_bins(
            [
                {"bin_key": "0-40%", "min_conf": 0.0, "max_conf": 0.4, "sample_count": 0, "multiplier": 1.0},
                {"bin_key": "40-60%", "min_conf": 0.4, "max_conf": 0.6, "sample_count": 0, "multiplier": 1.0},
                {"bin_key": "60-80%", "min_conf": 0.6, "max_conf": 0.8, "sample_count": 0, "multiplier": 1.0},
                {"bin_key": "80-100%", "min_conf": 0.8, "max_conf": 1.01, "sample_count": 0, "multiplier": 1.0},
            ]
        )
        return

    accuracy = sum(1 for ok, _ in scored if ok) / len(scored)
    avg_confidence = sum(conf for _, conf in scored) / len(scored)
    if avg_confidence <= 0:
        factor = 1.0
    else:
        factor = max(0.5, min(1.2, round(accuracy / avg_confidence, 4)))
    update_calibration_factor(factor)

    # Also update per-bucket empirical calibration multipliers (Laplace-friendly bounds).
    bin_defs = [
        ("0-40%", 0.0, 0.4),
        ("40-60%", 0.4, 0.6),
        ("60-80%", 0.6, 0.8),
        ("80-100%", 0.8, 1.01),
    ]
    bins_payload: list[dict] = []
    for key, low, high in bin_defs:
        in_bin = [(ok, conf) for ok, conf in scored if low <= conf < high]
        if in_bin:
            bin_acc = sum(1 for ok, _ in in_bin if ok) / len(in_bin)
            bin_conf = sum(conf for _, conf in in_bin) / len(in_bin)
            mult = max(0.5, min(1.2, round(bin_acc / bin_conf, 4))) if bin_conf > 0 else factor
        else:
            mult = factor
        bins_payload.append(
            {
                "bin_key": key,
                "min_conf": low,
                "max_conf": high,
                "sample_count": len(in_bin),
                "multiplier": mult,
            }
        )
    save_calibration_bins(bins_payload)


def record_outcome(
    trace_id: str,
    actual: Literal["REPAID", "DEFAULTED"],
) -> Outcome:
    """Record actual outcome, attribute errors, update source reliability and calibration."""
    trace = get_trace(trace_id)
    if not trace:
        raise LookupError(f"Trace not found: {trace_id}")

    if get_outcome(trace_id) is not None:
        raise ValueError(f"Outcome already recorded for trace: {trace_id}")

    correct = score_decision(trace["decision"], actual)
    cited_ids = _cited_evidence_ids(trace)
    cited_evidence = get_evidence_by_ids(cited_ids)

    error_attribution: list[str] = []

    if correct is False:
        conflict_ids = {
            eid
            for c in trace.get("conflicts", [])
            for eid in c.get("between", [])
        }
        all_cited_sources: list[str] = []
        blame_weights: dict[str, float] = {}
        seen_unreliable: set[str] = set()
        seen_all: set[str] = set()

        for ev in cited_evidence:
            src = ev["source"]
            rel = float(ev.get("learned_reliability", ev.get("source_reliability", 0.5)))
            if src not in seen_all:
                seen_all.add(src)
                all_cited_sources.append(src)
                blame_weights[src] = 0.03
            if ev["id"] in conflict_ids or rel < 0.6:
                blame_weights[src] = 0.07
            if rel < 0.6 and src not in seen_unreliable:
                seen_unreliable.add(src)
                error_attribution.append(f"unreliable_source:{src}")

        if trace.get("conflicts") and trace["decision"] == "APPROVE":
            error_attribution.append("ignored_conflict")

        if trace.get("missing_info") and trace["decision"] == "APPROVE":
            error_attribution.append("missing_info_ignored")

        if trace["decision"] == "APPROVE" and any(
            not p.get("passed", True) for p in trace.get("policy_checks", [])
        ):
            error_attribution.append("policy_violation_overlooked")

        if trace["decision"] == "REJECT" and actual == "REPAID":
            error_attribution.append("underconfidence_false_reject")

        if float(trace["confidence"]) > 0.8:
            error_attribution.append("overconfidence")

        self_audit = trace.get("self_audit") or {}
        if self_audit.get("audit_verdict") in ("CAUTION", "FLAGGED_FOR_REVIEW"):
            error_attribution.append("self_audit_warning_ignored")

        for src in all_cited_sources:
            current = get_source_reliability(src)
            if current is None:
                continue
            penalty = blame_weights.get(src, 0.05)
            new_rel = max(0.1, round(current - penalty, 4))
            delta = round(new_rel - current, 4)
            if delta == 0:
                continue
            update_source_reliability(
                source=src,
                new_rel=new_rel,
                delta=delta,
                reason=f"cited in wrong {trace['decision']} ({actual})",
                trace_id=trace_id,
            )

    elif correct is True:
        # Exclude sources whose cited evidence was overruled in a conflict so false/inflated claims
        # do not gain trust just because higher-reliability evidence led to the right verdict.
        ev_by_id = {ev["id"]: ev for ev in cited_evidence}
        overruled_ids: set[str] = set()
        for conflict in trace.get("conflicts", []):
            between = conflict.get("between", [])
            if len(between) < 2:
                continue
            ev_a = ev_by_id.get(between[0])
            ev_b = ev_by_id.get(between[1])
            if not ev_a or not ev_b:
                continue
            rel_a = float(ev_a.get("learned_reliability", ev_a.get("source_reliability", 0.5)))
            rel_b = float(ev_b.get("learned_reliability", ev_b.get("source_reliability", 0.5)))
            if rel_a < rel_b:
                overruled_ids.add(ev_a["id"])
            elif rel_b < rel_a:
                overruled_ids.add(ev_b["id"])

        clean_sources: list[str] = []
        overruled_sources: list[str] = []
        seen_clean: set[str] = set()
        seen_overruled: set[str] = set()
        for ev in cited_evidence:
            src = ev["source"]
            if ev["id"] in overruled_ids:
                if src not in seen_overruled:
                    seen_overruled.add(src)
                    overruled_sources.append(src)
            elif src not in seen_clean:
                seen_clean.add(src)
                clean_sources.append(src)

        for src in clean_sources:
            current = get_source_reliability(src)
            if current is None:
                continue
            new_rel = min(0.95, round(current + 0.02, 4))
            delta = round(new_rel - current, 4)
            if delta == 0:
                continue
            update_source_reliability(
                source=src,
                new_rel=new_rel,
                delta=delta,
                reason=f"cited in correct {trace['decision']}",
                trace_id=trace_id,
            )

        for src in overruled_sources:
            if src in seen_clean:
                continue
            current = get_source_reliability(src)
            if current is None:
                continue
            new_rel = max(0.1, round(current - 0.03, 4))
            delta = round(new_rel - current, 4)
            if delta == 0:
                continue
            update_source_reliability(
                source=src,
                new_rel=new_rel,
                delta=delta,
                reason=f"overruled conflicting claim in {trace['decision']}",
                trace_id=trace_id,
            )

    save_outcome(trace_id, actual, error_attribution)
    _recompute_calibration()

    recalled_ids: list[str] = []
    degraded_sources = [
        src for src, rel in get_all_source_reliabilities().items() if rel < 0.60
    ]
    if any(attr.startswith("unreliable_source:") for attr in error_attribution) or (
        correct is False and degraded_sources
    ):
        from courtroom import run_decision_recall

        recall_res = run_decision_recall(reliability_threshold=0.60)
        recalled_ids = [
            item["trace_id"]
            for item in recall_res.get("recalled_traces", [])
            if item["trace_id"] != trace_id
        ]
        if recall_res.get("affected_count", 0) > 0:
            save_recall_alert(
                trigger_trace_id=trace_id,
                flagged_sources=recall_res.get("flagged_sources", []),
                affected_count=recall_res["affected_count"],
                critical_count=recall_res["critical_count"],
                recalled_trace_ids=recalled_ids,
            )

    return Outcome(
        trace_id=trace_id,
        actual=actual,
        error_attribution=error_attribution,
        recalled_count=len(recalled_ids),
        recalled_trace_ids=recalled_ids,
    )


def record_auto_outcome(case_id: str) -> Outcome:
    """Submit the hidden seed outcome for the given case's latest trace."""
    actual = get_seed_outcome(case_id)
    if not actual:
        raise LookupError(f"Seed outcome not found for case: {case_id}")

    trace_id = get_latest_trace_id_for_case(case_id)
    if not trace_id:
        raise LookupError(f"No trace found for case: {case_id}")

    return record_outcome(trace_id, actual)  # type: ignore[arg-type]


def get_calibration_entries() -> list[dict]:
    """Return [{trace_id, confidence, correct}] for all recorded outcomes."""
    rows = list_outcomes_with_traces()
    return [
        {
            "trace_id": r["trace_id"],
            "confidence": r["confidence"],
            "correct": score_decision(r["decision"], r["actual"]),
        }
        for r in rows
    ]


def _compute_ece(items: list[tuple[bool, float]]) -> Optional[float]:
    if not items:
        return None
    buckets = [(0.0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.01)]
    total = len(items)
    ece = 0.0
    for low, high in buckets:
        in_bucket = [(ok, conf) for ok, conf in items if low <= conf < high]
        if not in_bucket:
            continue
        acc = sum(1 for ok, _ in in_bucket if ok) / len(in_bucket)
        avg_conf = sum(conf for _, conf in in_bucket) / len(in_bucket)
        ece += (len(in_bucket) / total) * abs(acc - avg_conf)
    return round(ece, 4)


def _compute_slice_metrics(items: list[tuple[bool, float]]) -> dict:
    if not items:
        return {"count": 0, "accuracy": None, "brier": None, "ece": None}
    accuracy = sum(1 for ok, _ in items if ok) / len(items)
    brier = sum(((1.0 if ok else 0.0) - conf) ** 2 for ok, conf in items) / len(items)
    return {
        "count": len(items),
        "accuracy": round(accuracy, 4),
        "brier": round(brier, 4),
        "ece": _compute_ece(items),
    }


def get_learning_metrics() -> dict:
    """Return accuracy, Brier score, and ECE for first half vs second half of scored traces."""
    rows = list_outcomes_with_traces()
    scored: list[tuple[bool, float]] = []
    for r in rows:
        res = score_decision(r["decision"], r["actual"])
        if res is not None:
            scored.append((res, float(r["confidence"])))

    mid = len(scored) // 2
    return {
        "total_scored": len(scored),
        "calibration_factor": get_calibration_factor(),
        "calibration_bins": get_calibration_bins(),
        "overall": _compute_slice_metrics(scored),
        "first_half": _compute_slice_metrics(scored[:mid]),
        "second_half": _compute_slice_metrics(scored[mid:]),
    }


def get_sources_summary() -> list[dict[str, Any]]:
    """Return baseline vs current learned reliability and update counts for all sources."""
    current_map = get_all_source_reliabilities()
    history = get_reliability_history()
    summary: list[dict[str, Any]] = []
    for src, current_rel in sorted(current_map.items()):
        hist = history.get(src, [])
        baseline = (
            float(hist[0]["reliability"])
            if hist
            else float(DEFAULT_SOURCE_RELIABILITY.get(src, current_rel))
        )
        updates = sum(1 for item in hist if float(item.get("delta", 0.0)) != 0.0)
        summary.append(
            {
                "source": src,
                "baseline_reliability": round(baseline, 4),
                "current_reliability": round(current_rel, 4),
                "delta": round(current_rel - baseline, 4),
                "updates": updates,
            }
        )
    return summary


def get_learning_replay() -> dict[str, Any]:
    """Replay scored historical decisions under current learned reliabilities and calibration."""
    rows = list_outcomes_with_traces()
    current_cal = get_calibration_factor()
    items: list[dict[str, Any]] = []
    before_pairs: list[tuple[bool, float]] = []
    after_pairs: list[tuple[bool, float]] = []

    for r in rows:
        correct = score_decision(r["decision"], r["actual"])
        if correct is None or not r.get("case_id"):
            continue
        case = get_case_with_evidence(r["case_id"])
        trace = get_trace(r["trace_id"])
        if not case or not trace:
            continue

        steps = [ReasoningStep.model_validate(s) for s in trace.get("reasoning_steps", [])]
        conflicts = [Conflict.model_validate(c) for c in trace.get("conflicts", [])]
        policies = [PolicyCheck.model_validate(p) for p in trace.get("policy_checks", [])]

        prelim_breakdown = compute_confidence_breakdown(
            evidence=case["evidence"],
            reasoning_steps=steps,
            conflicts=conflicts,
            missing_info=trace.get("missing_info", []),
            policy_checks=policies,
            calibration_factor=current_cal,
        )
        effective_cal = get_effective_calibration_multiplier(prelim_breakdown.raw_score)
        replayed_breakdown = compute_confidence_breakdown(
            evidence=case["evidence"],
            reasoning_steps=steps,
            conflicts=conflicts,
            missing_info=trace.get("missing_info", []),
            policy_checks=policies,
            calibration_factor=effective_cal,
        )

        old_conf = round(float(trace["confidence"]), 4)
        new_conf = (
            min(0.72, replayed_breakdown.calibrated_score)
            if trace["decision"] == "REVIEW"
            else replayed_breakdown.calibrated_score
        )
        before_pairs.append((correct, old_conf))
        after_pairs.append((correct, new_conf))

        items.append(
            {
                "case_id": r["case_id"],
                "trace_id": r["trace_id"],
                "decision": trace["decision"],
                "actual": r["actual"],
                "correct": correct,
                "original_confidence": old_conf,
                "replayed_confidence": new_conf,
                "confidence_shift": round(new_conf - old_conf, 4),
                "error_attribution": json.loads(r["error_attribution"])
                if r.get("error_attribution")
                else [],
            }
        )

    before_metrics = _compute_slice_metrics(before_pairs)
    after_metrics = _compute_slice_metrics(after_pairs)
    return {
        "calibration_factor": current_cal,
        "count": len(items),
        "before": before_metrics,
        "after": after_metrics,
        "items": items,
    }
