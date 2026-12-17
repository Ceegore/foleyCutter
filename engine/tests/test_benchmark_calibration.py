"""Tests for the standalone P10 benchmark calibration helpers (no release)."""
from __future__ import annotations

import unittest

from foley_engine.lib import benchmark_calibration as bc


def event(key: str, *, target: str = "x", start: int = 0, end: int = 100,
          acceptable: bool = True) -> dict:
    return {"id": key, "target": target, "start": start, "end": end,
            "acceptable": acceptable}


def candidate(key: str, *, target: str = "x", start: int = 0, end: int = 100,
              auto: bool = True) -> dict:
    return {"id": key, "target": target, "start": start, "end": end,
            "auto": auto}


class TestValidationHelpers(unittest.TestCase):
    def test_require_and_unsigned(self) -> None:
        self.assertIsNone(bc.require(True, "X"))
        with self.assertRaises(ValueError) as ctx:
            bc.require(False, "NO")
        self.assertEqual(str(ctx.exception), "NO")
        self.assertEqual(bc.unsigned(0, 0, 10), 0)
        self.assertEqual(bc.unsigned(10, 0, 10, "RANGE"), 10)
        for value in (-1, 11, True, 1.0, "1"):
            with self.subTest(value=value), self.assertRaises(ValueError) as ctx:
                bc.unsigned(value, 0, 10, "RANGE")  # type: ignore[arg-type]
            self.assertEqual(str(ctx.exception), "RANGE")

    def test_ident(self) -> None:
        self.assertEqual(bc.ident("a"), "a")
        self.assertEqual(bc.ident("a b"), "a b")
        self.assertEqual(bc.ident("x" * 128), "x" * 128)
        for value in ("", " x", "x ", "x\ny", "x\x1fy", "x" * 129, 1, None):
            with self.subTest(value=value), self.assertRaises(ValueError) as ctx:
                bc.ident(value)  # type: ignore[arg-type]
            self.assertEqual(str(ctx.exception), "ID")

    def test_bounds(self) -> None:
        self.assertEqual(bc.bounds(0, 1, 100), (0, 1))
        self.assertEqual(bc.bounds(99, 100, 100), (99, 100))
        for args in ((100, 100, 100), (50, 50, 100), (50, 40, 100),
                     (0, 101, 100), (0, 1, 0), (True, 2, 100)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                bc.bounds(*args)

    def test_within_tolerance_uses_exact_rational_ms(self) -> None:
        self.assertTrue(bc.within_tolerance(0, 100, 0, 100, 48000, 0, 0))
        self.assertTrue(bc.within_tolerance(0, 100, 480, 580, 48000, 10, 10))
        self.assertFalse(bc.within_tolerance(0, 100, 480, 580, 48000, 9, 10))
        self.assertFalse(bc.within_tolerance(0, 100, 480, 580, 48000, 10, 9))
        # 441 frames at 44.1 kHz are exactly 10 ms; one extra frame is more.
        self.assertTrue(bc.within_tolerance(0, 100, 441, 541, 44100, 10, 10))
        self.assertFalse(bc.within_tolerance(0, 100, 442, 542, 44100, 10, 10))
        for kwargs in ({"rate": 7999, "s": 0, "e": 0}, {"rate": 192001, "s": 0, "e": 0},
                       {"rate": True, "s": 0, "e": 0},
                       {"rate": 48000, "s": -1, "e": 0},
                       {"rate": 48000, "s": 0, "e": 1001},
                       {"rate": 48000, "s": True, "e": 0}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                bc.within_tolerance(0, 100, 0, 100, kwargs["rate"],
                                    kwargs["s"], kwargs["e"])


class TestMatching(unittest.TestCase):
    def test_matching_requires_target_and_tolerance(self) -> None:
        events = [event("e1"), event("e2", start=100, end=200),
                  event("e3", start=500, end=600),
                  event("e4", start=500, end=600, target="y")]
        candidates = [candidate("c1"), candidate("c2", start=100, end=200),
                      candidate("c3", start=500, end=600, target="y"),
                      candidate("c4", start=1000, end=1100)]
        result = bc.match_events(events, candidates, 8000, 10, 10)
        self.assertEqual(result, {"c1": "e1", "c2": "e2", "c3": "e4"})
        self.assertEqual(bc.match_events([], [], 8000, 10, 10), {})
        self.assertEqual(bc.match_events([], [candidate("c")], 8000, 10, 10), {})
        self.assertEqual(bc.match_events([event("e")], [], 8000, 10, 10), {})

    def test_maximum_cardinality_rematches_greedy_conflict(self) -> None:
        events = [event("e1", start=0, end=100), event("e2", start=100, end=200)]
        candidates = [candidate("a", start=50, end=150),
                      candidate("b", start=10, end=110)]
        # At 8 kHz and ±7 ms a is in tolerance of both, b only of e1.
        result = bc.match_events(events, candidates, 8000, 7, 7)
        self.assertEqual(result, {"a": "e2", "b": "e1"})

    def test_shared_event_exhausts_visited_owner(self) -> None:
        events = [event("e1")]
        candidates = [candidate("a"), candidate("b")]
        self.assertEqual(bc.match_events(events, candidates, 8000, 10, 10),
                         {"a": "e1"})

    def test_invalid_inputs_and_duplicate_ids(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            bc.match_events([event("e"), event("e")], [], 8000, 10, 10)
        self.assertEqual(str(ctx.exception), "DUPLICATE_EVENT_ID")
        with self.assertRaises(ValueError) as ctx:
            bc.match_events([], [candidate("c"), candidate("c")], 8000, 10, 10)
        self.assertEqual(str(ctx.exception), "DUPLICATE_EVENT_ID")
        for events, candidates in (({}, []), ([], {}), ("x", []), ([], "x")):
            with self.subTest(events=events, candidates=candidates), \
                    self.assertRaises(ValueError) as ctx:
                bc.match_events(events, candidates, 8000, 10, 10)
            self.assertEqual(str(ctx.exception), "EVENT_LIMIT")
        too_many = [event(f"e{i}") for i in range(129)]
        with self.assertRaises(ValueError) as ctx:
            bc.match_events(too_many, [], 8000, 10, 10)
        self.assertEqual(str(ctx.exception), "EVENT_LIMIT")


class TestSummaries(unittest.TestCase):
    def test_cluster_summary(self) -> None:
        self.assertEqual(bc.cluster_summary({
            "a": [True, True], "b": [True, False], "c": [], "d": [False],
        }), {"n": 3, "k": 1, "observed_rate": 1 / 3, "zero_cluster": False})
        self.assertEqual(bc.cluster_summary({}),
                         {"n": 0, "k": 0, "observed_rate": 0.0, "zero_cluster": True})
        self.assertEqual(bc.cluster_summary({"empty": []})["n"], 0)
        for value in (None, [], "x"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                bc.cluster_summary(value)
        for value in ({"": [True]}, {"a": "yes"}, {"a": [1]}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                bc.cluster_summary(value)

    def test_wilson_lower(self) -> None:
        self.assertEqual(bc.wilson_lower(0, 0), 0.0)
        self.assertGreaterEqual(bc.wilson_lower(52, 52), 0.95)
        self.assertLess(bc.wilson_lower(51, 51), 0.95)
        self.assertEqual(bc.wilson_lower(0, 10), 0.0)
        for k, n in ((True, 1), (1.0, 2), (-1, 2), (3, 2), ("1", 2)):
            with self.subTest(k=k, n=n), self.assertRaises(ValueError) as ctx:
                bc.wilson_lower(k, n)  # type: ignore[arg-type]
            self.assertEqual(str(ctx.exception), "WILSON_ARGS")

    def test_coverage(self) -> None:
        self.assertEqual(bc.coverage(0, 0), 0.0)
        self.assertEqual(bc.coverage(5, 10), 0.5)
        self.assertEqual(bc.coverage(10, 10), 1.0)
        for matched, eligible in ((3, 2), (-1, 2), (True, 1), (1, 2.0)):
            with self.subTest(matched=matched, eligible=eligible), \
                    self.assertRaises(ValueError) as ctx:
                bc.coverage(matched, eligible)  # type: ignore[arg-type]
            self.assertEqual(str(ctx.exception), "COVERAGE_ARGS")

    def test_evaluate_match_coverage_and_no_authorization(self) -> None:
        events = [event("e1"), event("e2")]
        candidates = [candidate("c1"), candidate("c2")]
        result = bc.evaluate_match(events, candidates, 8000, 10, 10)
        self.assertEqual(result, {
            "matched": 2, "coverage_bp": 10000, "coverage_ratio": 1.0,
            "meets_min_coverage": True, "detected": 2, "annotated": 2,
            "export_authorized": False,
        })
        no_auto = bc.evaluate_match(events, [candidate("c1", auto=False)],
                                    8000, 10, 10)
        self.assertEqual(no_auto["matched"], 1)
        self.assertEqual(no_auto["coverage_ratio"], 0.0)
        self.assertFalse(no_auto["meets_min_coverage"])
        mixed_events = [event("e1", acceptable=False), event("e2")]
        mixed = bc.evaluate_match(mixed_events, candidates, 8000, 10, 10)
        self.assertEqual(mixed["matched"], 2)
        self.assertEqual(mixed["coverage_ratio"], 1.0)
        self.assertTrue(mixed["meets_min_coverage"])
        uncovered = bc.evaluate_match(
            [event("e1"), event("e2"), event("e3")],
            [candidate("c1"), candidate("c2")], 8000, 10, 10)
        self.assertEqual(uncovered["matched"], 2)
        self.assertEqual(uncovered["coverage_bp"], 6667)
        self.assertFalse(uncovered["meets_min_coverage"])
        boundary_events = [event(f"e{i}", start=i * 100, end=i * 100 + 50)
                           for i in range(4)]
        boundary_candidates = [candidate(f"c{i}", start=i * 100, end=i * 100 + 50)
                               for i in range(3)]
        boundary = bc.evaluate_match(boundary_events, boundary_candidates,
                                     8000, 10, 10, 7500)
        self.assertEqual(boundary["coverage_bp"], 7500)
        self.assertTrue(boundary["meets_min_coverage"])
        self.assertFalse(bc.evaluate_match(
            boundary_events, boundary_candidates, 8000, 10, 10,
            8000)["meets_min_coverage"])
        empty = bc.evaluate_match([], candidates, 8000, 10, 10)
        self.assertEqual(empty["annotated"], 0)
        self.assertEqual(empty["coverage_ratio"], 0.0)
        self.assertFalse(empty["meets_min_coverage"])
        self.assertFalse(empty["export_authorized"])

    def test_evaluate_match_rejects_bad_thresholds(self) -> None:
        events = [event("e1")]
        candidates = [candidate("c1")]
        for value in (6999, 10001, True, 7000.0, "7000"):
            with self.subTest(value=value), self.assertRaises(ValueError) as ctx:
                bc.evaluate_match(events, candidates, 8000, 10, 10,
                                  value)  # type: ignore[arg-type]
            self.assertEqual(str(ctx.exception), "COVERAGE_BP")
        with self.assertRaises(ValueError) as ctx:
            bc.evaluate_match([event("e"), event("e")], [], 8000, 10, 10)
        self.assertEqual(str(ctx.exception), "DUPLICATE_EVENT_ID")


if __name__ == "__main__":
    unittest.main()
