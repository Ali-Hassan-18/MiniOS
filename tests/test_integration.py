"""End-to-end scripted integration tests covering MiniOS M0..M4 workflows."""

from __future__ import annotations

import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from minios.kernel import MiniOSKernel
from minios.shell import MiniOSShell

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CSV = REPO_ROOT / "workloads" / "sample.csv"
BANKERS_TXT = REPO_ROOT / "workloads" / "bankers.txt"


class TestEndToEndIntegration(unittest.TestCase):
    """Run full scripted M0..M4 sessions verifying exact outputs and state isolation."""

    def test_full_m0_to_m4_scripted_session(self) -> None:
        # Lecture 2-16 (Ch. 2-9): End-to-End OS Kernel & Shell Integration Session
        script_text = "\n".join(
            [
                "# === M0: Process Management ===",
                f"load {shlex.quote(str(SAMPLE_CSV))}",
                "ps",
                "",
                "# === M1: CPU Scheduling on sample.csv ===",
                "sched fcfs",
                "sched sjf",
                "sched srtf",
                "sched rr 4",
                "sched priority --preempt --aging",
                "sched mlfq",
                "",
                "# === M0: Spawn / Fork / Kill / Tree / Log ===",
                "spawn Extra 4 4 1",
                "fork 5",
                "ps --tree",
                "kill 6",
                "log",
                "",
                "# === M2: Synchronization Lab ===",
                "sync bounded-buffer 2 0.15",
                "sync philosophers 4 0.15",
                "sync philosophers 4 0.2 --deadlock",
                "sync readers-writers 4 0.15",
                "",
                "# === M3: Banker's Algorithm & Deadlock Detection ===",
                f"bankers {shlex.quote(str(BANKERS_TXT))}",
                "request 1 1 0 2",
                "request 4 3 3 0",
                "request 0 0 2 0",
                "detect",
                "",
                "# === M4: Contiguous Memory Allocation ===",
                "mem init 1000",
                "malloc 1 200 first",
                "malloc 2 300 first",
                "malloc 3 100 first",
                "free 1",
                "malloc 4 150 best",
                "free 4",
                "malloc 5 150 worst",
                "mem",
                "",
                "# === M4: Paging, TLB & Page Replacement ===",
                "pagesize 4096",
                "pagetable 1 5 2 7 1",
                "translate 1 9000 --tlb",
                "translate 1 16400 --tlb",
                "translate 1 9000 --tlb",
                "tlb",
                "pagerep lru 3 7 0 1 2 0 3 0 4 2 3 0 3 2",
                "pagerep belady",
                "",
                "# === Reset & Post-Reset Isolation ===",
                "reset",
                "ps",
                "tlb",
                "mem",
                "detect",
                "exit",
                "spawn ShouldNotRun 0 1 1",
            ]
        ) + "\n"

        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tmp:
            tmp.write(script_text)
            script_path = Path(tmp.name)

        try:
            proc = subprocess.run(
                [sys.executable, "-m", "minios", "--script", str(script_path)],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = proc.stdout

            # M0 sample.csv loaded
            self.assertIn("Loaded 4 processes", out)

            # M1 exact sample.csv outputs
            self.assertIn("GANTT: [0-P1-5] [5-P2-8] [8-P3-16] [16-P4-22]", out)
            self.assertIn(
                "AVG_WT=5.75 AVG_TAT=11.25 AVG_RT=5.75 CPU_UTIL=100.00% THROUGHPUT=0.18 SWITCHES=3",
                out,
            )
            self.assertIn("GANTT: [0-P1-5] [5-P2-8] [8-P4-14] [14-P3-22]", out)
            self.assertIn("AVG_WT=5.25 AVG_TAT=10.75 AVG_RT=5.25", out)
            self.assertIn("AVG_WT=5.00 AVG_TAT=10.50 AVG_RT=4.25", out)
            self.assertIn("AVG_WT=9.25 AVG_TAT=14.75 AVG_RT=4.00", out)

            # M0 tree + log
            self.assertIn("Extra (PID 5, READY)", out)
            self.assertIn("`-- Extra (PID 6, READY)", out)
            self.assertIn("tick 0: Extra (PID 6) READY -> TERMINATED", out)

            # M2 outputs
            self.assertIn("Bounded-Buffer (Mutex + Semaphores)", out)
            self.assertIn("Every philosopher ate at least once: YES", out)
            self.assertIn("Deadlock Detected: YES", out)
            self.assertIn("Readers-Writers (Writer Priority)", out)

            # M3 exact banker outputs
            self.assertIn("SAFE: <P1,P3,P4,P0,P2>", out)
            self.assertIn("GRANTED", out)
            self.assertIn("DENIED (insufficient available)", out)
            self.assertIn("DENIED (unsafe state)", out)
            self.assertIn("NO DEADLOCK: all processes can finish", out)

            # M4 contiguous memory & self-check paging
            self.assertIn("Initialized 1000 KB contiguous memory", out)
            self.assertIn("Allocated 150 KB to PID 4 at [0, 150) (best-fit)", out)
            self.assertIn("Allocated 150 KB to PID 5 at [600, 750) (worst-fit)", out)
            self.assertIn("External Fragmentation: 450 KB", out)
            self.assertIn("PAGE=2 OFFSET=808 FRAME=7 PHYSICAL=29480", out)
            self.assertIn("INVALID: page beyond page table", out)
            self.assertIn("hits=1, misses=1, hit_ratio=0.5000 (50.00%)", out)
            self.assertIn("Belady's Anomaly (OBSERVED)", out)

            # Reset + exit behavior
            self.assertIn("Kernel state reset.", out)
            self.assertIn("No processes in process table.", out)
            self.assertIn("ERR INVALID_ARG: Memory is not initialized", out)
            self.assertIn("ERR BANKER_ERROR: No banker state loaded", out)
            self.assertIn("Exiting MiniOS.", out)
            self.assertNotIn("ShouldNotRun", out)
        finally:
            script_path.unlink(missing_ok=True)

    def test_kernel_reset_restores_clean_subsystems(self) -> None:
        # Lecture 2-3 (Ch. 2): Kernel Reset & Subsystem Re-initialization
        kernel = MiniOSKernel()
        shell = MiniOSShell(kernel=kernel)
        for line in (
            f"load {shlex.quote(str(SAMPLE_CSV))}",
            f"bankers {shlex.quote(str(BANKERS_TXT))}",
            "mem init 512",
            "malloc 1 128 first",
            "pagesize 4096",
            "pagetable 1 5 2 7 1",
            "translate 1 9000 --tlb",
        ):
            res = shell.execute_line(line)
            assert res is not None
            self.assertTrue(res.success, msg=res.format())

        reset_res = shell.execute_line("reset")
        assert reset_res is not None
        self.assertTrue(reset_res.success)

        self.assertEqual(kernel.process_table.get_all(), [])
        self.assertFalse(kernel.banker._loaded)
        self.assertEqual(kernel.contiguous_mem.total_size_kb, 0)
        self.assertIsNone(kernel.paged_mem.pagesize)
        self.assertEqual(kernel.paged_mem.tlb_hits, 0)
        self.assertEqual(kernel.paged_mem.tlb_misses, 0)


if __name__ == "__main__":
    unittest.main()
