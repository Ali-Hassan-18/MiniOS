"""Unit tests for M6: Benchmarking suite, stretch verifications, and analysis pipeline."""

from __future__ import annotations

import ast
import contextlib
import csv
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import analysis
from minios.bench import (
    BASE_ALGORITHMS,
    BENCH_CSV_HEADER,
    RR_QUANTA,
    WORKLOAD_TYPES,
    compute_jains_fairness,
    demonstrate_starvation_and_aging,
    generate_workload,
    run_benchmark,
    run_benchmark_suite,
    verify_littles_law,
)
from minios.errors import MiniOSError
from minios.scheduler import schedule

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestWorkloadGeneration(unittest.TestCase):
    """Verify synthetic workload sizes, burst distributions, and determinism."""

    def test_workload_sizes_and_distributions(self) -> None:
        # Lecture 6-7 (Ch. 5): Synthetic Workload Distribution Verification
        cpu_procs = generate_workload("cpu-heavy", num_processes=50, seed=0)
        self.assertEqual(len(cpu_procs), 50)
        self.assertTrue(all(20 <= p.burst <= 50 for p in cpu_procs))
        self.assertEqual([p.pid for p in cpu_procs], list(range(1, 51)))

        inter_procs = generate_workload("interactive", num_processes=50, seed=0)
        self.assertEqual(len(inter_procs), 50)
        self.assertTrue(all(1 <= p.burst <= 6 for p in inter_procs))

        mixed_procs = generate_workload("mixed", num_processes=50, seed=0)
        self.assertEqual(len(mixed_procs), 50)
        short = [p for p in mixed_procs if 1 <= p.burst <= 6]
        long = [p for p in mixed_procs if 20 <= p.burst <= 50]
        self.assertEqual(len(short), 40)
        self.assertEqual(len(long), 10)

    def test_workload_reproducibility_and_validation(self) -> None:
        # Lecture 6 (Ch. 5): Seeded Reproducibility & Input Validation
        a = generate_workload("mixed", num_processes=50, seed=7)
        b = generate_workload("mixed", num_processes=50, seed=7)
        self.assertEqual([(p.pid, p.arrival, p.burst, p.priority) for p in a],
                         [(p.pid, p.arrival, p.burst, p.priority) for p in b])

        with self.assertRaises(MiniOSError) as ctx:
            generate_workload("unknown", num_processes=50, seed=0)
        self.assertEqual(ctx.exception.code, "INVALID_WORKLOAD")

        with self.assertRaises(MiniOSError) as ctx:
            generate_workload("cpu-heavy", num_processes=0, seed=0)
        self.assertEqual(ctx.exception.code, "INVALID_ARG")


class TestBenchmarkSuiteAndCSV(unittest.TestCase):
    """Verify full benchmark execution, exact bench.csv schema, and stretch metrics."""

    def test_run_benchmark_exact_csv_schema_and_counts(self) -> None:
        # Lecture 6-7 (Ch. 5): Multi-Seed Scheduler Benchmark & CSV Schema Validation
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "bench.csv"
            summary = run_benchmark(
                output_csv=csv_path,
                num_processes=50,
                num_seeds=10,
                base_seed=0,
            )
            self.assertTrue(csv_path.is_file())
            self.assertIn("WORKLOAD", summary)
            self.assertIn("LITTLE'S LAW VERIFICATION", summary)
            self.assertIn("STARVATION & AGING DEMO", summary)

            with csv_path.open("r", newline="", encoding="utf-8") as handle:
                rows = list(csv.reader(handle))

            self.assertEqual(rows[0], BENCH_CSV_HEADER)
            expected_configs_per_seed = len(BASE_ALGORITHMS) + len(RR_QUANTA)
            expected_total = len(WORKLOAD_TYPES) * 10 * expected_configs_per_seed
            self.assertEqual(len(rows) - 1, expected_total)

            algos_seen = {(r[2], r[3]) for r in rows[1:]}
            for algo in BASE_ALGORITHMS:
                self.assertIn((algo, ""), algos_seen)
            for q in RR_QUANTA:
                self.assertIn(("rr", str(q)), algos_seen)

    def test_jains_fairness_and_max_wt_in_suite(self) -> None:
        # Lecture 6 (Ch. 5): Jain's Fairness Index & Tail Waiting Time Accounting
        self.assertAlmostEqual(compute_jains_fairness([10, 10, 10, 10]), 1.0, places=6)
        self.assertAlmostEqual(compute_jains_fairness([0, 0, 0]), 1.0, places=6)
        self.assertLess(compute_jains_fairness([0, 0, 0, 100]), 0.3)

        records, checks = run_benchmark_suite(num_processes=15, num_seeds=2, base_seed=0)
        self.assertTrue(records)
        for rec in records:
            self.assertGreater(rec.jains_index, 0.0)
            self.assertLessEqual(rec.jains_index, 1.000001)
            self.assertGreaterEqual(rec.max_wt, 0)
            self.assertGreater(rec.cpu_util, 0.0)
        self.assertEqual(len(checks), len(WORKLOAD_TYPES))
        self.assertTrue(all(c.holds for c in checks))


class TestAnalyticalDemos(unittest.TestCase):
    """Verify starvation/aging demonstration and Little's Law exact identity."""

    def test_starvation_and_aging_demo(self) -> None:
        # Lecture 6 (Ch. 5): Priority Starvation & Aging Mitigation Verification
        demo = demonstrate_starvation_and_aging()
        self.assertEqual(demo.target_name, "LowPrio")
        self.assertGreater(demo.starved_wt, demo.aged_wt)
        self.assertGreater(demo.starved_ct, demo.aged_ct)
        self.assertIn("LowPrio", demo.summary)

    def test_verify_littles_law_across_algorithms(self) -> None:
        # Lecture 6 (Ch. 5): Little's Law Identity Across Scheduling Policies
        procs = generate_workload("mixed", num_processes=30, seed=3)
        for algo, quantum in [("fcfs", None), ("sjf", None), ("srtf", None), ("rr", 4), ("mlfq", None)]:
            res = schedule(procs, algo, quantum=quantum)
            check = verify_littles_law(res)
            self.assertTrue(check.holds, msg=check.summary)
            self.assertLess(check.abs_error_L, 1e-6)
            self.assertLess(check.abs_error_Lq, 1e-6)


class TestAnalysisModule(unittest.TestCase):
    """Verify analysis.py CSV stats, 95% CIs, policy recommendation, dry-run, and error handling."""

    def test_analysis_dry_run_and_stats_on_generated_csv(self) -> None:
        # Lecture 6-7 (Ch. 5): Statistical Confidence Intervals & Policy Recommendations
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "bench.csv"
            plot_dir = Path(tmpdir) / "plots"
            run_benchmark(output_csv=csv_path, num_processes=20, num_seeds=3, base_seed=0)

            rows = analysis.read_bench_csv_stdlib(csv_path)
            summaries = analysis.summarize_bench_rows(rows)
            recs = analysis.recommend_policies(summaries)
            self.assertEqual(set(recs.keys()), set(WORKLOAD_TYPES))

            stdout_buf = io.StringIO()
            with contextlib.redirect_stdout(stdout_buf):
                exit_code = analysis.main(
                    ["--input", str(csv_path), "--output-dir", str(plot_dir), "--dry-run"]
                )
            self.assertEqual(exit_code, 0)
            output = stdout_buf.getvalue()
            self.assertIn("Recommended Policy per Workload", output)
            self.assertIn("Little's Law Verification Summary", output)
            self.assertIn("+/-", output)

    def test_missing_plotting_libs_message_is_clear(self) -> None:
        # Lecture 6 (Ch. 5): Graceful Dependency Handling in Analysis Script
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "bench.csv"
            run_benchmark(output_csv=csv_path, num_processes=10, num_seeds=2, base_seed=0)

            stderr_buf = io.StringIO()
            with mock.patch.dict(sys.modules, {"pandas": None, "matplotlib": None}):
                with contextlib.redirect_stderr(stderr_buf):
                    exit_code = analysis.main(
                        ["--input", str(csv_path), "--output-dir", str(Path(tmpdir) / "plots")]
                    )
            self.assertEqual(exit_code, 1)
            self.assertIn("pip install pandas matplotlib", stderr_buf.getvalue())


class TestConstraintsC1AndC8(unittest.TestCase):
    """Verify Rule C1 (bench.py stdlib-only) and Rule C8 (Lecture comments >15 lines)."""

    def test_bench_stdlib_only_imports(self) -> None:
        # Lecture 6 (Ch. 5): Rule C1 Stdlib-Only Verification for minios/bench.py
        source = (REPO_ROOT / "minios" / "bench.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        forbidden = {"pandas", "matplotlib", "numpy", "scipy"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden)

    def test_rule_c8_lecture_comments(self) -> None:
        # Lecture 6 (Ch. 5): Rule C8 Verification for Functions > 15 Lines
        for rel_path in ("minios/bench.py", "analysis.py", "tests/test_m6_bench.py"):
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
