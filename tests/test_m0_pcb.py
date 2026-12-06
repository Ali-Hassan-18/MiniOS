"""Unit tests for M0: MiniOSError, CommandResult, PCB, ProcessTable, and sample.csv."""

from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

from minios.errors import CommandResult, MiniOSError
from minios.pcb import PCB, ProcessState, ProcessTable

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_CSV = REPO_ROOT / "workloads" / "sample.csv"


class TestErrors(unittest.TestCase):
    """Verify MiniOSError and CommandResult formatting and helpers."""

    def test_minios_error_attributes_and_formatting(self) -> None:
        err = MiniOSError("BAD_PID", "Process 99 does not exist")
        self.assertEqual(err.code, "BAD_PID")
        self.assertEqual(err.message, "Process 99 does not exist")
        self.assertEqual(str(err), "ERR BAD_PID: Process 99 does not exist")
        self.assertEqual(err.format(), "ERR BAD_PID: Process 99 does not exist")

    def test_command_result_defaults_and_factories(self) -> None:
        ok = CommandResult(success=True, output="hello")
        self.assertTrue(ok.success)
        self.assertEqual(ok.output, "hello")
        self.assertEqual(ok.error_code, "")
        self.assertEqual(ok.error_msg, "")
        self.assertEqual(ok.format(), "hello")

        ok_factory = CommandResult.ok("ready")
        self.assertTrue(ok_factory.success)
        self.assertEqual(ok_factory.format(), "ready")

        err_res = CommandResult.error("INVALID_ARG", "bad flag")
        self.assertFalse(err_res.success)
        self.assertEqual(err_res.format(), "ERR INVALID_ARG: bad flag")

        from_exc = CommandResult.from_exception(MiniOSError("FILE_NOT_FOUND", "missing.csv"))
        self.assertFalse(from_exc.success)
        self.assertEqual(from_exc.format(), "ERR FILE_NOT_FOUND: missing.csv")


class TestPCB(unittest.TestCase):
    """Verify ProcessState enum and PCB dataclass defaults and cloning."""

    def test_process_state_enum_values(self) -> None:
        self.assertEqual(
            [state.value for state in ProcessState],
            ["NEW", "READY", "RUNNING", "WAITING", "TERMINATED"],
        )
        self.assertEqual(str(ProcessState.READY), "READY")

    def test_pcb_defaults_and_clone_isolation(self) -> None:
        # Lecture 4 (Ch. 3): Process Control Block & Template Cloning
        original = PCB(
            pid=1,
            name="P1",
            state=ProcessState.NEW,
            arrival=0,
            burst=5,
            remaining=5,
            priority=2,
            children=[2, 3],
        )
        self.assertEqual(original.first_run_time, -1)
        self.assertEqual(original.finish_time, -1)
        self.assertIsNone(original.parent_pid)

        cloned = original.clone()
        self.assertIsNot(cloned, original)
        self.assertEqual(cloned, original)

        cloned.state = ProcessState.RUNNING
        cloned.remaining = 2
        cloned.first_run_time = 0
        cloned.finish_time = 5
        cloned.children.append(4)

        self.assertEqual(original.state, ProcessState.NEW)
        self.assertEqual(original.remaining, 5)
        self.assertEqual(original.first_run_time, -1)
        self.assertEqual(original.finish_time, -1)
        self.assertEqual(original.children, [2, 3])


class TestProcessTable(unittest.TestCase):
    """Verify ProcessTable workload loading, lifecycle ops, and formatting."""

    def test_load_sample_csv(self) -> None:
        # Lecture 4 (Ch. 3): Process Control Block & Workload Loading
        table = ProcessTable()
        loaded = table.load_csv(SAMPLE_CSV)
        self.assertEqual(len(loaded), 4)
        self.assertEqual([p.pid for p in loaded], [1, 2, 3, 4])
        self.assertEqual([p.name for p in loaded], ["P1", "P2", "P3", "P4"])
        self.assertEqual([p.arrival for p in loaded], [0, 1, 2, 3])
        self.assertEqual([p.burst for p in loaded], [5, 3, 8, 6])
        self.assertEqual([p.remaining for p in loaded], [5, 3, 8, 6])
        self.assertEqual([p.priority for p in loaded], [2, 1, 4, 3])
        self.assertTrue(all(p.state == ProcessState.NEW for p in loaded))

        cloned = table.clone_all()
        cloned[0].remaining = 0
        self.assertEqual(table.get(1).remaining, 5)

    def test_load_csv_validation_errors(self) -> None:
        # Lecture 4 (Ch. 3): Workload Validation & Error Handling
        table = ProcessTable()
        with self.assertRaises(MiniOSError) as ctx:
            table.load_csv(REPO_ROOT / "workloads" / "does_not_exist.csv")
        self.assertEqual(ctx.exception.code, "FILE_NOT_FOUND")

        bad_cases = [
            "",
            "pid,name,arrival,burst\n1,P1,0,5\n",
            "pid,name,arrival,burst,priority\n",
            "pid,name,arrival,burst,priority\n0,P1,0,5,2\n",
            "pid,name,arrival,burst,priority\n1,P1,-1,5,2\n",
            "pid,name,arrival,burst,priority\n1,P1,0,0,2\n",
            "pid,name,arrival,burst,priority\n1,P1,0,5,-2\n",
            "pid,name,arrival,burst,priority\n1,,0,5,2\n",
            "pid,name,arrival,burst,priority\n1,P1,abc,5,2\n",
            "pid,name,arrival,burst,priority\n1,P1,0,5,2\n1,P2,1,3,1\n",
            "pid,name,arrival,burst,priority\n1,P1,0,5\n",
        ]
        for content in bad_cases:
            with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as tmp:
                tmp.write(content)
                tmp_path = Path(tmp.name)
            try:
                with self.assertRaises(MiniOSError):
                    table.load_csv(tmp_path)
            finally:
                tmp_path.unlink(missing_ok=True)

    def test_load_csv_preserves_existing_table_on_failure(self) -> None:
        table = ProcessTable()
        table.load_csv(SAMPLE_CSV)
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as tmp:
            tmp.write("wrong,header\n1,2\n")
            tmp_path = Path(tmp.name)
        try:
            with self.assertRaises(MiniOSError):
                table.load_csv(tmp_path)
            self.assertEqual(len(table.get_all()), 4)
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_spawn_transition_kill_and_reset(self) -> None:
        # Lecture 4 (Ch. 3): Process Lifecycle State Transitions
        table = ProcessTable()
        p1 = table.spawn("P1", arrival=0, burst=5, priority=2)
        self.assertEqual(p1.pid, 1)
        self.assertEqual(p1.state, ProcessState.READY)
        self.assertEqual(table.transition_log[0], "tick 0: P1 (PID 1) NEW -> READY")

        table.transition(p1.pid, ProcessState.RUNNING, tick=1)
        self.assertEqual(p1.first_run_time, 1)
        table.transition(p1.pid, ProcessState.WAITING, tick=2)
        table.transition(p1.pid, ProcessState.READY, tick=4)
        table.kill(p1.pid, tick=5)
        self.assertEqual(p1.state, ProcessState.TERMINATED)
        self.assertEqual(p1.first_run_time, 1)
        self.assertEqual(p1.finish_time, 5)
        self.assertEqual(
            table.transition_log[-1],
            "tick 5: P1 (PID 1) READY -> TERMINATED",
        )

        with self.assertRaises(MiniOSError) as ctx:
            table.kill(p1.pid, tick=6)
        self.assertEqual(ctx.exception.code, "INVALID_STATE")

        with self.assertRaises(MiniOSError):
            table.transition(p1.pid, ProcessState.READY, tick=6)

        table.reset()
        self.assertEqual(table.get_all(), [])
        self.assertEqual(table.transition_log, [])
        p_new = table.spawn("Fresh", arrival=0, burst=2, priority=1)
        self.assertEqual(p_new.pid, 1)

    def test_invalid_transitions_and_spawn_validation(self) -> None:
        table = ProcessTable()
        p1 = table.spawn("P1", arrival=0, burst=4, priority=1)
        with self.assertRaises(MiniOSError) as ctx:
            table.transition(p1.pid, ProcessState.WAITING, tick=1)
        self.assertEqual(ctx.exception.code, "INVALID_TRANSITION")

        with self.assertRaises(MiniOSError):
            table.spawn("   ", 0, 4, 1)
        with self.assertRaises(MiniOSError):
            table.spawn("BadBurst", 0, 0, 1)
        with self.assertRaises(MiniOSError):
            table.kill(999)

    def test_fork_and_formatting(self) -> None:
        # Lecture 4 (Ch. 3): Process Forking, ps Table, and Tree Rendering
        table = ProcessTable()
        parent = table.spawn("init", arrival=0, burst=10, priority=1)
        child1 = table.fork(parent.pid, tick=1)
        child2 = table.fork(parent.pid, tick=2)
        grandchild = table.fork(child1.pid, tick=3)

        self.assertEqual(child1.parent_pid, parent.pid)
        self.assertEqual(child2.parent_pid, parent.pid)
        self.assertEqual(grandchild.parent_pid, child1.pid)
        self.assertEqual(parent.children, [child1.pid, child2.pid])
        self.assertEqual(child1.children, [grandchild.pid])
        self.assertEqual(child1.burst, parent.burst)
        self.assertEqual(child1.priority, parent.priority)

        ps_out = table.format_ps()
        self.assertIn("PID", ps_out)
        self.assertIn("FIRST_RUN", ps_out)
        self.assertIn("FINISH", ps_out)
        self.assertIn("init", ps_out)
        self.assertIn("READY", ps_out)

        tree_out = table.format_tree()
        expected_tree = "\n".join(
            [
                "init (PID 1, READY)",
                "|-- init (PID 2, READY)",
                "|   `-- init (PID 4, READY)",
                "`-- init (PID 3, READY)",
            ]
        )
        self.assertEqual(tree_out, expected_tree)

        log_out = table.format_log()
        self.assertIn("tick 0: init (PID 1) NEW -> READY", log_out)
        self.assertIn("tick 3: init (PID 4) NEW -> READY", log_out)

        table.kill(child2.pid, tick=4)
        with self.assertRaises(MiniOSError):
            table.fork(child2.pid, tick=5)

    def test_empty_formatting_and_c8_compliance(self) -> None:
        # Lecture 4 (Ch. 3): Rule C8 Verification & Empty Table Formatting
        table = ProcessTable()
        self.assertEqual(table.format_ps(), "No processes in process table.")
        self.assertEqual(table.format_tree(), "No processes in process table.")
        self.assertEqual(table.format_log(), "No state transitions recorded.")

        for rel_path in ("minios/errors.py", "minios/pcb.py"):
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
