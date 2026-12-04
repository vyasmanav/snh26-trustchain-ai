import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from audit import (
    build_claim_provenance_matrix,
    run_portfolio_stress_test,
    simulate_counterfactual,
)
from chain import verify_chain
from courtroom import (
    discover_tipping_points,
    get_decision_time_machine,
    run_ai_courtroom,
    run_decision_recall,
)
from db import (
    create_custom_case,
    get_case_id_for_trace,
    get_case_with_evidence,
    get_courtroom_transcript,
    get_evidence_by_ids,
    get_latest_recall_alert,
    get_learning_events,
    get_outcome,
    get_reliability_history,
    get_trace,
    init_db,
    list_cases,
    list_traces,
    repair_tampered_traces,
    tamper_trace_decision,
)
from engine import decide_case, decide_case_with_meta
from learning import (
    get_calibration_entries,
    get_learning_metrics,
    get_learning_replay,
    get_sources_summary,
    record_auto_outcome,
    record_outcome,
    score_decision,
)
from models import (
    CounterfactualRequest,
    CreateCaseRequest,
    ExtractClaimsRequest,
    Outcome,
    RecallScanRequest,
    StressTestRequest,
    Trace,
)
from parser import extract_claims_from_text, extract_text_from_upload
from seed import ADVERSARIAL_PRESETS, DEFAULT_SOURCE_RELIABILITY, seed_data


class DecideRequest(BaseModel):
    case_id: str
    policy_profile: Literal["standard", "conservative", "growth"] = "standard"


class OutcomeRequest(BaseModel):
    trace_id: str
    actual: Literal["REPAID", "DEFAULTED"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="TrustChain AI", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200", "http://127.0.0.1:4200"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/traces", response_model=list[Trace])
def get_traces():
    return list_traces()


@app.get("/traces/{trace_id}", response_model=Trace)
def get_trace_by_id(trace_id: str):
    trace = get_trace(trace_id)
    if not trace:
        raise HTTPException(status_code=404, detail="Trace not found")
    return trace


@app.get("/traces/{trace_id}/detail")
def get_trace_detail(trace_id: str):
    trace = get_trace(trace_id)
    if not trace:
        raise HTTPException(status_code=404, detail="Trace not found")
    case_id = get_case_id_for_trace(trace_id)
    case_obj = get_case_with_evidence(case_id) if case_id else None
    all_case_evidence = case_obj["evidence"] if case_obj else []
    evidence = (
        all_case_evidence
        if all_case_evidence
        else get_evidence_by_ids(trace.get("evidence_used", []))
    )
    claim_matrix = build_claim_provenance_matrix(evidence, trace.get("conflicts", []))
    outcome = get_outcome(trace_id)
    return {
        "trace": trace,
        "case_id": case_id,
        "applicant_name": case_obj["applicant_name"] if case_obj else None,
        "loan_amount": case_obj["loan_amount"] if case_obj else None,
        "evidence": evidence,
        "claim_matrix": claim_matrix,
        "outcome": outcome,
    }


@app.post("/traces/{trace_id}/counterfactual")
def run_counterfactual(trace_id: str, req: CounterfactualRequest):
    trace = get_trace(trace_id)
    if not trace:
        raise HTTPException(status_code=404, detail="Trace not found")
    case_id = get_case_id_for_trace(trace_id)
    if not case_id:
        raise HTTPException(status_code=404, detail="Case link not found for trace")
    case = get_case_with_evidence(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    return simulate_counterfactual(case, trace, req)


@app.get("/traces/{trace_id}/courtroom")
def get_saved_courtroom(trace_id: str):
    return get_courtroom_transcript(trace_id)


@app.post("/traces/{trace_id}/courtroom")
def trace_courtroom(trace_id: str, refresh: bool = False):
    try:
        return run_ai_courtroom(trace_id, force_refresh=refresh)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/traces/{trace_id}/tipping-points")
def trace_tipping_points(trace_id: str):
    try:
        return discover_tipping_points(trace_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/traces/{trace_id}/export")
def export_trace_audit(trace_id: str):
    detail = get_trace_detail(trace_id)
    trace = detail["trace"]
    outcome = detail["outcome"]
    chain_status = verify_chain()

    lines = [
        f"# TrustChain AI — Technical Audit Brief ({trace['trace_id']})",
        "",
        f"- **Case ID**: {detail['case_id'] or 'N/A'}",
        f"- **Applicant**: {detail['applicant_name'] or 'N/A'}",
        f"- **Decision**: {trace['decision']} (Confidence: {trace['confidence'] * 100:.1f}%)",
        f"- **Predicted Outcome**: {trace.get('predicted_outcome') or 'N/A'} | **Risk Tier**: {trace.get('risk_tier') or 'N/A'}",
        f"- **Model**: {trace.get('llm_model') or 'N/A'}",
        f"- **Trace Hash**: `{trace['hash']}`",
        f"- **Evidence Merkle Root**: `{trace.get('evidence_merkle_root') or 'N/A'}`",
        f"- **Chain Integrity**: {'VALID' if chain_status['valid'] else 'BROKEN'}",
        "",
        "## Policy Checks",
    ]
    for check in trace.get("policy_checks", []):
        status = "PASS" if check["passed"] else "FAIL"
        lines.append(f"- [{status}] {check['rule']} ({check.get('detail', '')})")

    lines.append("")
    lines.append("## Reasoning Path")
    for step in trace.get("reasoning_steps", []):
        cites = ", ".join(step.get("cites", [])) or "None"
        lines.append(f"{step['step']}. {step['claim']} _(cites: {cites})_")

    if trace.get("self_audit"):
        sa = trace["self_audit"]
        lines.extend(
            [
                "",
                "## Self-Audit Critique",
                f"- **Verdict**: {sa['audit_verdict']} (Risk Score: {sa['audit_risk_score']}/100)",
                f"- **Citation Integrity**: {sa['citation_integrity']}",
                f"- **Devil's Advocate**: {sa['devils_advocate']}",
            ]
        )

    if outcome:
        lines.extend(
            [
                "",
                "## Post-Decision Outcome",
                f"- **Actual**: {outcome['actual']}",
                f"- **Error Attribution**: {', '.join(outcome['error_attribution']) or 'None'}",
            ]
        )

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "chain_status": chain_status,
        "audit_bundle": detail,
        "markdown_brief": "\n".join(lines),
    }


@app.get("/verify-chain")
def check_chain():
    return verify_chain()


@app.post("/seed")
def run_seed():
    return seed_data()


@app.get("/cases")
def get_cases():
    return list_cases()


@app.get("/cases/presets")
def get_case_presets():
    return ADVERSARIAL_PRESETS


@app.post("/cases/extract-claims")
def extract_claims(req: ExtractClaimsRequest):
    return {"claims": extract_claims_from_text(req.text)}


@app.post("/cases/upload-document")
async def upload_document(file: UploadFile = File(...)):
    raw_bytes = await file.read()
    text = extract_text_from_upload(file.filename or "document.txt", raw_bytes)
    claims = extract_claims_from_text(text)
    return {
        "filename": file.filename,
        "extracted_text": text,
        "claims": claims,
    }


@app.post("/cases")
def create_case(req: CreateCaseRequest):
    case_id = req.case_id or f"CASE-USR-{uuid.uuid4().hex[:4].upper()}"
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ev_items = []
    for idx, ev in enumerate(req.evidence, start=1):
        rel = (
            ev.source_reliability
            if ev.source_reliability is not None
            else DEFAULT_SOURCE_RELIABILITY.get(ev.source, 0.5)
        )
        ev_items.append(
            {
                "id": ev.id or f"EV-{case_id}-{idx}",
                "type": ev.type,
                "source": ev.source,
                "source_reliability": rel,
                "timestamp": ev.timestamp or now_iso,
                "content": ev.content,
                "claims": [c.model_dump() for c in ev.claims],
            }
        )

    try:
        created = create_custom_case(
            case_id=case_id,
            applicant_name=req.applicant_name,
            loan_amount=req.loan_amount,
            evidence_items=ev_items,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    trace = None
    if req.auto_decide:
        trace = decide_case(case_id)

    return {
        "case": created,
        "trace": trace.model_dump() if trace else None,
    }


@app.get("/cases/{case_id}")
def get_case(case_id: str):
    case = get_case_with_evidence(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


@app.post("/decide", response_model=Trace)
def decide(req: DecideRequest):
    try:
        return decide_case(req.case_id, policy_profile=req.policy_profile)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        return JSONResponse(status_code=502, content={"error": str(exc)})


@app.post("/outcome", response_model=Outcome)
def submit_outcome(req: OutcomeRequest):
    try:
        return record_outcome(req.trace_id, req.actual)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/calibration")
def get_calibration():
    return get_calibration_entries()


@app.get("/reliability")
def get_reliability():
    return get_reliability_history()


@app.get("/sources")
def get_sources():
    return get_sources_summary()


@app.get("/metrics")
def get_metrics():
    return get_learning_metrics()


@app.get("/learning/replay")
def learning_replay():
    return get_learning_replay()


@app.get("/learning-events")
def learning_events():
    return get_learning_events()


@app.post("/analytics/stress-test")
def portfolio_stress_test(req: StressTestRequest):
    return run_portfolio_stress_test(
        max_dti_pct=req.max_dti_pct,
        min_credit_score=req.min_credit_score,
        min_employment_years=req.min_employment_years,
        max_lti=req.max_lti,
    )


@app.get("/recall/latest")
def latest_recall():
    return get_latest_recall_alert()


@app.post("/recall/scan")
def recall_scan(req: RecallScanRequest):
    return run_decision_recall(
        faulty_source=req.faulty_source,
        faulty_evidence_id=req.faulty_evidence_id,
        reliability_threshold=req.reliability_threshold,
    )


@app.get("/time-machine/{case_id}")
def decision_time_machine(case_id: str):
    try:
        return get_decision_time_machine(case_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/auto-outcome/{case_id}", response_model=Outcome)
def auto_outcome(case_id: str):
    try:
        return record_auto_outcome(case_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/demo/run")
def demo_run():
    seed_data()
    cases = list_cases()
    results = []
    min_interval = float(os.getenv("LLM_MIN_INTERVAL", "5"))
    for idx, case in enumerate(cases):
        case_id = case["case_id"]
        try:
            trace, cache_hit = decide_case_with_meta(case_id)
            outcome = record_auto_outcome(case_id)
            results.append(
                {
                    "case_id": case_id,
                    "decision": trace.decision,
                    "confidence": trace.confidence,
                    "correct": score_decision(trace.decision, outcome.actual),
                    "risk_tier": trace.risk_tier,
                    "audit_verdict": trace.self_audit.audit_verdict
                    if trace.self_audit
                    else None,
                }
            )
            if not cache_hit and idx < len(cases) - 1 and min_interval > 0:
                time.sleep(min_interval)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except Exception as exc:
            return JSONResponse(
                status_code=200,
                content={
                    "results": results,
                    "partial": True,
                    "stopped_at": case_id,
                    "message": str(exc),
                },
            )
    return results


@app.post("/demo/reset")
def demo_reset():
    return seed_data()


@app.post("/demo/tamper/{trace_id}")
def demo_tamper(trace_id: str):
    """Demo-only: alter a trace's stored decision without recomputing its hash."""
    res = tamper_trace_decision(trace_id)
    if not res:
        raise HTTPException(status_code=404, detail="Trace not found")
    return res


@app.post("/demo/repair")
def demo_repair():
    """Demo-only: restore tampered trace decisions to their original values."""
    return repair_tampered_traces()
