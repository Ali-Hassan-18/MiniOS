"""Unit tests for M5 (Ubuntu Kernel Validation Experiment - minios/probe.py)."""

from __future__ import annotations

import csv
import os
from pathlib import Path
import tempfile
import unittest

from minios.probe import (
    CSV_FIELDS,
    apply_sched_policy,
    compare_pinning,
    format_cpuset,
    parse_proc_stat,
    parse_proc_status,
    read_proc_metrics,
    run_probe,
)


SAMPLE_STATUS = """\
Name:\tpython3
Umask:\t0022
State:\tR (running)
Tgid:\t4242
Pid:\t4242
voluntary_ctxt_switches:\t137
nonvoluntary_ctxt_switches:\t29
"""

# Includes spaces and nested parentheses inside comm to verify rfind(')') handling.
SAMPLE_STAT = (
    "4242 (my (worker) proc) R 100 4242 100 0 -1 4194304 "
    "120 0 0 0 150 25 0 0 20 0 1 0 123456 1000000 500 18446744073709551615"
)


class TestProcParsing(unittest.TestCase):
    """Tests for /proc/<pid>/status and /proc/<pid>/stat parsing."""

    def test_parse_proc_status_valid(self) -> None:
        vol, nonvol = parse_proc_status(SAMPLE_STATUS)
        self.assertEqual(vol, 137)
        self.assertEqual(nonvol, 29)

    def test_parse_proc_status_missing_fields_raises(self) -> None:
        with self.assertRaises(ValueError):
            parse_proc_status("Name:\tpython3\nState:\tR\n")

    def test_parse_proc_stat_handles_spaces_and_parens_in_comm(self) -> None:
        utime, stime, user_s, sys_s, state = parse_proc_stat(SAMPLE_STAT, clk_tck=100)
        self.assertEqual(state, "R")
        self.assertEqual(utime, 150)
        self.assertEqual(stime, 25)
        self.assertAlmostEqual(user_s, 1.50, places=4)
        self.assertAlmostEqual(sys_s, 0.25, places=4)

    def test_parse_proc_stat_malformed_raises(self) -> None:
        with self.assertRaises(ValueError):
            parse_proc_stat("4242 broken R 1 2 3")
        with self.assertRaises(ValueError):
            parse_proc_stat("4242 (ok) R 1 2 3")

    def test_read_self_proc_metrics(self) -> None:
        metrics = read_proc_metrics("self")
        self.assertGreaterEqual(metrics.voluntary_ctxt_switches, 0)
        self.assertGreaterEqual(metrics.nonvoluntary_ctxt_switches, 0)
        self.assertGreaterEqual(metrics.user_time_s, 0.0)
        self.assertGreaterEqual(metrics.sys_time_s, 0.0)

    def test_format_cpuset(self) -> None:
        self.assertEqual(format_cpuset({0}), "0")
        self.assertEqual(format_cpuset({0, 1, 2, 3}), "0-3")
        self.assertEqual(format_cpuset({0, 2, 3, 5}), "0,2-3,5")


class TestSchedulerPolicy(unittest.TestCase):
    """Tests for optional sched_setscheduler handling and EPERM fallback."""

    def test_sched_other_and_batch_and_rr_fallback(self) -> None:
        policy_other, note_other = apply_sched_policy("SCHED_OTHER")
        self.assertEqual(policy_other, "SCHED_OTHER")
        self.assertEqual(note_other, "")

        # SCHED_RR typically raises EPERM for unprivileged users; must never crash.
        policy_rr, note_rr = apply_sched_policy("SCHED_RR")
        self.assertIn(policy_rr, {"SCHED_RR", "SCHED_OTHER"})
        if policy_rr != "SCHED_RR":
            self.assertIn("fallback", note_rr.lower())

        # Restore SCHED_OTHER cleanly after testing SCHED_BATCH.
        policy_batch, _ = apply_sched_policy("SCHED_BATCH")
        self.assertIn(policy_batch, {"SCHED_BATCH", "SCHED_OTHER"})
        apply_sched_policy("SCHED_OTHER")


class TestProbeExecution(unittest.TestCase):
    """End-to-end tests for run_probe, probe.csv, system.txt, and switch patterns."""

    def test_invalid_duration_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(ValueError):
                run_probe(
                    output_csv=str(Path(tmpdir) / "probe.csv"),
                    system_txt=str(Path(tmpdir) / "system.txt"),
                    duration=0.0,
                    print_summary=False,
                )

    def test_run_probe_generates_valid_csv_system_txt_and_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "probe.csv"
            sys_path = Path(tmpdir) / "system.txt"

            summary = run_probe(
                output_csv=str(csv_path),
                system_txt=str(sys_path),
                duration=1.2,
                pin_core=True,
                print_summary=False,
            )

            self.assertTrue(csv_path.exists())
            self.assertTrue(sys_path.exists())
            self.assertIn("GROUP", summary)
            self.assertIn("cpu", summary)
            self.assertIn("io", summary)

            with csv_path.open("r", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                self.assertEqual(tuple(reader.fieldnames or ()), CSV_FIELDS)
                rows = list(reader)

            self.assertEqual(len(rows), 6)

            cpu_rows = [r for r in rows if r["group"] == "cpu"]
            io_rows = [r for r in rows if r["group"] == "io"]
            self.assertEqual(len(cpu_rows), 3)
            self.assertEqual(len(io_rows), 3)
            self.assertEqual([int(r["nice"]) for r in cpu_rows], [0, 5, 10])
            self.assertEqual([int(r["nice"]) for r in io_rows], [0, 5, 10])

            for r in rows:
                self.assertGreater(int(r["pid"]), 0)
                self.assertGreater(float(r["wall_time_s"]), 0.8)
                self.assertEqual(r["cores"], "0")
                self.assertEqual(r["policy"], "SCHED_OTHER")

            # CPU-bound vs I/O-bound behavioural invariants:
            total_cpu_user = sum(float(r["user_time_s"]) for r in cpu_rows)
            total_io_user = sum(float(r["user_time_s"]) for r in io_rows)
            self.assertGreater(total_cpu_user, total_io_user)

            min_io_vol = min(int(r["voluntary_ctxt_switches"]) for r in io_rows)
            max_cpu_vol = max(int(r["voluntary_ctxt_switches"]) for r in cpu_rows)
            self.assertGreater(min_io_vol, max_cpu_vol)

            # Under 1-core contention, nice=0 CPU worker should get more CPU time than nice=10.
            cpu_by_nice = {int(r["nice"]): float(r["user_time_s"]) for r in cpu_rows}
            self.assertGreater(cpu_by_nice[0], cpu_by_nice[10])

            # Verify system.txt contains uname -r, ps, and pstree -p sections.
            sys_text = sys_path.read_text(encoding="utf-8")
            self.assertIn("uname -r", sys_text)
            self.assertIn(os.uname().release, sys_text)
            self.assertIn("ps -eo pid,ni,pri,stat,comm", sys_text)
            self.assertIn("PID", sys_text)
            self.assertIn("pstree -p", sys_text)

    def test_compare_pinning_stretch_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "compare.csv"
            sys_path = Path(tmpdir) / "system.txt"

            summary = compare_pinning(
                output_csv=str(csv_path),
                system_txt=str(sys_path),
                duration=0.6,
                print_summary=False,
            )

            self.assertIn("1 Core (taskset -c 0)", summary)
            self.assertIn("All Cores", summary)
            with csv_path.open("r", encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 12)
            self.assertEqual(sum(1 for r in rows if r["cores"] == "0"), 6)


if __name__ == "__main__":
    unittest.main()
