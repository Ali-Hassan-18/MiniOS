"""Unit tests for M0 Kernel Registry, Crash-Proof Shell, and CLI entry point."""

from __future__ import annotations

import ast
import builtins
import io
import shlex
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from minios.__main__ import main
import minios
from minios.kernel import MiniOSKernel
from minios.shell import MiniOSShell

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CSV = REPO_ROOT / "workloads" / "sample.csv"
BANKERS_TXT = REPO_ROOT / "workloads" / "bankers.txt"


class TestKernelCommands(unittest.TestCase):
    """Verify happy paths and structured error paths for every MiniOSKernel command."""

    def setUp(self) -> None:
        self.kernel = MiniOSKernel(seed=42)

    def test_m0_help_load_ps_spawn_fork_kill_log_reset_exit(self) -> None:
        # Lecture 2-4 (Ch. 2-3): Shell Commands, PCB Lifecycle & Fork Tree
        res_help = self.kernel.execute(["help"])
        self.assertTrue(res_help.success)
        self.assertIn("sched", res_help.output)
        self.assertIn("bankers", res_help.output)
        self.assertIn("pagerep", res_help.output)

        self.assertTrue(self.kernel.execute(["help", "ps"]).success)
        self.assertFalse(self.kernel.execute(["help", "nonexistent"]).success)
        self.assertEqual(self.kernel.execute(["help", "a", "b"]).error_code, "SYNTAX")

        res_load = self.kernel.execute(["load", str(SAMPLE_CSV)])
        self.assertTrue(res_load.success)
        self.assertIn("Loaded 4 processes", res_load.output)

        res_ps = self.kernel.execute(["ps"])
        self.assertTrue(res_ps.success)
        self.assertIn("P1", res_ps.output)
        self.assertIn("P4", res_ps.output)

        res_spawn = self.kernel.execute(["spawn", "Worker", "4", "7", "2"])
        self.assertTrue(res_spawn.success)
        self.assertIn("PID 5", res_spawn.output)

        res_fork = self.kernel.execute(["fork", "5"])
        self.assertTrue(res_fork.success)
        self.assertIn("child PID 6", res_fork.output)

        res_tree = self.kernel.execute(["ps", "--tree"])
        self.assertTrue(res_tree.success)
        self.assertIn("Worker (PID 5, READY)", res_tree.output)
        self.assertIn("`-- Worker (PID 6, READY)", res_tree.output)

        res_kill = self.kernel.execute(["kill", "6"])
        self.assertTrue(res_kill.success)
        self.assertIn("Killed PID 6", res_kill.output)

        res_log = self.kernel.execute(["log"])
        self.assertTrue(res_log.success)
        self.assertIn("READY -> TERMINATED", res_log.output)

        res_reset = self.kernel.execute(["reset"])
        self.assertTrue(res_reset.success)
        self.assertEqual(self.kernel.execute(["ps"]).output, "No processes in process table.")

        res_exit = self.kernel.execute(["exit"])
        self.assertTrue(res_exit.success)
        self.assertTrue(self.kernel.should_exit)

    def test_m0_error_paths(self) -> None:
        # Lecture 4 (Ch. 3): Recoverable Kernel Error Handling (C6)
        cases = [
            (["load"], "SYNTAX"),
            (["load", "does_not_exist.csv"], "FILE_NOT_FOUND"),
            (["ps", "--bad"], "SYNTAX"),
            (["spawn", "A", "0", "1"], "SYNTAX"),
            (["spawn", "A", "x", "1", "1"], "INVALID_ARG"),
            (["spawn", "A", "0", "0", "1"], "INVALID_ARG"),
            (["fork"], "SYNTAX"),
            (["fork", "abc"], "INVALID_ARG"),
            (["fork", "999"], "PROC_NOT_FOUND"),
            (["kill"], "SYNTAX"),
            (["kill", "abc"], "INVALID_ARG"),
            (["kill", "999"], "PROC_NOT_FOUND"),
            (["log", "extra"], "SYNTAX"),
            (["reset", "extra"], "SYNTAX"),
            (["exit", "extra"], "SYNTAX"),
            (["unknown_cmd"], "UNKNOWN_CMD"),
        ]
        for tokens, expected_code in cases:
            res = self.kernel.execute(tokens)
            self.assertFalse(res.success, msg=f"Expected failure for {tokens}")
            self.assertEqual(res.error_code, expected_code, msg=f"Tokens={tokens}")
            self.assertTrue(res.format().startswith(f"ERR {expected_code}: "))

    def test_m1_sched_happy_and_error_paths(self) -> None:
        # Lecture 6-7 (Ch. 5): CPU Scheduling CLI Dispatch & Validation
        empty_res = self.kernel.execute(["sched", "fcfs"])
        self.assertFalse(empty_res.success)
        self.assertEqual(empty_res.error_code, "EMPTY_WORKLOAD")

        self.assertTrue(self.kernel.execute(["load", str(SAMPLE_CSV)]).success)
        for cmd in (
            ["sched", "fcfs"],
            ["sched", "sjf"],
            ["sched", "srtf"],
            ["sched", "rr", "4"],
            ["sched", "priority", "--preempt", "--aging"],
            ["sched", "mlfq"],
            ["sched", "fcfs", "--animate"],
        ):
            res = self.kernel.execute(cmd)
            self.assertTrue(res.success, msg=f"Failed {cmd}: {res.format()}")
            self.assertIn("GANTT:", res.output)
            self.assertIn("AVG_WT=", res.output)

        bad_cases = [
            (["sched"], "SYNTAX"),
            (["sched", "rr"], "INVALID_QUANTUM"),
            (["sched", "rr", "0"], "INVALID_QUANTUM"),
            (["sched", "rr", "abc"], "INVALID_ARG"),
            (["sched", "bogus"], "INVALID_ALGO"),
            (["sched", "fcfs", "--bogus"], "SYNTAX"),
            (["sched", "fcfs", "1", "2"], "SYNTAX"),
        ]
        for tokens, code in bad_cases:
            res = self.kernel.execute(tokens)
            self.assertFalse(res.success, msg=f"Expected failure for {tokens}")
            self.assertEqual(res.error_code, code)

    def test_m2_sync_happy_and_error_paths(self) -> None:
        # Lecture 7-11 (Ch. 5 & 7): Synchronization Lab Kernel Command Dispatch
        res_bb = self.kernel.execute(["sync", "bounded-buffer", "1", "0.1"])
        self.assertTrue(res_bb.success, msg=res_bb.format())
        self.assertIn("Bounded-Buffer", res_bb.output)

        res_rw = self.kernel.execute(["sync", "readers-writers", "3", "0.1"])
        self.assertTrue(res_rw.success, msg=res_rw.format())
        self.assertIn("Readers-Writers", res_rw.output)

        res_phil = self.kernel.execute(["sync", "philosophers", "3", "0.1"])
        self.assertTrue(res_phil.success, msg=res_phil.format())
        self.assertIn("Dining Philosophers", res_phil.output)

        res_dl = self.kernel.execute(["sync", "philosophers", "3", "0.15", "--deadlock"])
        self.assertTrue(res_dl.success, msg=res_dl.format())
        self.assertIn("Wait-For Cycle:", res_dl.output)

        for tokens, code in (
            (["sync"], "SYNTAX"),
            (["sync", "unknown-problem"], "INVALID_ARG"),
            (["sync", "bounded-buffer", "abc"], "INVALID_ARG"),
            (["sync", "bounded-buffer", "1", "notfloat"], "INVALID_ARG"),
            (["sync", "bounded-buffer", "1", "0.1", "extra"], "SYNTAX"),
            (["sync", "bounded-buffer", "--unknown"], "SYNTAX"),
        ):
            res = self.kernel.execute(tokens)
            self.assertFalse(res.success)
            self.assertEqual(res.error_code, code)

    def test_m3_bankers_request_detect_happy_and_error(self) -> None:
        # Lecture 10-11 (Ch. 7): Banker's Avoidance & Deadlock Detection CLI
        self.assertEqual(self.kernel.execute(["detect"]).error_code, "BANKER_ERROR")
        self.assertEqual(self.kernel.execute(["request", "0", "1", "0", "0"]).error_code, "BANKER_ERROR")

        res_load = self.kernel.execute(["bankers", str(BANKERS_TXT)])
        self.assertTrue(res_load.success, msg=res_load.format())
        self.assertIn("Need Matrix", res_load.output)
        self.assertIn("SAFE: <P1,P3,P4,P0,P2>", res_load.output)

        self.assertEqual(self.kernel.execute(["request", "1", "1", "0", "2"]).output, "GRANTED")
        self.assertEqual(
            self.kernel.execute(["request", "4", "3", "3", "0"]).output,
            "DENIED (insufficient available)",
        )
        self.assertEqual(
            self.kernel.execute(["request", "0", "0", "2", "0"]).output,
            "DENIED (unsafe state)",
        )
        self.assertIn("NO DEADLOCK", self.kernel.execute(["detect"]).output)

        for tokens, code in (
            (["bankers"], "SYNTAX"),
            (["bankers", "missing_banker.txt"], "BANKER_ERROR"),
            (["request", "1"], "SYNTAX"),
            (["request", "abc", "1", "0", "2"], "INVALID_ARG"),
            (["request", "99", "1", "0", "2"], "BANKER_ERROR"),
            (["detect", "extra"], "SYNTAX"),
        ):
            res = self.kernel.execute(tokens)
            self.assertFalse(res.success)
            self.assertEqual(res.error_code, code)

    def test_m4_memory_and_paging_happy_and_error(self) -> None:
        # Lecture 12-16 (Ch. 8 & 9): Contiguous Memory, Paging, TLB & Page Replacement CLI
        self.assertEqual(self.kernel.execute(["mem"]).error_code, "INVALID_ARG")
        self.assertTrue(self.kernel.execute(["mem", "init", "1000"]).success)
        self.assertTrue(self.kernel.execute(["malloc", "1", "200", "first"]).success)
        self.assertTrue(self.kernel.execute(["malloc", "2", "300", "best"]).success)
        self.assertTrue(self.kernel.execute(["malloc", "3", "100", "worst"]).success)
        self.assertIn("External Fragmentation:", self.kernel.execute(["mem"]).output)
        self.assertTrue(self.kernel.execute(["free", "1"]).success)

        self.assertTrue(self.kernel.execute(["pagesize", "4096"]).success)
        self.assertTrue(self.kernel.execute(["pagetable", "1", "5", "2", "7", "1"]).success)
        self.assertEqual(
            self.kernel.execute(["translate", "1", "9000", "--tlb"]).output,
            "PAGE=2 OFFSET=808 FRAME=7 PHYSICAL=29480",
        )
        self.assertEqual(
            self.kernel.execute(["translate", "1", "16400"]).output,
            "INVALID: page beyond page table",
        )
        self.assertIn("misses=1", self.kernel.execute(["tlb"]).output)
        self.assertTrue(self.kernel.execute(["tlb", "reset"]).success)
        self.assertIn("hits=0, misses=0", self.kernel.execute(["tlb"]).output)

        for algo in ("fifo", "lru", "opt"):
            res = self.kernel.execute(["pagerep", algo, "3", "7", "0", "1", "2", "0", "3"])
            self.assertTrue(res.success)
            self.assertIn("Page Faults:", res.output)

        res_belady = self.kernel.execute(["pagerep", "belady"])
        self.assertTrue(res_belady.success)
        self.assertIn("Belady's Anomaly (OBSERVED)", res_belady.output)

        for tokens, code in (
            (["mem", "bad"], "SYNTAX"),
            (["mem", "init", "0"], "INVALID_ARG"),
            (["malloc", "1", "10"], "SYNTAX"),
            (["malloc", "2", "10", "badfit"], "INVALID_ARG"),
            (["free", "999"], "INVALID_ARG"),
            (["pagesize", "0"], "INVALID_ARG"),
            (["pagetable", "1"], "SYNTAX"),
            (["translate", "1", "100", "--bad"], "SYNTAX"),
            (["tlb", "bogus"], "SYNTAX"),
            (["pagerep"], "SYNTAX"),
            (["pagerep", "bad", "3", "1", "2"], "INVALID_ARG"),
            (["pagerep", "fifo", "3"], "SYNTAX"),
        ):
            res = self.kernel.execute(tokens)
            self.assertFalse(res.success, msg=f"Expected failure for {tokens}")
            self.assertEqual(res.error_code, code, msg=f"Tokens={tokens}")

    def test_m5_probe_and_m6_bench_dispatch(self) -> None:
        # Lecture 5-6 (Ch. 5): Kernel Probe & Benchmark Command Dispatch
        with patch("minios.kernel.run_probe", return_value="PROBE SUMMARY") as mock_probe:
            res = self.kernel.execute(
                ["probe", "--no-pin", "--duration", "0.5", "--policy", "SCHED_BATCH", "--compare-cores"]
            )
            self.assertTrue(res.success)
            self.assertEqual(res.output, "PROBE SUMMARY")
            mock_probe.assert_called_once_with(
                duration=0.5,
                pin_core=False,
                policy="SCHED_BATCH",
                compare_cores=True,
                print_summary=False,
            )

        self.assertEqual(self.kernel.execute(["probe", "--bad"]).error_code, "SYNTAX")
        self.assertEqual(self.kernel.execute(["probe", "--duration", "abc"]).error_code, "INVALID_ARG")
        self.assertEqual(self.kernel.execute(["probe", "--duration", "0"]).error_code, "INVALID_ARG")
        self.assertEqual(self.kernel.execute(["probe", "--policy"]).error_code, "SYNTAX")

        # Verify clean ImportError handling when minios.bench is unavailable
        real_import = builtins.__import__

        def fake_import(name: str, *args: object, **kwargs: object) -> object:
            if name == "minios.bench":
                raise ImportError("missing bench")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=fake_import):
            res_unavail = self.kernel.execute(["bench", "--seeds", "2", "--processes", "10"])
            self.assertFalse(res_unavail.success)
            self.assertEqual(res_unavail.error_code, "UNAVAILABLE")

        # Verify clean dispatch when minios.bench is importable
        class DummyBench:
            @staticmethod
            def run_benchmark(num_processes: int = 50, num_seeds: int = 10, base_seed: int = 0) -> str:
                return f"BENCH p={num_processes} s={num_seeds} seed={base_seed}"

        with (
            patch.dict(sys.modules, {"minios.bench": DummyBench}),
            patch.object(minios, "bench", DummyBench, create=True),
        ):
            res_bench = self.kernel.execute(["bench", "--seeds", "3", "--processes", "25"])
            self.assertTrue(res_bench.success)
            self.assertEqual(res_bench.output, "BENCH p=25 s=3 seed=42")

        self.assertEqual(self.kernel.execute(["bench", "--bad"]).error_code, "SYNTAX")
        self.assertEqual(self.kernel.execute(["bench", "--seeds", "0"]).error_code, "INVALID_ARG")
        self.assertEqual(self.kernel.execute(["bench", "--processes", "abc"]).error_code, "INVALID_ARG")


class TestCrashProofShellAndCLI(unittest.TestCase):
    """Verify MiniOSShell crash-proofing (C6), prompt (C7), script mode, and CLI entry point."""

    def test_shell_prompt_garbage_inputs_and_eof(self) -> None:
        # Lecture 2 (Ch. 2): Crash-Proof REPL Shell & Syntax Error Recovery (C6, C7)
        script_lines = "\n".join(
            [
                "",
                "   # full line comment",
                'spawn "unclosed quote 0 1 1',
                "spawn 'single_unclosed",
                "totally_invalid_command foo bar",
                "!@#$%^&*()",
                "spawn P1 0 5 1 # inline comment",
                "ps",
                "exit",
            ]
        ) + "\n"
        inp = io.StringIO(script_lines)
        out = io.StringIO()
        shell = MiniOSShell(input_stream=inp, output_stream=out)
        rc = shell.run_interactive()
        self.assertEqual(rc, 0)

        rendered = out.getvalue()
        self.assertIn("minios> ", rendered)
        self.assertIn("ERR SYNTAX:", rendered)
        self.assertIn("ERR UNKNOWN_CMD:", rendered)
        self.assertIn("Spawned P1 (PID 1, state=READY)", rendered)
        self.assertIn("Exiting MiniOS.", rendered)

        # Verify EOF (Ctrl-D) exits cleanly without raising
        eof_out = io.StringIO()
        eof_shell = MiniOSShell(input_stream=io.StringIO(""), output_stream=eof_out)
        self.assertEqual(eof_shell.run_interactive(), 0)
        self.assertTrue(eof_out.getvalue().startswith("minios> "))

    def test_run_script_ignores_comments_and_missing_file(self) -> None:
        # Lecture 2 (Ch. 2): Script Mode Execution & Missing Script Handling
        out = io.StringIO()
        shell = MiniOSShell(output_stream=out)
        missing_results = shell.run_script("/tmp/does_not_exist_minios_script.txt")
        self.assertEqual(len(missing_results), 1)
        self.assertFalse(missing_results[0].success)
        self.assertEqual(missing_results[0].error_code, "FILE_NOT_FOUND")
        self.assertIn("ERR FILE_NOT_FOUND:", out.getvalue())

        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tmp:
            tmp.write("# M0 script\n\nspawn Alpha 0 3 1\n# another comment\nps\n")
            tmp_path = Path(tmp.name)
        try:
            script_out = io.StringIO()
            script_shell = MiniOSShell(output_stream=script_out)
            results = script_shell.run_script(tmp_path)
            self.assertEqual(len(results), 2)
            self.assertTrue(all(r.success for r in results))
            self.assertIn("Alpha", script_out.getvalue())
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_cli_main_script_seed_probe_and_bench(self) -> None:
        # Lecture 2 (Ch. 2): CLI Entry Point `python3 -m minios` (C4)
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tmp:
            tmp.write(f"load {shlex.quote(str(SAMPLE_CSV))}\nsched fcfs\nexit\n")
            script_path = Path(tmp.name)
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "minios", "--seed", "7", "--script", str(script_path)],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertIn("GANTT: [0-P1-5] [5-P2-8] [8-P3-16] [16-P4-22]", proc.stdout)
            self.assertIn("AVG_WT=5.75", proc.stdout)
        finally:
            script_path.unlink(missing_ok=True)

        # Direct probe & bench subcommand routing via main()
        with patch("minios.kernel.run_probe", return_value="DIRECT PROBE OK"):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--seed", "5", "probe", "--no-pin", "--duration", "0.2"])
            self.assertEqual(rc, 0)
            self.assertIn("DIRECT PROBE OK", buf.getvalue())

        class DummyBench:
            @staticmethod
            def run_benchmark(num_processes: int = 50, num_seeds: int = 10, base_seed: int = 0) -> str:
                return f"DIRECT BENCH p={num_processes} s={num_seeds} seed={base_seed}"

        with (
            patch.dict(sys.modules, {"minios.bench": DummyBench}),
            patch.object(minios, "bench", DummyBench, create=True),
        ):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--seed", "11", "bench", "--seeds", "2", "--processes", "12"])
            self.assertEqual(rc, 0)
            self.assertIn("DIRECT BENCH p=12 s=2 seed=11", buf.getvalue())

    def test_c1_stdlib_only_and_c8_lecture_comments(self) -> None:
        # Lecture 2 (Ch. 2): Code Quality Verification (C1 stdlib only & C8 Lecture comments)
        owned_files = ("minios/kernel.py", "minios/shell.py", "minios/__main__.py")
        stdlib_names = sys.stdlib_module_names
        for rel_path in owned_files:
            source = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
            lines = source.splitlines()
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertTrue(
                            top == "minios" or top in stdlib_names,
                            f"{rel_path}: non-stdlib import {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertTrue(
                        top == "minios" or top in stdlib_names,
                        f"{rel_path}: non-stdlib from-import {node.module}",
                    )
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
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
