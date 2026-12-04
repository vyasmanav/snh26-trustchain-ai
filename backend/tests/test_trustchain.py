import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import db  # noqa: E402
import main  # noqa: E402
from audit import build_claim_provenance_matrix, run_self_audit  # noqa: E402
from chain import compute_evidence_merkle_root, verify_chain  # noqa: E402
from engine import (  # noqa: E402
    compute_confidence_breakdown,
    detect_conflicts,
    run_policy_checks,
)
from models import ReasoningStep  # noqa: E402


class TrustChainTestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.orig_db_path = db.DB_PATH
        db.DB_PATH = Path(self.tmpdir.name) / "test_trustchain.db"
        db.init_db()
        # Isolate tests from live Gemini API rate limits by using deterministic fallback when needed.
        self.orig_key = os.environ.get("GEMINI_API_KEY")
        os.environ["GEMINI_API_KEY"] = ""
        os.environ["LLM_CACHE"] = "0"
        self.client = TestClient(main.app)

    def tearDown(self) -> None:
        db.DB_PATH = self.orig_db_path
        if self.orig_key is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = self.orig_key
        os.environ["LLM_CACHE"] = "1"
        self.tmpdir.cleanup()

    def test_conflict_detection_and_severity(self) -> None:
        evidence = [
            {
                "id": "EV-1",
                "source": "applicant_stated",
                "source_reliability": 0.4,
                "claims": [{"field": "monthly_income", "value": 150000}],
            },
            {
                "id": "EV-2",
                "source": "bank",
                "source_reliability": 0.85,
                "claims": [{"field": "monthly_income", "value": 60000}],
            },
        ]
        conflicts = detect_conflicts(evidence)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0].field, "monthly_income")
        self.assertEqual(conflicts[0].severity, "HIGH")

    def test_policy_checks_and_merkle_root(self) -> None:
        evidence = [
            {
                "id": "EV-A",
                "type": "bank_statement",
                "source": "bank",
                "source_reliability": 0.85,
                "learned_reliability": 0.85,
                "timestamp": "2026-12-01T00:00:00Z",
                "content": "Income 100k, EMI 20k",
                "claims": [
                    {"field": "monthly_income", "value": 100000},
                    {"field": "emi", "value": 20000},
                ],
            },
            {
                "id": "EV-B",
                "type": "credit_report",
                "source": "credit_bureau",
                "source_reliability": 0.90,
                "learned_reliability": 0.90,
                "timestamp": "2026-12-01T00:00:00Z",
                "content": "Score 780",
                "claims": [
                    {"field": "credit_score", "value": 780},
                    {"field": "employment_years", "value": 4},
                ],
            },
        ]
        checks = run_policy_checks(evidence, loan_amount=400000)
        self.assertEqual(len(checks), 5)
        self.assertTrue(all(c.passed for c in checks))

        root_1 = compute_evidence_merkle_root(evidence)
        root_2 = compute_evidence_merkle_root(list(reversed(evidence)))
        self.assertEqual(root_1, root_2)
        self.assertEqual(len(root_1), 64)

    def test_self_audit_guardrail_and_reliability_inversion(self) -> None:
        evidence = [
            {
                "id": "EV-LOW",
                "source": "applicant_stated",
                "source_reliability": 0.35,
                "learned_reliability": 0.35,
                "claims": [{"field": "monthly_income", "value": 150000}],
            },
            {
                "id": "EV-HIGH",
                "source": "bank",
                "source_reliability": 0.85,
                "learned_reliability": 0.85,
                "claims": [
                    {"field": "monthly_income", "value": 50000},
                    {"field": "emi", "value": 30000},
                    {"field": "credit_score", "value": 580},
                    {"field": "employment_years", "value": 0.5},
                ],
            },
        ]
        conflicts = detect_conflicts(evidence)
        policies = run_policy_checks(evidence, loan_amount=500000)
        steps = [ReasoningStep(step=1, claim="Income looks high", cites=["EV-LOW"])]
        breakdown = compute_confidence_breakdown(
            evidence=evidence,
            reasoning_steps=steps,
            conflicts=conflicts,
            missing_info=[],
            policy_checks=policies,
            calibration_factor=1.0,
        )
        audit = run_self_audit(
            case={"applicant_name": "Test User"},
            evidence=evidence,
            reasoning_steps=steps,
            conflicts=conflicts,
            policy_checks=policies,
            decision="APPROVE",
            confidence=breakdown.calibrated_score,
            breakdown=breakdown,
        )
        self.assertTrue(audit.guardrail_triggered)
        self.assertEqual(audit.audit_verdict, "FLAGGED_FOR_REVIEW")
        self.assertIn("EV-HIGH", audit.ignored_evidence)
        self.assertTrue(len(audit.reliability_inversions) >= 1)

    def test_end_to_end_custom_case_counterfactual_tamper_and_export(self) -> None:
        presets = self.client.get("/cases/presets").json()
        self.assertGreaterEqual(len(presets), 4)

        preset = presets[0]
        res = self.client.post(
            "/cases",
            json={
                "applicant_name": preset["applicant_name"],
                "loan_amount": preset["loan_amount"],
                "auto_decide": True,
                "evidence": preset["evidence"],
            },
        )
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        trace = payload["trace"]
        self.assertIsNotNone(trace)
        trace_id = trace["trace_id"]

        detail = self.client.get(f"/traces/{trace_id}/detail").json()
        self.assertEqual(detail["trace"]["trace_id"], trace_id)
        self.assertTrue(len(detail["claim_matrix"]) >= 2)

        cf = self.client.post(
            f"/traces/{trace_id}/counterfactual",
            json={
                "resolve_conflicts": True,
                "drop_unreliable_sources": True,
                "monthly_income": 150000,
                "emi": 15000,
                "credit_score": 780,
                "employment_years": 5,
            },
        )
        self.assertEqual(cf.status_code, 200)
        cf_data = cf.json()
        self.assertEqual(cf_data["simulated_decision"], "APPROVE")

        export_res = self.client.get(f"/traces/{trace_id}/export")
        self.assertEqual(export_res.status_code, 200)
        self.assertIn("Technical Audit Brief", export_res.json()["markdown_brief"])

        # Tamper and verify chain catches it, then repair
        self.assertTrue(verify_chain()["valid"])
        tamper = self.client.post(f"/demo/tamper/{trace_id}")
        self.assertEqual(tamper.status_code, 200)
        broken = self.client.get("/verify-chain").json()
        self.assertFalse(broken["valid"])
        self.assertEqual(broken["broken_at"], trace_id)

        repair = self.client.post("/demo/repair")
        self.assertEqual(repair.status_code, 200)
        self.assertTrue(self.client.get("/verify-chain").json()["valid"])

    def test_learning_loop_updates_live_reliability_and_replay(self) -> None:
        self.client.post("/seed")
        decide_res = self.client.post("/decide", json={"case_id": "CASE-001"})
        self.assertEqual(decide_res.status_code, 200)
        trace_id = decide_res.json()["trace_id"]

        out_res = self.client.post(
            "/outcome", json={"trace_id": trace_id, "actual": "REPAID"}
        )
        self.assertEqual(out_res.status_code, 200)

        sources = self.client.get("/sources").json()
        self.assertTrue(any(s["updates"] >= 1 for s in sources))

        metrics = self.client.get("/metrics").json()
        self.assertIn("overall", metrics)
        self.assertIn("ece", metrics["overall"])

        replay = self.client.get("/learning/replay").json()
        self.assertEqual(replay["count"], 1)

        matrix = build_claim_provenance_matrix(
            db.get_case_with_evidence("CASE-005")["evidence"],
            [],
        )
        self.assertTrue(len(matrix) >= 3)

    def test_extract_claims_policy_profiles_and_overruled_source_learning(self) -> None:
        ext = self.client.post(
            "/cases/extract-claims",
            json={
                "text": "Bank statement shows monthly income Rs 95,000, EMI 14k, CIBIL score 760, 4 years tenure."
            },
        )
        self.assertEqual(ext.status_code, 200)
        fields = {c["field"]: c["value"] for c in ext.json()["claims"]}
        self.assertEqual(fields["monthly_income"], 95000)
        self.assertEqual(fields["emi"], 14000)
        self.assertEqual(fields["credit_score"], 760)
        self.assertEqual(fields["employment_years"], 4)

        self.client.post("/seed")
        # CASE-012 has conflicting applicant_stated (0.30) vs bank (0.85) and actual=DEFAULTED
        dec_cons = self.client.post(
            "/decide",
            json={"case_id": "CASE-012", "policy_profile": "conservative"},
        )
        self.assertEqual(dec_cons.status_code, 200)
        trace_id = dec_cons.json()["trace_id"]
        self.assertTrue(
            any("35%" in p["rule"] for p in dec_cons.json()["policy_checks"])
        )

        # Correct REJECT should not reward overruled applicant_stated source
        self.client.post("/outcome", json={"trace_id": trace_id, "actual": "DEFAULTED"})
        sources = {s["source"]: s for s in self.client.get("/sources").json()}
        self.assertLessEqual(sources["applicant_stated"]["current_reliability"], 0.50)

        # CASE-005 counterfactual with resolve_conflicts=True clears discrepancy missing_info
        d5 = self.client.post("/decide", json={"case_id": "CASE-005"}).json()
        cf5 = self.client.post(
            f"/traces/{d5['trace_id']}/counterfactual",
            json={
                "resolve_conflicts": True,
                "monthly_income": 120000,
                "emi": 15000,
                "credit_score": 760,
                "employment_years": 4,
            },
        ).json()
        self.assertEqual(cf5["simulated_decision"], "APPROVE")

        stress = self.client.post(
            "/analytics/stress-test",
            json={
                "max_dti_pct": 35.0,
                "min_credit_score": 720,
                "min_employment_years": 2.0,
                "max_lti": 4.0,
            },
        )
        self.assertEqual(stress.status_code, 200)
        self.assertGreaterEqual(stress.json()["total_cases"], 15)

    def test_courtroom_tipping_points_recall_and_time_machine(self) -> None:
        self.client.post("/seed")
        d5 = self.client.post("/decide", json={"case_id": "CASE-005"}).json()
        d12 = self.client.post("/decide", json={"case_id": "CASE-012"}).json()
        tid5 = d5["trace_id"]

        courtroom = self.client.post(f"/traces/{tid5}/courtroom")
        self.assertEqual(courtroom.status_code, 200)
        cj = courtroom.json()
        self.assertIn(cj["investigator"]["ruling"], ("UPHOLD", "REMAND_FOR_REVIEW", "OVERTURN_TO_REVIEW"))
        self.assertTrue(len(cj["prosecutor"]["rebuttals"]) >= 1)
        self.assertTrue(len(cj["defense"]["rebuttals"]) >= 1)

        tp = self.client.get(f"/traces/{tid5}/tipping-points")
        self.assertEqual(tp.status_code, 200)
        self.assertGreaterEqual(len(tp.json()["tipping_points"]), 1)

        recall = self.client.post(
            "/recall/scan",
            json={"faulty_source": "applicant_stated", "reliability_threshold": 0.60},
        )
        self.assertEqual(recall.status_code, 200)
        rj = recall.json()
        self.assertGreaterEqual(rj["affected_count"], 1)
        self.assertEqual(rj["recalled_traces"][0]["trace_id"], d12["trace_id"])

        # Add a second snapshot for CASE-005 and verify Time Machine tracks both
        self.client.post("/decide", json={"case_id": "CASE-005"})
        tm = self.client.get("/time-machine/CASE-005")
        self.assertEqual(tm.status_code, 200)
        self.assertEqual(tm.json()["snapshot_count"], 2)
        self.assertIn("era_comparison", tm.json())

        # Courtroom transcript persists and is retrievable via GET
        saved_cr = self.client.get(f"/traces/{tid5}/courtroom")
        self.assertEqual(saved_cr.status_code, 200)
        self.assertEqual(saved_cr.json()["trace_id"], tid5)

        # Document upload extraction (.txt)
        up = self.client.post(
            "/cases/upload-document",
            files={
                "file": (
                    "statement.txt",
                    b"Monthly salary Rs 115,000 with existing EMI 18,000 and CIBIL score 770, 5 years tenure.",
                    "text/plain",
                )
            },
        )
        self.assertEqual(up.status_code, 200)
        up_fields = {c["field"]: c["value"] for c in up.json()["claims"]}
        self.assertEqual(up_fields["monthly_income"], 115000)
        self.assertEqual(up_fields["credit_score"], 770)

        # Auto-recall trigger when an outcome degrades/flags unreliable source
        d1 = self.client.post("/decide", json={"case_id": "CASE-001"}).json()
        self.client.post("/outcome", json={"trace_id": d1["trace_id"], "actual": "REPAID"})
        out_12 = self.client.post(
            "/outcome", json={"trace_id": d12["trace_id"], "actual": "DEFAULTED"}
        )
        self.assertEqual(out_12.status_code, 200)
        metrics = self.client.get("/metrics").json()
        self.assertEqual(len(metrics["calibration_bins"]), 4)


if __name__ == "__main__":
    unittest.main()
