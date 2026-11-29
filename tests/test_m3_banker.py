"""Unit tests for M3: Banker's Algorithm and Deadlock Detection."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from minios.banker import BankerError, BankerManager

WORKLOAD_PATH = Path(__file__).resolve().parent.parent / "workloads" / "bankers.txt"


class TestBankerManager(unittest.TestCase):
    """Tests covering Banker's Algorithm, Resource-Request, validation, and Deadlock Detection."""

    def setUp(self) -> None:
        self.banker = BankerManager()
        self.banker.load_file(WORKLOAD_PATH)

    def test_workload_need_and_safe_sequence(self) -> None:
        expected_need = [
            [7, 4, 3],
            [1, 2, 2],
            [6, 0, 0],
            [0, 1, 1],
            [4, 3, 1],
        ]
        self.assertEqual(self.banker.need, expected_need)
        is_safe, seq = self.banker.check_safety()
        self.assertTrue(is_safe)
        self.assertEqual(seq, [1, 3, 4, 0, 2])
        self.assertEqual(self.banker.format_safety((is_safe, seq)), "SAFE: <P1,P3,P4,P0,P2>")

    def test_format_need_contains_processes_and_values(self) -> None:
        output = self.banker.format_need()
        self.assertIn("Need Matrix", output)
        self.assertIn("P0", output)
        self.assertIn("P4", output)
        self.assertIn("7", output)
        self.assertIn("Available: [3 3 2]", output)

    def test_request_granted_updates_state(self) -> None:
        # Lecture example: P1 requests (1, 0, 2) -> GRANTED
        outcome = self.banker.request_resources(1, [1, 0, 2])
        self.assertEqual(outcome, "GRANTED")
        self.assertEqual(self.banker.available, [2, 3, 0])
        self.assertEqual(self.banker.allocation[1], [3, 0, 2])
        self.assertEqual(self.banker.need[1], [0, 2, 0])
        is_safe, seq = self.banker.check_safety()
        self.assertTrue(is_safe)
        self.assertEqual(seq, [1, 3, 4, 0, 2])

    def test_request_exceeds_need(self) -> None:
        before_avail = self.banker.available[:]
        outcome = self.banker.request_resources(1, [2, 0, 0])
        self.assertEqual(outcome, "DENIED (exceeds need)")
        self.assertEqual(self.banker.available, before_avail)

    def test_request_insufficient_available(self) -> None:
        self.assertEqual(self.banker.request_resources(1, [1, 0, 2]), "GRANTED")
        # P4 Need is [4, 3, 1]; request [3, 3, 0] <= Need, > Available [2, 3, 0]
        outcome = self.banker.request_resources(4, [3, 3, 0])
        self.assertEqual(outcome, "DENIED (insufficient available)")
        self.assertEqual(self.banker.available, [2, 3, 0])

    def test_request_unsafe_state_rolls_back(self) -> None:
        # Lecture 10-11 (Ch. 7): Verifying Rollback on Unsafe Request
        self.assertEqual(self.banker.request_resources(1, [1, 0, 2]), "GRANTED")
        avail_before = self.banker.available[:]
        alloc_before = [row[:] for row in self.banker.allocation]
        need_before = [row[:] for row in self.banker.need]

        # P0 requests [0, 2, 0]: <= Need [7, 4, 3], <= Available [2, 3, 0], leaves [2, 1, 0] (unsafe)
        outcome = self.banker.request_resources(0, [0, 2, 0])
        self.assertEqual(outcome, "DENIED (unsafe state)")
        self.assertEqual(self.banker.available, avail_before)
        self.assertEqual(self.banker.allocation, alloc_before)
        self.assertEqual(self.banker.need, need_before)

    def test_unsafe_matrix_detection(self) -> None:
        mgr = BankerManager()
        mgr.load_matrices(
            available=[1, 0, 0],
            allocation=[[1, 1, 0], [0, 1, 1]],
            max_matrix=[[3, 2, 1], [2, 2, 2]],
        )
        is_safe, seq = mgr.check_safety()
        self.assertFalse(is_safe)
        self.assertEqual(seq, [])
        self.assertEqual(mgr.format_safety((is_safe, seq)), "UNSAFE")

    def test_deadlock_detection_no_deadlock_on_loaded_and_custom(self) -> None:
        # Lecture 10-11 (Ch. 7): Deadlock Detection Safe-Completion Case
        report = self.banker.detect_deadlock()
        self.assertFalse(report.is_deadlocked)
        self.assertEqual(report.deadlocked, [])
        self.assertIn("NO DEADLOCK", report.formatted)

        # Silberschatz Ch. 7 example (no deadlock): safe order P0, P2, P3, P1, P4
        custom = self.banker.detect_deadlock(
            allocation=[
                [0, 1, 0],
                [2, 0, 0],
                [3, 0, 3],
                [2, 1, 1],
                [0, 0, 2],
            ],
            request=[
                [0, 0, 0],
                [2, 0, 2],
                [0, 0, 0],
                [1, 0, 0],
                [0, 0, 2],
            ],
            available=[0, 0, 0],
        )
        self.assertFalse(custom.is_deadlocked)
        self.assertEqual(custom.deadlocked, [])

    def test_deadlock_detection_and_wait_for_graph(self) -> None:
        # Lecture 10-11 (Ch. 7): Deadlock Detection & Wait-For Graph Cycle Verification
        # Classic 2-process circular wait: P0 holds R0, wants R1; P1 holds R1, wants R0
        report = self.banker.detect_deadlock(
            allocation=[[1, 0], [0, 1]],
            request=[[0, 1], [1, 0]],
            available=[0, 0],
        )
        self.assertTrue(report.is_deadlocked)
        self.assertEqual(report.deadlocked, [0, 1])
        self.assertEqual(report.wait_for_graph, {0: [1], 1: [0]})
        self.assertEqual(report.cycles, [[0, 1, 0]])
        self.assertIn("DEADLOCK DETECTED: P0, P1", report.formatted)
        self.assertIn("P0 -> P1", report.formatted)
        self.assertIn("P1 -> P0", report.formatted)
        self.assertIn("P0 -> P1 -> P0", report.formatted)

    def test_deadlock_detection_multi_process_lecture_variant(self) -> None:
        # Lecture 10-11 (Ch. 7): Multi-Process Deadlock Detection & Wait-For Graph
        # Silberschatz Ch. 7 variant: P2 requests [0, 0, 1] -> P1, P2, P3, P4 deadlocked
        text = self.banker.detect(
            allocation=[
                [0, 1, 0],
                [2, 0, 0],
                [3, 0, 3],
                [2, 1, 1],
                [0, 0, 2],
            ],
            request=[
                [0, 0, 0],
                [2, 0, 2],
                [0, 0, 1],
                [1, 0, 0],
                [0, 0, 2],
            ],
            available=[0, 0, 0],
        )
        self.assertIn("DEADLOCK DETECTED: P1, P2, P3, P4", text)
        self.assertIn("Wait-For Graph:", text)
        self.assertIn("Cycles:", text)

    def test_validation_errors_no_crashes(self) -> None:
        # Lecture 10-11 (Ch. 7): Input Validation for Malformed Inputs & Bounds
        empty_mgr = BankerManager()
        with self.assertRaises(BankerError):
            empty_mgr.check_safety()
        with self.assertRaises(BankerError):
            empty_mgr.format_need()
        with self.assertRaises(BankerError):
            empty_mgr.load_file("/nonexistent/path/bankers.txt")

        with self.assertRaises(ValueError):
            self.banker.request_resources(-1, [0, 0, 0])
        with self.assertRaises(ValueError):
            self.banker.request_resources(99, [0, 0, 0])
        with self.assertRaises(ValueError):
            self.banker.request_resources(True, [0, 0, 0])  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.banker.request_resources(0, [1, 0])
        with self.assertRaises(ValueError):
            self.banker.request_resources(0, [-1, 0, 0])

        # Negative Need (Allocation > Max) rejected
        with self.assertRaises(BankerError):
            empty_mgr.load_matrices(
                available=[1, 1],
                allocation=[[2, 0]],
                max_matrix=[[1, 1]],
            )

        # Malformed file rejected cleanly
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tmp:
            tmp.write("available 1 2\nallocation\n1 2\nmax\n1 2 3\n")
            tmp_path = Path(tmp.name)
        try:
            with self.assertRaises(BankerError):
                empty_mgr.load_file(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
