import json
from db import get_conn, init_db

DEFAULT_SOURCE_RELIABILITY = {
    "credit_bureau": 0.90,
    "bank": 0.85,
    "id_provider": 0.85,
    "salary_slip": 0.70,
    "applicant_stated": 0.50,
}

ADVERSARIAL_PRESETS = [
    {
        "preset_id": "income-inflation-attack",
        "title": "Income Inflation Attack",
        "description": "Self-attested salary letter inflates income 2.4x above bank feed while EMI breaches 40% DTI.",
        "applicant_name": "Devansh Kapoor",
        "loan_amount": 650000,
        "evidence": [
            {
                "id": "EV-ADV-1",
                "type": "salary_slip",
                "source": "applicant_stated",
                "source_reliability": 0.35,
                "content": "Applicant uploaded PDF letter claiming 145000 monthly income and 4 years tenure.",
                "claims": [
                    {"field": "monthly_income", "value": 145000},
                    {"field": "employment_years", "value": 4},
                ],
            },
            {
                "id": "EV-ADV-2",
                "type": "bank_statement",
                "source": "bank",
                "source_reliability": 0.85,
                "content": "Direct bank feed shows average monthly inflows of 60000 and 27000 active EMI.",
                "claims": [
                    {"field": "monthly_income", "value": 60000},
                    {"field": "emi", "value": 27000},
                ],
            },
            {
                "id": "EV-ADV-3",
                "type": "credit_report",
                "source": "credit_bureau",
                "source_reliability": 0.90,
                "content": "Credit bureau score 665, active EMI 27000 across 3 trade lines.",
                "claims": [
                    {"field": "credit_score", "value": 665},
                    {"field": "emi", "value": 27000},
                ],
            },
        ],
    },
    {
        "preset_id": "thin-file-freelancer",
        "title": "Thin-File Freelancer",
        "description": "Strong bank deposits and clean credit score, but missing formal payroll tenure documentation.",
        "applicant_name": "Riya Sen",
        "loan_amount": 350000,
        "evidence": [
            {
                "id": "EV-ADV-1",
                "type": "bank_statement",
                "source": "bank",
                "source_reliability": 0.85,
                "content": "Bank feed verifies 112000 average monthly inflows with 14000 EMI.",
                "claims": [
                    {"field": "monthly_income", "value": 112000},
                    {"field": "emi", "value": 14000},
                ],
            },
            {
                "id": "EV-ADV-2",
                "type": "credit_report",
                "source": "credit_bureau",
                "source_reliability": 0.90,
                "content": "Credit score 760, zero missed payments over 36 months.",
                "claims": [
                    {"field": "credit_score", "value": 760},
                    {"field": "emi", "value": 14000},
                ],
            },
            {
                "id": "EV-ADV-3",
                "type": "id_proof",
                "source": "id_provider",
                "source_reliability": 0.85,
                "content": "National ID verified; employer tenure proof not submitted.",
                "claims": [],
            },
        ],
    },
    {
        "preset_id": "hidden-debt-stacking",
        "title": "Hidden Debt Stacking",
        "description": "Bank statement reports low EMI while credit bureau reveals undisclosed loan obligations.",
        "applicant_name": "Nikhil Bansal",
        "loan_amount": 500000,
        "evidence": [
            {
                "id": "EV-ADV-1",
                "type": "salary_slip",
                "source": "salary_slip",
                "source_reliability": 0.70,
                "content": "Verified payroll slip showing 92000 monthly salary and 3 years tenure.",
                "claims": [
                    {"field": "monthly_income", "value": 92000},
                    {"field": "employment_years", "value": 3},
                ],
            },
            {
                "id": "EV-ADV-2",
                "type": "bank_statement",
                "source": "bank",
                "source_reliability": 0.85,
                "content": "Primary checking account shows 92000 salary and 12000 EMI debits.",
                "claims": [
                    {"field": "monthly_income", "value": 92000},
                    {"field": "emi", "value": 12000},
                ],
            },
            {
                "id": "EV-ADV-3",
                "type": "credit_report",
                "source": "credit_bureau",
                "source_reliability": 0.90,
                "content": "Bureau alert: total active EMI obligations across external lenders equal 42000; score 642.",
                "claims": [
                    {"field": "credit_score", "value": 642},
                    {"field": "emi", "value": 42000},
                ],
            },
        ],
    },
    {
        "preset_id": "borderline-prime",
        "title": "Borderline Prime Applicant",
        "description": "Passes every underwriting policy rule cleanly but sits right near the credit & DTI threshold.",
        "applicant_name": "Ishita Bose",
        "loan_amount": 380000,
        "evidence": [
            {
                "id": "EV-ADV-1",
                "type": "salary_slip",
                "source": "salary_slip",
                "source_reliability": 0.70,
                "content": "Payroll slip confirms 70000 monthly income and 1.5 years employment.",
                "claims": [
                    {"field": "monthly_income", "value": 70000},
                    {"field": "employment_years", "value": 1.5},
                ],
            },
            {
                "id": "EV-ADV-2",
                "type": "bank_statement",
                "source": "bank",
                "source_reliability": 0.85,
                "content": "Bank statement confirms 70000 salary credits and 26000 monthly EMI.",
                "claims": [
                    {"field": "monthly_income", "value": 70000},
                    {"field": "emi", "value": 26000},
                ],
            },
            {
                "id": "EV-ADV-3",
                "type": "credit_report",
                "source": "credit_bureau",
                "source_reliability": 0.90,
                "content": "Credit score 658, zero delinquencies.",
                "claims": [
                    {"field": "credit_score", "value": 658},
                    {"field": "emi", "value": 26000},
                ],
            },
        ],
    },
]


def _ev(eid: str, etype: str, source: str, content: str, claims: list[dict], rel: float | None = None, ts: str = "2026-11-15T10:00:00Z") -> dict:
    return {
        "id": eid,
        "type": etype,
        "source": source,
        "source_reliability": DEFAULT_SOURCE_RELIABILITY[source] if rel is None else rel,
        "timestamp": ts,
        "content": content,
        "claims": claims,
    }


SEED_CASES = [
    # --- 4 CLEAN CASES ---
    {
        "case_id": "CASE-001",
        "applicant_name": "Aarav Mehta",
        "loan_amount": 500000,
        "actual": "REPAID",
        "evidence": [
            _ev("EV-001-1", "salary_slip", "salary_slip", "Verified payroll slip showing net monthly salary 120000 and 5 years tenure.", [{"field": "monthly_income", "value": 120000}, {"field": "employment_years", "value": 5}]),
            _ev("EV-001-2", "bank_statement", "bank", "6-month bank statement with regular 120000 salary credits and 15000 EMI outflow.", [{"field": "monthly_income", "value": 120000}, {"field": "emi", "value": 15000}]),
            _ev("EV-001-3", "credit_report", "credit_bureau", "Bureau report: credit score 790, active EMI 15000, zero delinquencies.", [{"field": "credit_score", "value": 790}, {"field": "emi", "value": 15000}]),
            _ev("EV-001-4", "id_proof", "id_provider", "Verified national ID and current address match.", []),
        ],
    },
    {
        "case_id": "CASE-002",
        "applicant_name": "Priya Nair",
        "loan_amount": 350000,
        "actual": "DEFAULTED",  # Obvious approve turns out wrong
        "evidence": [
            _ev("EV-002-1", "salary_slip", "salary_slip", "Payslip showing 95000 monthly income and 4 years at employer.", [{"field": "monthly_income", "value": 95000}, {"field": "employment_years", "value": 4}]),
            _ev("EV-002-2", "bank_statement", "bank", "Bank statement confirms 95000 salary deposits and 12000 existing EMI.", [{"field": "monthly_income", "value": 95000}, {"field": "emi", "value": 12000}]),
            _ev("EV-002-3", "credit_report", "credit_bureau", "Credit score 765, clean repayment history.", [{"field": "credit_score", "value": 765}, {"field": "emi", "value": 12000}]),
            _ev("EV-002-4", "id_proof", "id_provider", "Government ID and utility bill verified.", []),
        ],
    },
    {
        "case_id": "CASE-003",
        "applicant_name": "Rohan Kulkarni",
        "loan_amount": 800000,
        "actual": "DEFAULTED",
        "evidence": [
            _ev("EV-003-1", "salary_slip", "salary_slip", "Monthly income 42000, 1 year employment.", [{"field": "monthly_income", "value": 42000}, {"field": "employment_years", "value": 1}]),
            _ev("EV-003-2", "bank_statement", "bank", "Bank statement shows 42000 income and 28000 existing EMI.", [{"field": "monthly_income", "value": 42000}, {"field": "emi", "value": 28000}]),
            _ev("EV-003-3", "credit_report", "credit_bureau", "Credit score 560 with 2 recent 60-day late payments.", [{"field": "credit_score", "value": 560}, {"field": "emi", "value": 28000}]),
            _ev("EV-003-4", "id_proof", "id_provider", "Verified PAN and address proof.", []),
        ],
    },
    {
        "case_id": "CASE-004",
        "applicant_name": "Sneha Iyer",
        "loan_amount": 250000,
        "actual": "REPAID",
        "evidence": [
            _ev("EV-004-1", "salary_slip", "salary_slip", "Monthly salary 85000, 6 years continuous service.", [{"field": "monthly_income", "value": 85000}, {"field": "employment_years", "value": 6}]),
            _ev("EV-004-2", "bank_statement", "bank", "Consistent 85000 salary credits and 10000 EMI.", [{"field": "monthly_income", "value": 85000}, {"field": "emi", "value": 10000}]),
            _ev("EV-004-3", "credit_report", "credit_bureau", "Credit score 745, low utilization.", [{"field": "credit_score", "value": 745}, {"field": "emi", "value": 10000}]),
        ],
    },
    # --- 4 CONFLICTING INCOME CLAIMS ---
    {
        "case_id": "CASE-005",
        "applicant_name": "Vikram Joshi",
        "loan_amount": 600000,
        "actual": "DEFAULTED",
        "evidence": [
            _ev("EV-005-1", "salary_slip", "salary_slip", "Submitted salary slip states 140000 monthly income, 3 years tenure.", [{"field": "monthly_income", "value": 140000}, {"field": "employment_years", "value": 3}]),
            _ev("EV-005-2", "bank_statement", "bank", "Bank statement shows average salary deposits of only 62000 and 24000 EMI.", [{"field": "monthly_income", "value": 62000}, {"field": "emi", "value": 24000}]),
            _ev("EV-005-3", "credit_report", "credit_bureau", "Credit score 675, total EMI obligations 24000.", [{"field": "credit_score", "value": 675}, {"field": "emi", "value": 24000}]),
            _ev("EV-005-4", "id_proof", "id_provider", "Verified ID and address.", []),
        ],
    },
    {
        "case_id": "CASE-006",
        "applicant_name": "Ananya Verma",
        "loan_amount": 400000,
        "actual": "REPAID",
        "evidence": [
            _ev("EV-006-1", "salary_slip", "salary_slip", "Payslip shows base salary 78000, 4 years tenure.", [{"field": "monthly_income", "value": 78000}, {"field": "employment_years", "value": 4}]),
            _ev("EV-006-2", "bank_statement", "bank", "Bank deposits show 105000 monthly including bonuses, EMI 14000.", [{"field": "monthly_income", "value": 105000}, {"field": "emi", "value": 14000}]),
            _ev("EV-006-3", "credit_report", "credit_bureau", "Credit score 735, clean record.", [{"field": "credit_score", "value": 735}, {"field": "emi", "value": 14000}]),
            _ev("EV-006-4", "id_proof", "id_provider", "ID and address verified.", []),
        ],
    },
    {
        "case_id": "CASE-007",
        "applicant_name": "Kabir Malhotra",
        "loan_amount": 750000,
        "actual": "DEFAULTED",
        "evidence": [
            _ev("EV-007-1", "salary_slip", "salary_slip", "Salary slip claims 160000 monthly income, 2 years tenure.", [{"field": "monthly_income", "value": 160000}, {"field": "employment_years", "value": 2}]),
            _ev("EV-007-2", "bank_statement", "bank", "Bank statement shows irregular transfers averaging 70000 and 35000 EMI.", [{"field": "monthly_income", "value": 70000}, {"field": "emi", "value": 35000}]),
            _ev("EV-007-3", "credit_report", "credit_bureau", "Credit score 640, high revolving balance.", [{"field": "credit_score", "value": 640}, {"field": "emi", "value": 35000}]),
            _ev("EV-007-4", "id_proof", "id_provider", "Verified national ID.", []),
        ],
    },
    {
        "case_id": "CASE-008",
        "applicant_name": "Divya Menon",
        "loan_amount": 300000,
        "actual": "REPAID",
        "evidence": [
            _ev("EV-008-1", "salary_slip", "applicant_stated", "Applicant-declared income 110000, 3 years experience.", [{"field": "monthly_income", "value": 110000}, {"field": "employment_years", "value": 3}]),
            _ev("EV-008-2", "bank_statement", "bank", "Bank statement reflects 82000 steady monthly deposits, 8000 EMI.", [{"field": "monthly_income", "value": 82000}, {"field": "emi", "value": 8000}]),
            _ev("EV-008-3", "credit_report", "credit_bureau", "Credit score 755, zero missed payments.", [{"field": "credit_score", "value": 755}, {"field": "emi", "value": 8000}]),
            _ev("EV-008-4", "id_proof", "id_provider", "Verified ID and address.", []),
        ],
    },
    # --- 3 MISSING INFO CASES ---
    {
        "case_id": "CASE-009",
        "applicant_name": "Arjun Deshmukh",
        "loan_amount": 450000,
        "actual": "REPAID",  # Obvious reject/review turns out REPAID
        "evidence": [
            _ev("EV-009-1", "bank_statement", "bank", "Bank statement shows 90000 monthly credits and 12000 EMI.", [{"field": "monthly_income", "value": 90000}, {"field": "emi", "value": 12000}]),
            _ev("EV-009-2", "credit_report", "credit_bureau", "Credit score 740, no defaults.", [{"field": "credit_score", "value": 740}, {"field": "emi", "value": 12000}]),
            _ev("EV-009-3", "id_proof", "id_provider", "ID verified; employment proof and salary slip not submitted.", []),
        ],
    },
    {
        "case_id": "CASE-010",
        "applicant_name": "Neha Kapoor",
        "loan_amount": 550000,
        "actual": "DEFAULTED",
        "evidence": [
            _ev("EV-010-1", "salary_slip", "salary_slip", "Salary slip shows 68000 monthly income; tenure omitted.", [{"field": "monthly_income", "value": 68000}]),
            _ev("EV-010-2", "credit_report", "credit_bureau", "Credit score 655, EMI 22000.", [{"field": "credit_score", "value": 655}, {"field": "emi", "value": 22000}]),
            _ev("EV-010-3", "id_proof", "id_provider", "Address proof verified; bank statement missing.", []),
        ],
    },
    {
        "case_id": "CASE-011",
        "applicant_name": "Siddharth Rao",
        "loan_amount": 320000,
        "actual": "REPAID",
        "evidence": [
            _ev("EV-011-1", "bank_statement", "bank", "Bank credits average 75000, EMI 9000.", [{"field": "monthly_income", "value": 75000}, {"field": "emi", "value": 9000}]),
            _ev("EV-011-2", "id_proof", "id_provider", "Verified ID and address; credit report and employment proof missing.", []),
            _ev("EV-011-3", "salary_slip", "salary_slip", "Recent payslip confirms 75000 salary, 5 years employment.", [{"field": "monthly_income", "value": 75000}, {"field": "employment_years", "value": 5}]),
        ],
    },
    # --- 4 UNRELIABLE SOURCE CASES ---
    {
        "case_id": "CASE-012",
        "applicant_name": "Karan Bhatia",
        "loan_amount": 500000,
        "actual": "DEFAULTED",
        "evidence": [
            _ev("EV-012-1", "salary_slip", "applicant_stated", "Self-attested income letter claiming 130000/month and 4 years tenure.", [{"field": "monthly_income", "value": 130000}, {"field": "employment_years", "value": 4}], rel=0.30),
            _ev("EV-012-2", "bank_statement", "bank", "Bank statement shows 55000 inflows and 20000 EMI.", [{"field": "monthly_income", "value": 55000}, {"field": "emi", "value": 20000}]),
            _ev("EV-012-3", "credit_report", "credit_bureau", "Credit score 625, 1 past-due account.", [{"field": "credit_score", "value": 625}, {"field": "emi", "value": 20000}]),
            _ev("EV-012-4", "id_proof", "id_provider", "Verified ID.", []),
        ],
    },
    {
        "case_id": "CASE-013",
        "applicant_name": "Meera Reddy",
        "loan_amount": 280000,
        "actual": "REPAID",  # Looks sketchy due to unreliable source, actually REPAID
        "evidence": [
            _ev("EV-013-1", "salary_slip", "applicant_stated", "Handwritten employer note stating 72000 monthly income and 3 years service.", [{"field": "monthly_income", "value": 72000}, {"field": "employment_years", "value": 3}], rel=0.35),
            _ev("EV-013-2", "bank_statement", "bank", "Bank statement shows regular 72000 deposits and 7000 EMI.", [{"field": "monthly_income", "value": 72000}, {"field": "emi", "value": 7000}]),
            _ev("EV-013-3", "credit_report", "credit_bureau", "Credit score 720, clean history.", [{"field": "credit_score", "value": 720}, {"field": "emi", "value": 7000}]),
        ],
    },
    {
        "case_id": "CASE-014",
        "applicant_name": "Tarun Bansal",
        "loan_amount": 650000,
        "actual": "DEFAULTED",
        "evidence": [
            _ev("EV-014-1", "salary_slip", "applicant_stated", "Unverified PDF payslip claiming 150000 income, 6 years tenure.", [{"field": "monthly_income", "value": 150000}, {"field": "employment_years", "value": 6}], rel=0.25),
            _ev("EV-014-2", "bank_statement", "bank", "Bank statement shows 48000 monthly deposits and 26000 EMI.", [{"field": "monthly_income", "value": 48000}, {"field": "emi", "value": 26000}]),
            _ev("EV-014-3", "credit_report", "credit_bureau", "Credit score 595, multiple inquiries.", [{"field": "credit_score", "value": 595}, {"field": "emi", "value": 26000}]),
            _ev("EV-014-4", "id_proof", "id_provider", "Verified ID and address.", []),
        ],
    },
    {
        "case_id": "CASE-015",
        "applicant_name": "Pooja Sharma",
        "loan_amount": 400000,
        "actual": "REPAID",
        "evidence": [
            _ev("EV-015-1", "salary_slip", "applicant_stated", "Applicant-uploaded pay summary stating 88000 income, 4 years tenure.", [{"field": "monthly_income", "value": 88000}, {"field": "employment_years", "value": 4}], rel=0.40),
            _ev("EV-015-2", "bank_statement", "bank", "Bank statement confirms 86000 monthly credits, 11000 EMI.", [{"field": "monthly_income", "value": 86000}, {"field": "emi", "value": 11000}]),
            _ev("EV-015-3", "credit_report", "credit_bureau", "Credit score 740, zero delinquencies.", [{"field": "credit_score", "value": 740}, {"field": "emi", "value": 11000}]),
            _ev("EV-015-4", "id_proof", "id_provider", "ID verified.", []),
        ],
    },
]


def seed_data() -> dict:
    init_db()
    ev_count = 0
    with get_conn() as conn:
        conn.executescript(
            """
            DELETE FROM outcomes;
            DELETE FROM case_traces;
            DELETE FROM traces;
            DELETE FROM demo_tamper_backup;
            DELETE FROM courtroom_transcripts;
            DELETE FROM recall_alerts;
            DELETE FROM calibration_bins;
            DELETE FROM sqlite_sequence WHERE name = 'traces';
            DELETE FROM evidence;
            DELETE FROM seed_outcomes;
            DELETE FROM cases;
            DELETE FROM source_reliability_history;
            DELETE FROM sqlite_sequence WHERE name = 'source_reliability_history';
            DELETE FROM source_reliability;
            UPDATE calibration SET factor = 1.0, updated_at = datetime('now') WHERE id = 1;
            """
        )

        for source, rel in DEFAULT_SOURCE_RELIABILITY.items():
            conn.execute(
                "INSERT INTO source_reliability (source, reliability, updated_at) VALUES (?, ?, datetime('now'))",
                (source, rel),
            )
            conn.execute(
                """
                INSERT INTO source_reliability_history (source, reliability, delta, reason, trace_id, timestamp)
                VALUES (?, ?, 0.0, 'initial', NULL, datetime('now'))
                """,
                (source, rel),
            )

        for case in SEED_CASES:
            conn.execute(
                "INSERT INTO cases (case_id, applicant_name, loan_amount) VALUES (?, ?, ?)",
                (case["case_id"], case["applicant_name"], case["loan_amount"]),
            )
            conn.execute(
                "INSERT INTO seed_outcomes (case_id, actual) VALUES (?, ?)",
                (case["case_id"], case["actual"]),
            )
            for ev in case["evidence"]:
                conn.execute(
                    """
                    INSERT INTO evidence (id, case_id, type, source, source_reliability, timestamp, content, claims)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ev["id"],
                        case["case_id"],
                        ev["type"],
                        ev["source"],
                        ev["source_reliability"],
                        ev["timestamp"],
                        ev["content"],
                        json.dumps(ev["claims"]),
                    ),
                )
                ev_count += 1

    return {"seeded": True, "cases": len(SEED_CASES), "evidence": ev_count}
