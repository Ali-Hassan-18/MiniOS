"""Unit tests for M1: Discrete-time CPU Scheduler and metrics."""

from __future__ import annotations

import ast
import io
import unittest
from pathlib import Path

from minios.errors import MiniOSError
from minios.pcb import PCB, ProcessState, ProcessTable
from minios.scheduler import ScheduleResult, animate_gantt, schedule

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CSV = REPO_ROOT / "workloads" / "sample.csv"


def _make_pcb(pid: int, name: str, arrival: int, burst: int, priority: int = 0) -> PCB:
    """Construct a canonical NEW PCB template for scheduler tests."""
    return PCB(
        pid=pid,
        name=name,
        state=ProcessState.NEW,
        arrival=arrival,
        burst=burst,
        remaining=burst,
        priority=priority,
    )


class TestSampleWorkload(unittest.TestCase):
    """Verify exact manual self-check numbers and C7 formatting on workloads/sample.csv."""

    def setUp(self) -> None:
        self.table = ProcessTable()
        self.processes = self.table.load_csv(SAMPLE_CSV)

    def test_fcfs_sample_exact(self) -> None:
        # Lecture 6 (Ch. 5): FCFS Verification Against Sample Self-Check
        res = schedule(self.processes, "fcfs")
        self.assertIsInstance(res, ScheduleResult)
        self.assertEqual(res.gantt, [(0, "P1", 5), (5, "P2", 8), (8, "P3", 16), (16, "P4", 22)])
        self.assertAlmostEqual(res.avg_wt, 5.75, places=2)
        self.assertAlmostEqual(res.avg_tat, 11.25, places=2)
        self.assertAlmostEqual(res.avg_rt, 5.75, places=2)
        self.assertEqual(res.switches, 3)
        self.assertEqual(res.total_time, 22)
        self.assertAlmostEqual(res.cpu_util, 100.00, places=2)
        self.assertAlmostEqual(res.throughput, 4 / 22, places=6)
        self.assertEqual(res.max_wt, 13)
        self.assertGreater(res.jains_index, 0.25)
        self.assertLessEqual(res.jains_index, 1.0)

        expected_output = "\n".join(
            [
                "GANTT: [0-P1-5] [5-P2-8] [8-P3-16] [16-P4-22]",
                "PID CT TAT WT RT",
                "P1 5 5 0 0",
                "P2 8 7 4 4",
                "P3 16 14 6 6",
                "P4 22 19 13 13",
                "AVG_WT=5.75 AVG_TAT=11.25 AVG_RT=5.75 CPU_UTIL=100.00% THROUGHPUT=0.18 SWITCHES=3",
            ]
        )
        self.assertEqual(res.format_output(), expected_output)

    def test_sjf_sample_exact(self) -> None:
        # Lecture 6 (Ch. 5): SJF Verification Against Sample Self-Check
        res = schedule(self.processes, "SJF")
        self.assertEqual(res.gantt, [(0, "P1", 5), (5, "P2", 8), (8, "P4", 14), (14, "P3", 22)])
        self.assertAlmostEqual(res.avg_wt, 5.25, places=2)
        self.assertAlmostEqual(res.avg_tat, 10.75, places=2)
        self.assertAlmostEqual(res.avg_rt, 5.25, places=2)
        self.assertEqual(res.switches, 3)
        self.assertEqual(res.total_time, 22)

    def test_srtf_sample_exact(self) -> None:
        # Lecture 6 (Ch. 5): SRTF Verification Against Sample Self-Check
        res = schedule(self.processes, "srtf")
        self.assertEqual(
            res.gantt,
            [(0, "P1", 1), (1, "P2", 4), (4, "P1", 8), (8, "P4", 14), (14, "P3", 22)],
        )
        self.assertAlmostEqual(res.avg_wt, 5.00, places=2)
        self.assertAlmostEqual(res.avg_tat, 10.50, places=2)
        self.assertAlmostEqual(res.avg_rt, 4.25, places=2)
        self.assertEqual(res.switches, 4)
        self.assertEqual(res.total_time, 22)

    def test_rr_q4_sample_exact(self) -> None:
        # Lecture 6 (Ch. 5): Round-Robin q=4 Verification Against Sample Self-Check
        res = schedule(self.processes, "rr", quantum=4)
        self.assertEqual(
            res.gantt,
            [
                (0, "P1", 4),
                (4, "P2", 7),
                (7, "P3", 11),
                (11, "P4", 15),
                (15, "P1", 16),
                (16, "P3", 20),
                (20, "P4", 22),
            ],
        )
        self.assertAlmostEqual(res.avg_wt, 9.25, places=2)
        self.assertAlmostEqual(res.avg_tat, 14.75, places=2)
        self.assertAlmostEqual(res.avg_rt, 4.00, places=2)
        self.assertEqual(res.switches, 6)
        self.assertEqual(res.total_time, 22)

    def test_input_pcbs_never_mutated(self) -> None:
        # Lecture 6 (Ch. 5): Template PCB Immutability Across Simulations
        for algo, kw in (
            ("fcfs", {}),
            ("sjf", {}),
            ("srtf", {}),
            ("rr", {"quantum": 4}),
            ("priority", {"preempt": True, "aging": True}),
            ("mlfq", {}),
        ):
            schedule(self.processes, algo, **kw)
            for pcb in self.processes:
                self.assertEqual(pcb.state, ProcessState.NEW)
                self.assertEqual(pcb.remaining, pcb.burst)
                self.assertEqual(pcb.first_run_time, -1)
                self.assertEqual(pcb.finish_time, -1)


class TestTieBreakAndIdle(unittest.TestCase):
    """Verify C5 tie-breaking, arrival-before-quantum-expiry, and idle gap tracking."""

    def test_tie_break_arrival_then_pid(self) -> None:
        # Lecture 6 (Ch. 5): Deterministic Tie-Breaking (C5)
        # Same arrival, equal burst/priority: lower PID must go first regardless of input order.
        procs = [
            _make_pcb(3, "P3", arrival=0, burst=2, priority=1),
            _make_pcb(1, "P1", arrival=0, burst=2, priority=1),
            _make_pcb(2, "P2", arrival=0, burst=2, priority=1),
        ]
        for algo in ("fcfs", "sjf", "srtf", "priority"):
            res = schedule(procs, algo)
            self.assertEqual([lbl for _, lbl, _ in res.gantt], ["P1", "P2", "P3"])

        # Different arrival, equal remaining/priority: earlier arrival wins over lower PID.
        procs_diff = [
            _make_pcb(10, "P10", arrival=0, burst=4, priority=2),
            _make_pcb(2, "P2", arrival=2, burst=2, priority=2),
            _make_pcb(1, "P1", arrival=2, burst=2, priority=2),
        ]
        # SRTF at t=2: P10 has rem=2 (arrival=0), P1/P2 have rem=2 (arrival=2).
        # P10 must keep CPU (earlier arrival) until t=4, then P1 (lower PID) beats P2.
        res_srtf = schedule(procs_diff, "srtf")
        self.assertEqual(res_srtf.gantt, [(0, "P10", 4), (4, "P1", 6), (6, "P2", 8)])
        self.assertEqual(res_srtf.switches, 2)

    def test_rr_new_arrival_enters_before_quantum_expiry(self) -> None:
        # Lecture 6 (Ch. 5): RR Arrival vs Quantum Expiry Ordering (C5)
        procs = [
            _make_pcb(1, "P1", arrival=0, burst=6),
            _make_pcb(2, "P2", arrival=4, burst=2),
        ]
        res = schedule(procs, "rr", quantum=4)
        # At t=4, P2 arrives BEFORE P1's expired quantum re-enters ready queue -> P2 runs at [4, 6).
        self.assertEqual(res.gantt, [(0, "P1", 4), (4, "P2", 6), (6, "P1", 8)])
        self.assertEqual(res.switches, 2)

    def test_idle_gaps_and_switches_across_idle(self) -> None:
        # Lecture 6 (Ch. 5): CPU Utilization & Idle Gap Tracking
        procs = [
            _make_pcb(1, "P1", arrival=2, burst=3),
            _make_pcb(2, "P2", arrival=8, burst=2),
        ]
        res = schedule(procs, "fcfs")
        self.assertEqual(
            res.gantt,
            [(0, "IDLE", 2), (2, "P1", 5), (5, "IDLE", 8), (8, "P2", 10)],
        )
        self.assertEqual(res.total_time, 10)
        self.assertAlmostEqual(res.cpu_util, 50.00, places=2)
        self.assertAlmostEqual(res.throughput, 0.20, places=2)
        # P1 -> (IDLE) -> P2 counts as 1 switch; initial IDLE -> P1 does not count.
        self.assertEqual(res.switches, 1)
        self.assertAlmostEqual(res.jains_index, 1.0, places=6)
        self.assertIn("GANTT: [0-IDLE-2] [2-P1-5] [5-IDLE-8] [8-P2-10]", res.format_output())


class TestPriorityAndMLFQ(unittest.TestCase):
    """Verify non-preemptive/preemptive priority, aging, and 3-level MLFQ."""

    def test_priority_non_preemptive_and_preemptive(self) -> None:
        # Lecture 6 (Ch. 5): Non-Preemptive vs Preemptive Priority Scheduling
        procs = [
            _make_pcb(1, "P1", arrival=0, burst=5, priority=2),
            _make_pcb(2, "P2", arrival=1, burst=3, priority=1),
            _make_pcb(3, "P3", arrival=2, burst=8, priority=4),
            _make_pcb(4, "P4", arrival=3, burst=6, priority=3),
        ]
        np_res = schedule(procs, "priority", preempt=False)
        self.assertEqual(np_res.gantt, [(0, "P1", 5), (5, "P2", 8), (8, "P4", 14), (14, "P3", 22)])
        self.assertEqual(np_res.switches, 3)

        p_res = schedule(procs, "priority", preempt=True)
        self.assertEqual(
            p_res.gantt,
            [(0, "P1", 1), (1, "P2", 4), (4, "P1", 8), (8, "P4", 14), (14, "P3", 22)],
        )
        self.assertEqual(p_res.switches, 4)

    def test_priority_aging_prevents_starvation(self) -> None:
        # Lecture 6 (Ch. 5): Priority Aging for Starvation Prevention
        procs = [_make_pcb(1, "Low", arrival=0, burst=2, priority=5)]
        for idx in range(6):
            procs.append(_make_pcb(idx + 2, f"Hi{idx}", arrival=idx * 4, burst=4, priority=1))

        no_age = schedule(procs, "priority", preempt=True, aging=False)
        aged = schedule(procs, "priority", preempt=True, aging=True, aging_interval=4)

        low_no_age = next(m for m in no_age.process_metrics if m.name == "Low")
        low_aged = next(m for m in aged.process_metrics if m.name == "Low")
        self.assertEqual(low_no_age.ct, 26)
        self.assertLess(low_aged.ct, low_no_age.ct)
        self.assertGreater(aged.jains_index, no_age.jains_index)

    def test_mlfq_demotion_preemption_and_aging(self) -> None:
        # Lecture 7 (Ch. 5): MLFQ Demotion (q=4, q=8, FCFS), Preemption & Aging
        # Two long jobs demonstrate Q0 (q=4) -> Q1 (q=8) -> Q2 (FCFS without slicing).
        q_procs = [_make_pcb(1, "P1", arrival=0, burst=25), _make_pcb(2, "P2", arrival=0, burst=15)]
        q_res = schedule(q_procs, "mlfq", aging_interval=100)
        self.assertEqual(
            q_res.gantt,
            [
                (0, "P1", 4),
                (4, "P2", 8),
                (8, "P1", 16),
                (16, "P2", 24),
                (24, "P1", 37),
                (37, "P2", 40),
            ],
        )
        self.assertEqual(q_res.switches, 5)

        # P2 arriving in Q0 preempts P1 running in Q2 without demoting P1.
        procs = [_make_pcb(1, "P1", arrival=0, burst=15), _make_pcb(2, "P2", arrival=14, burst=2)]
        res = schedule(procs, "mlfq", aging_interval=50)
        self.assertEqual(res.gantt, [(0, "P1", 14), (14, "P2", 16), (16, "P1", 17)])
        self.assertEqual(res.switches, 2)

        # Verify periodic aging promotion from lower queues back to Q0 prevents starvation.
        starve_procs = [_make_pcb(1, "Long", arrival=0, burst=14)]
        for idx in range(1, 20):
            starve_procs.append(_make_pcb(idx + 1, f"Short{idx}", arrival=idx * 4, burst=4))
        mlfq_aged = schedule(starve_procs, "mlfq", aging_interval=20)
        long_m = next(m for m in mlfq_aged.process_metrics if m.name == "Long")
        # Without aging, Long would wait until all 19 shorts complete (CT=90); aging finishes it earlier.
        self.assertLess(long_m.ct, 90)


class TestAnimationErrorsAndC8(unittest.TestCase):
    """Verify animation helpers, MiniOSError handling, and Rule C8 compliance."""

    def test_animation_frames_and_animate_gantt(self) -> None:
        # Lecture 6 (Ch. 5): Post-Simulation Animation Rendering
        procs = [_make_pcb(1, "P1", 0, 3), _make_pcb(2, "P2", 1, 2)]
        res = schedule(procs, "fcfs")
        frames = res.format_animation_frames()
        self.assertEqual(
            frames,
            [
                "GANTT: [0-P1-3]",
                "GANTT: [0-P1-3] [3-P2-5]",
            ],
        )

        buf = io.StringIO()
        animate_gantt(res, stream=buf, delay=0.0)
        rendered = buf.getvalue()
        self.assertIn("GANTT: [0-P1-3]\n", rendered)
        self.assertIn("GANTT: [0-P1-3] [3-P2-5]\n", rendered)
        self.assertIn("AVG_WT=1.00 AVG_TAT=3.50 AVG_RT=1.00 CPU_UTIL=100.00% THROUGHPUT=0.40 SWITCHES=1", rendered)

    def test_validation_errors(self) -> None:
        # Lecture 6 (Ch. 5): Scheduler Input Validation & MiniOSError Handling
        valid = [_make_pcb(1, "P1", 0, 3)]

        with self.assertRaises(MiniOSError) as ctx:
            schedule([], "fcfs")
        self.assertEqual(ctx.exception.code, "EMPTY_WORKLOAD")

        with self.assertRaises(MiniOSError) as ctx:
            schedule(valid, "bogus")
        self.assertEqual(ctx.exception.code, "INVALID_ALGO")

        for bad_q in (None, 0, -2, True):
            with self.assertRaises(MiniOSError) as ctx:
                schedule(valid, "rr", quantum=bad_q)  # type: ignore[arg-type]
            self.assertEqual(ctx.exception.code, "INVALID_QUANTUM")

        with self.assertRaises(MiniOSError) as ctx:
            schedule(valid, "priority", aging=True, aging_interval=0)
        self.assertEqual(ctx.exception.code, "INVALID_ARG")

        with self.assertRaises(MiniOSError) as ctx:
            schedule([_make_pcb(1, "P1", 0, 3), _make_pcb(1, "P2", 1, 2)], "fcfs")
        self.assertEqual(ctx.exception.code, "DUPLICATE_PID")

        with self.assertRaises(MiniOSError) as ctx:
            schedule([_make_pcb(1, "Bad", 0, 0)], "fcfs")
        self.assertEqual(ctx.exception.code, "INVALID_PCB")

        res = schedule(valid, "fcfs")
        with self.assertRaises(MiniOSError) as ctx:
            animate_gantt(res, stream=io.StringIO(), delay=-0.1)
        self.assertEqual(ctx.exception.code, "INVALID_ARG")

    def test_rule_c8_lecture_comments(self) -> None:
        # Lecture 6 (Ch. 5): Rule C8 Verification for Functions > 15 Lines
        for rel_path in ("minios/scheduler.py", "tests/test_m1_scheduler.py"):
            source = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
            lines = source.splitlines()
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    assert node.end_lineno is not None
                    length = node.end_lineno - node.lineno + 1
                    if length > 15:
                        body_text = "\n".join(lines[node.lineno - 1 : node.end_lineno])
                        self.assertIn(
                            "Lecture ",
                            body_text,
                            f"{rel_path}:{node.name} ({length} lines) missing Lecture comment",
                        )


if __name__ == "__main__":
    unittest.main()
