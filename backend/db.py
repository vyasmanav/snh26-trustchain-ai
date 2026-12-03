import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

DB_PATH = Path(__file__).resolve().parent / "trustchain.db"


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS cases (
                case_id TEXT PRIMARY KEY,
                applicant_name TEXT NOT NULL,
                loan_amount REAL NOT NULL,
                is_custom INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS seed_outcomes (
                case_id TEXT PRIMARY KEY,
                actual TEXT NOT NULL,
                FOREIGN KEY (case_id) REFERENCES cases(case_id)
            );

            CREATE TABLE IF NOT EXISTS evidence (
                id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                type TEXT NOT NULL,
                source TEXT NOT NULL,
                source_reliability REAL NOT NULL,
                timestamp TEXT NOT NULL,
                content TEXT NOT NULL,
                claims TEXT NOT NULL,
                FOREIGN KEY (case_id) REFERENCES cases(case_id)
            );

            CREATE TABLE IF NOT EXISTS traces (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                trace_id TEXT UNIQUE NOT NULL,
                prev_hash TEXT NOT NULL,
                decision TEXT NOT NULL,
                initial_decision TEXT,
                confidence REAL NOT NULL,
                predicted_outcome TEXT,
                default_probability REAL,
                risk_tier TEXT,
                evidence_used TEXT NOT NULL,
                reasoning_steps TEXT NOT NULL,
                conflicts TEXT NOT NULL,
                missing_info TEXT NOT NULL,
                policy_checks TEXT NOT NULL,
                confidence_breakdown TEXT,
                self_audit TEXT,
                provenance TEXT,
                evidence_merkle_root TEXT,
                hash TEXT NOT NULL,
                llm_model TEXT,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS outcomes (
                trace_id TEXT PRIMARY KEY,
                actual TEXT NOT NULL,
                error_attribution TEXT NOT NULL,
                FOREIGN KEY (trace_id) REFERENCES traces(trace_id)
            );

            CREATE TABLE IF NOT EXISTS source_reliability (
                source TEXT PRIMARY KEY,
                reliability REAL NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS source_reliability_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                reliability REAL NOT NULL,
                delta REAL NOT NULL,
                reason TEXT NOT NULL,
                trace_id TEXT,
                timestamp TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS case_traces (
                trace_id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                FOREIGN KEY (trace_id) REFERENCES traces(trace_id),
                FOREIGN KEY (case_id) REFERENCES cases(case_id)
            );

            CREATE TABLE IF NOT EXISTS calibration (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                factor REAL NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS demo_tamper_backup (
                trace_id TEXT PRIMARY KEY,
                original_decision TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS llm_cache (
                cache_key TEXT PRIMARY KEY,
                response_json TEXT NOT NULL,
                model TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS calibration_bins (
                bin_key TEXT PRIMARY KEY,
                min_conf REAL NOT NULL,
                max_conf REAL NOT NULL,
                sample_count INTEGER NOT NULL,
                multiplier REAL NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS courtroom_transcripts (
                trace_id TEXT PRIMARY KEY,
                transcript_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS recall_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trigger_trace_id TEXT,
                flagged_sources TEXT NOT NULL,
                affected_count INTEGER NOT NULL,
                critical_count INTEGER NOT NULL,
                recalled_trace_ids TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            INSERT OR IGNORE INTO calibration (id, factor, updated_at)
            VALUES (1, 1.0, datetime('now'));
            """
        )

        # Safe incremental schema migrations for existing SQLite databases.
        migrations = [
            ("cases", "is_custom", "INTEGER DEFAULT 0"),
            ("traces", "initial_decision", "TEXT"),
            ("traces", "predicted_outcome", "TEXT"),
            ("traces", "default_probability", "REAL"),
            ("traces", "risk_tier", "TEXT"),
            ("traces", "confidence_breakdown", "TEXT"),
            ("traces", "self_audit", "TEXT"),
            ("traces", "provenance", "TEXT"),
            ("traces", "evidence_merkle_root", "TEXT"),
            ("traces", "llm_model", "TEXT"),
            ("traces", "created_at", "TEXT"),
        ]
        for table, column, col_type in migrations:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
            except sqlite3.OperationalError:
                pass


def _json_or_none(val: Optional[str]):
    if val is None:
        return None
    return json.loads(val)


def _row_to_trace(row: sqlite3.Row) -> dict:
    keys = set(row.keys())
    return {
        "trace_id": row["trace_id"],
        "prev_hash": row["prev_hash"],
        "decision": row["decision"],
        "initial_decision": row["initial_decision"] if "initial_decision" in keys else None,
        "confidence": row["confidence"],
        "predicted_outcome": row["predicted_outcome"] if "predicted_outcome" in keys else None,
        "default_probability": row["default_probability"] if "default_probability" in keys else None,
        "risk_tier": row["risk_tier"] if "risk_tier" in keys else None,
        "evidence_used": json.loads(row["evidence_used"]),
        "reasoning_steps": json.loads(row["reasoning_steps"]),
        "conflicts": json.loads(row["conflicts"]),
        "missing_info": json.loads(row["missing_info"]),
        "policy_checks": json.loads(row["policy_checks"]),
        "confidence_breakdown": _json_or_none(row["confidence_breakdown"])
        if "confidence_breakdown" in keys
        else None,
        "self_audit": _json_or_none(row["self_audit"]) if "self_audit" in keys else None,
        "provenance": json.loads(row["provenance"])
        if "provenance" in keys and row["provenance"]
        else [],
        "evidence_merkle_root": row["evidence_merkle_root"]
        if "evidence_merkle_root" in keys
        else None,
        "hash": row["hash"],
        "llm_model": row["llm_model"] if "llm_model" in keys else None,
        "created_at": row["created_at"] if "created_at" in keys else None,
    }


def list_traces() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM traces ORDER BY seq ASC").fetchall()
    return [_row_to_trace(r) for r in rows]


def get_trace(trace_id: str) -> Optional[dict]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM traces WHERE trace_id = ?", (trace_id,)
        ).fetchone()
    return _row_to_trace(row) if row else None


def get_all_source_reliabilities() -> dict[str, float]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT source, reliability FROM source_reliability ORDER BY source ASC"
        ).fetchall()
    return {r["source"]: float(r["reliability"]) for r in rows}


def _row_to_evidence(
    row: sqlite3.Row,
    learned_map: Optional[dict[str, float]] = None,
) -> dict:
    raw_rel = float(row["source_reliability"])
    learned_rel = (
        learned_map.get(row["source"], raw_rel) if learned_map is not None else raw_rel
    )
    return {
        "id": row["id"],
        "type": row["type"],
        "source": row["source"],
        "source_reliability": raw_rel,
        "raw_reliability": raw_rel,
        "learned_reliability": round(float(learned_rel), 4),
        "timestamp": row["timestamp"],
        "content": row["content"],
        "claims": json.loads(row["claims"]),
    }


def list_cases() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT
                c.case_id,
                c.applicant_name,
                c.loan_amount,
                COALESCE(c.is_custom, 0) AS is_custom,
                (
                    SELECT t.trace_id
                    FROM traces t
                    JOIN case_traces ct ON ct.trace_id = t.trace_id
                    WHERE ct.case_id = c.case_id
                    ORDER BY t.seq DESC
                    LIMIT 1
                ) AS latest_trace_id,
                (
                    SELECT t.decision
                    FROM traces t
                    JOIN case_traces ct ON ct.trace_id = t.trace_id
                    WHERE ct.case_id = c.case_id
                    ORDER BY t.seq DESC
                    LIMIT 1
                ) AS latest_decision,
                (
                    SELECT t.confidence
                    FROM traces t
                    JOIN case_traces ct ON ct.trace_id = t.trace_id
                    WHERE ct.case_id = c.case_id
                    ORDER BY t.seq DESC
                    LIMIT 1
                ) AS latest_confidence,
                (
                    SELECT t.risk_tier
                    FROM traces t
                    JOIN case_traces ct ON ct.trace_id = t.trace_id
                    WHERE ct.case_id = c.case_id
                    ORDER BY t.seq DESC
                    LIMIT 1
                ) AS latest_risk_tier,
                (
                    SELECT t.self_audit
                    FROM traces t
                    JOIN case_traces ct ON ct.trace_id = t.trace_id
                    WHERE ct.case_id = c.case_id
                    ORDER BY t.seq DESC
                    LIMIT 1
                ) AS latest_self_audit,
                (
                    SELECT o.actual
                    FROM outcomes o
                    JOIN case_traces ct ON ct.trace_id = o.trace_id
                    JOIN traces t ON t.trace_id = ct.trace_id
                    WHERE ct.case_id = c.case_id
                    ORDER BY t.seq DESC
                    LIMIT 1
                ) AS latest_outcome
            FROM cases c
            ORDER BY c.case_id ASC
            """
        ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        audit_raw = item.pop("latest_self_audit", None)
        audit = json.loads(audit_raw) if audit_raw else None
        item["latest_audit_verdict"] = audit.get("audit_verdict") if audit else None
        item["is_custom"] = bool(item.get("is_custom", 0))
        result.append(item)
    return result


def get_case_id_for_trace(trace_id: str) -> Optional[str]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT case_id FROM case_traces WHERE trace_id = ?", (trace_id,)
        ).fetchone()
    return row["case_id"] if row else None


def get_case_with_evidence(case_id: str) -> Optional[dict]:
    with get_conn() as conn:
        case_row = conn.execute(
            "SELECT * FROM cases WHERE case_id = ?", (case_id,)
        ).fetchone()
        if not case_row:
            return None
        ev_rows = conn.execute(
            "SELECT * FROM evidence WHERE case_id = ? ORDER BY id ASC", (case_id,)
        ).fetchall()
    learned_map = get_all_source_reliabilities()
    case = dict(case_row)
    case["evidence"] = [_row_to_evidence(r, learned_map) for r in ev_rows]
    return case


def get_case_evidence(case_id: str) -> list[dict]:
    case = get_case_with_evidence(case_id)
    return case["evidence"] if case else []


def create_custom_case(
    case_id: str,
    applicant_name: str,
    loan_amount: float,
    evidence_items: list[dict],
) -> dict:
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT 1 FROM cases WHERE case_id = ?", (case_id,)
        ).fetchone()
        if existing:
            raise ValueError(f"Case ID already exists: {case_id}")

        conn.execute(
            "INSERT INTO cases (case_id, applicant_name, loan_amount, is_custom) VALUES (?, ?, ?, 1)",
            (case_id, applicant_name, loan_amount),
        )
        for ev in evidence_items:
            conn.execute(
                """
                INSERT INTO evidence (id, case_id, type, source, source_reliability, timestamp, content, claims)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev["id"],
                    case_id,
                    ev["type"],
                    ev["source"],
                    ev["source_reliability"],
                    ev["timestamp"],
                    ev["content"],
                    json.dumps(ev["claims"]),
                ),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO source_reliability (source, reliability, updated_at)
                VALUES (?, ?, datetime('now'))
                """,
                (ev["source"], ev["source_reliability"]),
            )
    created = get_case_with_evidence(case_id)
    assert created is not None
    return created


def get_calibration_factor() -> float:
    with get_conn() as conn:
        row = conn.execute("SELECT factor FROM calibration WHERE id = 1").fetchone()
    return float(row["factor"]) if row else 1.0


def get_last_trace_hash() -> Optional[str]:
    with get_conn() as conn:
        row = conn.execute("SELECT hash FROM traces ORDER BY seq DESC LIMIT 1").fetchone()
    return row["hash"] if row else None


def save_trace(trace: dict, case_id: Optional[str] = None) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO traces (
                trace_id, prev_hash, decision, initial_decision, confidence,
                predicted_outcome, default_probability, risk_tier,
                evidence_used, reasoning_steps, conflicts,
                missing_info, policy_checks, confidence_breakdown,
                self_audit, provenance, evidence_merkle_root,
                hash, llm_model, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trace["trace_id"],
                trace["prev_hash"],
                trace["decision"],
                trace.get("initial_decision"),
                trace["confidence"],
                trace.get("predicted_outcome"),
                trace.get("default_probability"),
                trace.get("risk_tier"),
                json.dumps(trace["evidence_used"]),
                json.dumps(trace["reasoning_steps"]),
                json.dumps(trace["conflicts"]),
                json.dumps(trace["missing_info"]),
                json.dumps(trace["policy_checks"]),
                json.dumps(trace["confidence_breakdown"])
                if trace.get("confidence_breakdown") is not None
                else None,
                json.dumps(trace["self_audit"])
                if trace.get("self_audit") is not None
                else None,
                json.dumps(trace.get("provenance", [])),
                trace.get("evidence_merkle_root"),
                trace["hash"],
                trace.get("llm_model"),
                trace.get("created_at"),
            ),
        )
        if case_id is not None:
            conn.execute(
                "INSERT INTO case_traces (trace_id, case_id) VALUES (?, ?)",
                (trace["trace_id"], case_id),
            )


def get_latest_trace_id_for_case(case_id: str) -> Optional[str]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT t.trace_id
            FROM traces t
            JOIN case_traces ct ON ct.trace_id = t.trace_id
            WHERE ct.case_id = ?
            ORDER BY t.seq DESC
            LIMIT 1
            """,
            (case_id,),
        ).fetchone()
    return row["trace_id"] if row else None


def get_seed_outcome(case_id: str) -> Optional[str]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT actual FROM seed_outcomes WHERE case_id = ?", (case_id,)
        ).fetchone()
    return row["actual"] if row else None


def get_evidence_by_ids(evidence_ids: list[str]) -> list[dict]:
    if not evidence_ids:
        return []
    placeholders = ",".join("?" for _ in evidence_ids)
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT * FROM evidence WHERE id IN ({placeholders})",
            tuple(evidence_ids),
        ).fetchall()
    learned_map = get_all_source_reliabilities()
    return [_row_to_evidence(r, learned_map) for r in rows]


def get_source_reliability(source: str) -> Optional[float]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT reliability FROM source_reliability WHERE source = ?", (source,)
        ).fetchone()
    return float(row["reliability"]) if row else None


def update_source_reliability(
    source: str,
    new_rel: float,
    delta: float,
    reason: str,
    trace_id: Optional[str],
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO source_reliability (source, reliability, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(source) DO UPDATE SET
                reliability = excluded.reliability,
                updated_at = excluded.updated_at
            """,
            (source, new_rel),
        )
        conn.execute(
            """
            INSERT INTO source_reliability_history (source, reliability, delta, reason, trace_id, timestamp)
            VALUES (?, ?, ?, ?, ?, datetime('now'))
            """,
            (source, new_rel, delta, reason, trace_id),
        )


def get_reliability_history() -> dict[str, list[dict]]:
    with get_conn() as conn:
        sources = conn.execute(
            "SELECT source FROM source_reliability ORDER BY source ASC"
        ).fetchall()
        rows = conn.execute(
            "SELECT source, reliability, delta, reason, trace_id, timestamp FROM source_reliability_history ORDER BY id ASC"
        ).fetchall()
    history: dict[str, list[dict]] = {r["source"]: [] for r in sources}
    for r in rows:
        history.setdefault(r["source"], []).append(
            {
                "reliability": r["reliability"],
                "delta": r["delta"],
                "reason": r["reason"],
                "trace_id": r["trace_id"],
                "timestamp": r["timestamp"],
            }
        )
    return history


def get_learning_events() -> list[dict]:
    """Return reliability change events newest first as [{timestamp, trace_id, source, old, new, reason}]."""
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT timestamp, trace_id, source, reliability, delta, reason
            FROM source_reliability_history
            WHERE trace_id IS NOT NULL AND delta != 0
            ORDER BY id DESC
            """
        ).fetchall()
    return [
        {
            "timestamp": r["timestamp"],
            "trace_id": r["trace_id"],
            "source": r["source"],
            "old": round(float(r["reliability"]) - float(r["delta"]), 4),
            "new": round(float(r["reliability"]), 4),
            "reason": r["reason"],
        }
        for r in rows
    ]


def get_outcome(trace_id: str) -> Optional[dict]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT trace_id, actual, error_attribution FROM outcomes WHERE trace_id = ?",
            (trace_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "trace_id": row["trace_id"],
        "actual": row["actual"],
        "error_attribution": json.loads(row["error_attribution"]),
    }


def save_outcome(trace_id: str, actual: str, error_attribution: list[str]) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO outcomes (trace_id, actual, error_attribution) VALUES (?, ?, ?)",
            (trace_id, actual, json.dumps(error_attribution)),
        )


def list_outcomes_with_traces() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT
                o.trace_id,
                o.actual,
                o.error_attribution,
                t.decision,
                t.confidence,
                t.evidence_used,
                t.conflicts,
                t.policy_checks,
                t.self_audit,
                ct.case_id
            FROM outcomes o
            JOIN traces t ON t.trace_id = o.trace_id
            LEFT JOIN case_traces ct ON ct.trace_id = t.trace_id
            ORDER BY t.seq ASC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def update_calibration_factor(factor: float) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE calibration SET factor = ?, updated_at = datetime('now') WHERE id = 1",
            (factor,),
        )


def tamper_trace_decision(trace_id: str) -> Optional[dict]:
    """Demo-only: alter a trace's stored decision without recomputing its hash."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT trace_id, decision FROM traces WHERE trace_id = ?", (trace_id,)
        ).fetchone()
        if not row:
            return None
        current = row["decision"]
        tampered = "REJECT" if current == "APPROVE" else "APPROVE"
        conn.execute(
            "INSERT OR IGNORE INTO demo_tamper_backup (trace_id, original_decision) VALUES (?, ?)",
            (trace_id, current),
        )
        conn.execute(
            "UPDATE traces SET decision = ? WHERE trace_id = ?",
            (tampered, trace_id),
        )
    return {"trace_id": trace_id, "original_decision": current, "tampered_decision": tampered}


def repair_tampered_traces() -> dict:
    """Demo-only: restore any tampered trace decisions from backup."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT trace_id, original_decision FROM demo_tamper_backup"
        ).fetchall()
        for r in rows:
            conn.execute(
                "UPDATE traces SET decision = ? WHERE trace_id = ?",
                (r["original_decision"], r["trace_id"]),
            )
        conn.execute("DELETE FROM demo_tamper_backup")
    return {"repaired": len(rows)}


def get_llm_cache(cache_key: str) -> Optional[tuple[dict, str]]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT response_json, model FROM llm_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
    if not row:
        return None
    return json.loads(row["response_json"]), row["model"]


def set_llm_cache(cache_key: str, response: dict, model: str) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO llm_cache (cache_key, response_json, model, created_at)
            VALUES (?, ?, ?, datetime('now'))
            """,
            (cache_key, json.dumps(response), model),
        )


def save_calibration_bins(bins: list[dict]) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM calibration_bins")
        for b in bins:
            conn.execute(
                """
                INSERT INTO calibration_bins (bin_key, min_conf, max_conf, sample_count, multiplier, updated_at)
                VALUES (?, ?, ?, ?, ?, datetime('now'))
                """,
                (b["bin_key"], b["min_conf"], b["max_conf"], b["sample_count"], b["multiplier"]),
            )


def get_calibration_bins() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT bin_key, min_conf, max_conf, sample_count, multiplier FROM calibration_bins ORDER BY min_conf ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_effective_calibration_multiplier(raw_score: float) -> float:
    """Return smoothed per-bucket multiplier when available, falling back to global calibration."""
    global_factor = get_calibration_factor()
    bins = get_calibration_bins()
    for b in bins:
        if b["min_conf"] <= raw_score < b["max_conf"]:
            n = int(b["sample_count"])
            if n <= 0:
                return global_factor
            # Smooth small-sample bin estimates toward global factor using Laplace weight k=3.
            weight = n / (n + 3.0)
            return round(weight * float(b["multiplier"]) + (1.0 - weight) * global_factor, 4)
    return global_factor


def save_courtroom_transcript(trace_id: str, payload: dict) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO courtroom_transcripts (trace_id, transcript_json, created_at)
            VALUES (?, ?, datetime('now'))
            """,
            (trace_id, json.dumps(payload)),
        )


def get_courtroom_transcript(trace_id: str) -> Optional[dict]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT transcript_json FROM courtroom_transcripts WHERE trace_id = ?",
            (trace_id,),
        ).fetchone()
    return json.loads(row["transcript_json"]) if row else None


def save_recall_alert(
    trigger_trace_id: Optional[str],
    flagged_sources: list[str],
    affected_count: int,
    critical_count: int,
    recalled_trace_ids: list[str],
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO recall_alerts (
                trigger_trace_id, flagged_sources, affected_count, critical_count, recalled_trace_ids, created_at
            )
            VALUES (?, ?, ?, ?, ?, datetime('now'))
            """,
            (
                trigger_trace_id,
                json.dumps(flagged_sources),
                affected_count,
                critical_count,
                json.dumps(recalled_trace_ids),
            ),
        )


def get_latest_recall_alert() -> Optional[dict]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT trigger_trace_id, flagged_sources, affected_count, critical_count, recalled_trace_ids, created_at
            FROM recall_alerts
            ORDER BY id DESC
            LIMIT 1
            """
        ).fetchone()
    if not row:
        return None
    return {
        "trigger_trace_id": row["trigger_trace_id"],
        "flagged_sources": json.loads(row["flagged_sources"]),
        "affected_count": row["affected_count"],
        "critical_count": row["critical_count"],
        "recalled_trace_ids": json.loads(row["recalled_trace_ids"]),
        "created_at": row["created_at"],
    }
