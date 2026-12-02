import hashlib
import json
from typing import Any

from db import list_traces

GENESIS_HASH = "0" * 64


def trace_body(trace: dict[str, Any]) -> dict[str, Any]:
    return {
        "trace_id": trace["trace_id"],
        "decision": trace["decision"],
        "confidence": trace["confidence"],
        "evidence_used": trace["evidence_used"],
        "reasoning_steps": trace["reasoning_steps"],
        "conflicts": trace["conflicts"],
        "missing_info": trace["missing_info"],
        "policy_checks": trace["policy_checks"],
    }


def compute_trace_hash(body: dict[str, Any], prev_hash: str) -> str:
    payload = json.dumps(body, sort_keys=True, separators=(",", ":")) + prev_hash
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def verify_chain() -> dict[str, Any]:
    traces = list_traces()
    expected_prev = GENESIS_HASH
    for t in traces:
        if t["prev_hash"] != expected_prev:
            return {"valid": False, "count": len(traces), "broken_at": t["trace_id"]}
        expected_hash = compute_trace_hash(trace_body(t), expected_prev)
        if t["hash"] != expected_hash:
            return {"valid": False, "count": len(traces), "broken_at": t["trace_id"]}
        expected_prev = t["hash"]
    return {"valid": True, "count": len(traces), "broken_at": None}
