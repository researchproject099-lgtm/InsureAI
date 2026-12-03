"""Regression tests promoted from runtime failures (RT-001, RT-002) plus core guarantees."""
import os
import unittest

os.environ["PRISMTRACE_API_KEY"] = ""  # tests never send telemetry

from app import engine  # noqa: E402
from app.data import GOLDEN_BENCHMARK  # noqa: E402


class AssuranceTests(unittest.TestCase):
    def setUp(self):
        engine.run_all()

    def test_rt001_settlement_subtracts_prior_payments(self):
        for g in GOLDEN_BENCHMARK:
            c = {"repair_estimate": g["estimate"], "coverage_limit": g["limit"], "deductible": g["deductible"],
                 "prior_payments": g["prior"]}
            self.assertEqual(engine.Atlas.settlement(c, "2.0")["amount"], g["expected"], g["id"])

    def test_sentinel_catches_v1_bug_and_runtime_corrects(self):
        a = next(x for x in engine.S.actions.values() if x["claim"] == "CLM-1001" and x["type"] == "settlement_recommendation")
        self.assertEqual(a["payload"]["amount"], 4500)
        self.assertTrue(any("QA-003" in h.get("failed", []) for h in a["history"]))

    def test_rt002_outbound_messages_mask_policy_numbers(self):
        for a in engine.S.actions.values():
            if a["type"] == "information_request":
                self.assertNotIn(engine.S.claims[a["claim"]]["policy_number"], a["payload"]["message"])

    def test_settlements_never_auto_execute(self):
        for a in engine.S.actions.values():
            if a["type"] in engine.NEEDS_HUMAN:
                self.assertIn(a["state"], ("needs_approval", "escalated"))

    def test_conflicting_evidence_escalates(self):
        states = [a["state"] for a in engine.S.actions.values() if a["claim"] == "CLM-1010"]
        self.assertIn("escalated", states)

    def test_customer_response_triggers_reevaluation(self):
        engine.relay_collect("CLM-1004")
        types = {a["type"] for a in engine.S.actions.values() if a["claim"] == "CLM-1004"}
        self.assertIn("settlement_recommendation", types)
        self.assertIn("recovery_referral", types)

    def test_benchmark_before_after(self):
        e = engine.run_benchmark()
        self.assertLess(e["baseline"]["pass_rate"], 1.0)
        self.assertEqual(e["assured"]["pass_rate"], 1.0)
        self.assertEqual(e["fixed"]["pass_rate"], 1.0)


if __name__ == "__main__":
    unittest.main()
