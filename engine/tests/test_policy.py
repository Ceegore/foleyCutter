"""Tests for the pure calibration/policy primitives (G2 preparation)."""
from __future__ import annotations

import unittest

from foley_engine.lib import policy


BASE = dict(
    current=True, retired=False, artifact_verified=True, hard_codes=[],
    review_codes=[], acknowledged=[], decision="accepted", auto_ready=False,
    certificate_matches=False, policy_allows=False, sample_gate_passed=False,
)


class TestCanExport(unittest.TestCase):
    def test_accepted_requires_acknowledged_review_codes(self) -> None:
        self.assertTrue(policy.can_export(**BASE))
        self.assertFalse(policy.can_export(**{**BASE, "review_codes": ["W1"]}))
        self.assertTrue(policy.can_export(
            **{**BASE, "review_codes": ["W1"], "acknowledged": ["W1"]}))

    def test_unreviewed_requires_all_automatic_gates(self) -> None:
        auto = {**BASE, "decision": "unreviewed", "auto_ready": True,
                "certificate_matches": True, "policy_allows": True,
                "sample_gate_passed": True}
        self.assertTrue(policy.can_export(**auto))
        for key in ("auto_ready", "certificate_matches", "policy_allows",
                    "sample_gate_passed"):
            self.assertFalse(policy.can_export(**{**auto, key: False}))
        self.assertFalse(policy.can_export(
            **{**auto, "review_codes": ["W1"]}))

    def test_hard_and_decision_gates_fail_closed(self) -> None:
        for changes in ({"current": False}, {"retired": True},
                        {"artifact_verified": False}, {"hard_codes": ["H"]},
                        {"decision": "rejected"}):
            with self.subTest(changes=changes):
                self.assertFalse(policy.can_export(**{**BASE, **changes}))
        self.assertFalse(policy.can_export(
            **{**BASE, "decision": "unreviewed", "auto_ready": True,
               "certificate_matches": True, "policy_allows": True,
               "sample_gate_passed": True, "review_codes": ["W1"]}))


class TestWilsonLower(unittest.TestCase):
    def test_valid_range_and_monotonicity(self) -> None:
        low = policy.wilson_lower(5, 10)
        self.assertGreater(low, 0.25)
        self.assertLess(low, 0.29)
        self.assertEqual(policy.wilson_lower(0, 1), 0.0)
        self.assertGreater(policy.wilson_lower(10, 10), 0.7)
        self.assertLess(policy.wilson_lower(1, 10),
                        policy.wilson_lower(5, 10))

    def test_invalid_evidence(self) -> None:
        for k, n in ((True, 1), (1.0, 2), (-1, 2), (3, 2), (0, 0),
                     ("1", 2), (1, 2.0)):
            with self.subTest(k=k, n=n), self.assertRaises(ValueError) as ctx:
                policy.wilson_lower(k, n)  # type: ignore[arg-type]
            self.assertEqual(str(ctx.exception), "NO_VALID_EVIDENCE")


if __name__ == "__main__":
    unittest.main()
