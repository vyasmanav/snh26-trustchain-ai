import hashlib
import json
from typing import Any

from db import list_traces

GENESIS_HASH = "0" * 64


def compute_evidence_merkle_root(evidence: list[dict[str, Any]]) -> str:
    """Compute a binary SHA-256 Merkle root over canonicalized evidence records."""
    if not evidence:
        return hashlib.sha256(b"EMPTY_EVIDENCE").hexdigest()

    leaves = [
        hashlib.sha256(
            json.dumps(
                {
                    "id": ev["id"],
                    "type": ev["type"],
                    "source": ev["source"],
                    "source_reliability": ev.get("raw_reliability", ev.get("source_reliability")),
                    "timestamp": ev["timestamp"],
                    "content": ev["content"],
                    "claims": ev.get("claims", []),
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        for ev in sorted(evidence, key=lambda item: item["id"])
    ]

    level = leaves
    while len(level) > 1:
        next_level: list[str] = []
        for idx in range(0, len(level), 2):
            left = level[idx]
            right = level[idx + 1] if idx + 1 < len(level) else left
            combined = hashlib.sha256((left + right).encode("utf-8")).hexdigest()
            next_level.append(combined)
        level = next_level
    return level[0]


def trace_body(trace: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = {
        "trace_id": trace["trace_id"],
        "decision": trace["decision"],
        "confidence": trace["confidence"],
        "evidence_used": trace["evidence_used"],
        "reasoning_steps": trace["reasoning_steps"],
        "conflicts": trace["conflicts"],
        "missing_info": trace["missing_info"],
        "policy_checks": trace["policy_checks"],
    }
    if trace.get("llm_model") is not None:
        body["llm_model"] = trace["llm_model"]

    # Include extended self-audit fields only when populated so legacy traces remain hash-compatible.
    optional_audit_fields = (
        "initial_decision",
        "predicted_outcome",
        "default_probability",
        "risk_tier",
        "confidence_breakdown",
        "self_audit",
        "provenance",
        "evidence_merkle_root",
        "created_at",
    )
    for key in optional_audit_fields:
        val = trace.get(key)
        if val is not None and val != []:
            body[key] = val

    return body


def compute_trace_hash(body: dict[str, Any], prev_hash: str) -> str:
    payload = json.dumps(body, sort_keys=True, separators=(",", ":")) + prev_hash
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def verify_chain() -> dict[str, Any]:
    traces = list_traces()
    expected_prev = GENESIS_HASH
    for t in traces:
        if t["prev_hash"] != expected_prev:
            return {
                "valid": False,
                "count": len(traces),
                "broken_at": t["trace_id"],
                "broken_reason": "Previous hash link mismatch",
                "expected_hash": expected_prev,
                "actual_hash": t["prev_hash"],
            }
        expected_hash = compute_trace_hash(trace_body(t), expected_prev)
        if t["hash"] != expected_hash:
            return {
                "valid": False,
                "count": len(traces),
                "broken_at": t["trace_id"],
                "broken_reason": "Payload SHA-256 digest mismatch (record altered)",
                "expected_hash": expected_hash,
                "actual_hash": t["hash"],
            }
        expected_prev = t["hash"]
    return {
        "valid": True,
        "count": len(traces),
        "broken_at": None,
        "broken_reason": None,
        "expected_hash": None,
        "actual_hash": None,
    }
