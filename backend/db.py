import json
import sqlite3
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).resolve().parent / "trustchain.db"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS cases (
                case_id TEXT PRIMARY KEY,
                applicant_name TEXT NOT NULL,
                loan_amount REAL NOT NULL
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
                confidence REAL NOT NULL,
                evidence_used TEXT NOT NULL,
                reasoning_steps TEXT NOT NULL,
                conflicts TEXT NOT NULL,
                missing_info TEXT NOT NULL,
                policy_checks TEXT NOT NULL,
                hash TEXT NOT NULL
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

            INSERT OR IGNORE INTO calibration (id, factor, updated_at)
            VALUES (1, 1.0, datetime('now'));
            """
        )


def _row_to_trace(row: sqlite3.Row) -> dict:
    return {
        "trace_id": row["trace_id"],
        "prev_hash": row["prev_hash"],
        "decision": row["decision"],
        "confidence": row["confidence"],
        "evidence_used": json.loads(row["evidence_used"]),
        "reasoning_steps": json.loads(row["reasoning_steps"]),
        "conflicts": json.loads(row["conflicts"]),
        "missing_info": json.loads(row["missing_info"]),
        "policy_checks": json.loads(row["policy_checks"]),
        "hash": row["hash"],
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


def _row_to_evidence(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "type": row["type"],
        "source": row["source"],
        "source_reliability": row["source_reliability"],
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
                ) AS latest_confidence
            FROM cases c
            ORDER BY c.case_id ASC
            """
        ).fetchall()
    return [dict(r) for r in rows]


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
    case = dict(case_row)
    case["evidence"] = [_row_to_evidence(r) for r in ev_rows]
    return case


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
                trace_id, prev_hash, decision, confidence,
                evidence_used, reasoning_steps, conflicts,
                missing_info, policy_checks, hash
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trace["trace_id"],
                trace["prev_hash"],
                trace["decision"],
                trace["confidence"],
                json.dumps(trace["evidence_used"]),
                json.dumps(trace["reasoning_steps"]),
                json.dumps(trace["conflicts"]),
                json.dumps(trace["missing_info"]),
                json.dumps(trace["policy_checks"]),
                trace["hash"],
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
    return [_row_to_evidence(r) for r in rows]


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
            SELECT o.trace_id, o.actual, t.decision, t.confidence
            FROM outcomes o
            JOIN traces t ON t.trace_id = o.trace_id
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
