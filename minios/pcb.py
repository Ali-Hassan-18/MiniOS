"""Process Control Block, process states, and process table management for MiniOS."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from minios.errors import MiniOSError

CSV_HEADER = ["pid", "name", "arrival", "burst", "priority"]


class ProcessState(str, Enum):
    """Five-state process lifecycle model."""

    NEW = "NEW"
    READY = "READY"
    RUNNING = "RUNNING"
    WAITING = "WAITING"
    TERMINATED = "TERMINATED"

    def __str__(self) -> str:
        return self.value


VALID_TRANSITIONS: dict[ProcessState, set[ProcessState]] = {
    ProcessState.NEW: {ProcessState.READY, ProcessState.TERMINATED},
    ProcessState.READY: {ProcessState.RUNNING, ProcessState.TERMINATED},
    ProcessState.RUNNING: {
        ProcessState.READY,
        ProcessState.WAITING,
        ProcessState.TERMINATED,
    },
    ProcessState.WAITING: {ProcessState.READY, ProcessState.TERMINATED},
    ProcessState.TERMINATED: set(),
}


@dataclass
class PCB:
    """Process Control Block holding per-process scheduling and hierarchy metadata."""

    pid: int
    name: str
    state: ProcessState
    arrival: int
    burst: int
    remaining: int
    priority: int
    first_run_time: int = -1
    finish_time: int = -1
    parent_pid: int | None = None
    children: list[int] = field(default_factory=list)

    def clone(self) -> PCB:
        """Return an independent copy so simulations never mutate canonical templates."""
        # Lecture 4 (Ch. 3): Process Control Block & State Transitions
        return PCB(
            pid=self.pid,
            name=self.name,
            state=self.state,
            arrival=self.arrival,
            burst=self.burst,
            remaining=self.remaining,
            priority=self.priority,
            first_run_time=self.first_run_time,
            finish_time=self.finish_time,
            parent_pid=self.parent_pid,
            children=list(self.children),
        )


def _parse_int(raw: str, field_name: str, line_num: int, minimum: int) -> int:
    """Parse an integer CSV field and validate its lower bound."""
    # Lecture 4 (Ch. 3): Process Control Block & Workload Initialization
    cleaned = raw.strip()
    if not cleaned:
        raise MiniOSError("INVALID_CSV", f"Line {line_num}: missing '{field_name}' value")
    try:
        value = int(cleaned)
    except ValueError as exc:
        raise MiniOSError(
            "INVALID_CSV",
            f"Line {line_num}: '{field_name}' must be an integer, got {raw!r}",
        ) from exc
    if value < minimum:
        bound_desc = "positive (> 0)" if minimum == 1 else f">= {minimum}"
        raise MiniOSError(
            "INVALID_CSV",
            f"Line {line_num}: '{field_name}' must be {bound_desc}, got {value}",
        )
    return value


def _validate_int_arg(value: int, field_name: str, minimum: int) -> int:
    """Validate an integer argument passed to ProcessTable APIs."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise MiniOSError("INVALID_ARG", f"'{field_name}' must be an integer")
    if value < minimum:
        bound_desc = "positive (> 0)" if minimum == 1 else f">= {minimum}"
        raise MiniOSError("INVALID_ARG", f"'{field_name}' must be {bound_desc}, got {value}")
    return value


class ProcessTable:
    """Manages PCBs, process lifecycle transitions, workload loading, and formatting."""

    def __init__(self) -> None:
        self._pcbs: dict[int, PCB] = {}
        self._next_pid: int = 1
        self.transition_log: list[str] = []

    def reset(self) -> None:
        """Clear all PCBs, reset PID allocation, and clear transition logs."""
        self._pcbs.clear()
        self._next_pid = 1
        self.transition_log.clear()

    def get(self, pid: int) -> PCB:
        """Return the PCB for a given PID or raise MiniOSError if missing."""
        pcb = self._pcbs.get(pid)
        if pcb is None:
            raise MiniOSError("PROC_NOT_FOUND", f"Process with PID {pid} not found")
        return pcb

    def get_all(self) -> list[PCB]:
        """Return all PCBs currently in the table in insertion order."""
        return list(self._pcbs.values())

    def clone_all(self) -> list[PCB]:
        """Return cloned PCBs suitable for non-destructive simulation runs."""
        return [pcb.clone() for pcb in self._pcbs.values()]

    def transition(self, pid: int, new_state: ProcessState, tick: int = 0) -> PCB:
        """Transition a process to a new state and append an entry to transition_log."""
        # Lecture 4 (Ch. 3): Process Control Block & State Transitions
        pcb = self.get(pid)
        old_state = pcb.state
        if new_state not in VALID_TRANSITIONS[old_state]:
            raise MiniOSError(
                "INVALID_TRANSITION",
                f"Cannot transition PID {pid} from {old_state.value} to {new_state.value}",
            )
        pcb.state = new_state
        if new_state == ProcessState.RUNNING and pcb.first_run_time == -1:
            pcb.first_run_time = tick
        if new_state == ProcessState.TERMINATED and pcb.finish_time == -1:
            pcb.finish_time = tick
        self.transition_log.append(
            f"tick {tick}: {pcb.name} (PID {pcb.pid}) {old_state.value} -> {new_state.value}"
        )
        return pcb

    def load_csv(self, filepath: str | Path) -> list[PCB]:
        """Load and validate a workload CSV file into the process table."""
        # Lecture 4 (Ch. 3): Process Control Block & Workload Loading
        path = Path(filepath)
        if not path.is_file():
            raise MiniOSError("FILE_NOT_FOUND", f"Workload file not found: {filepath}")

        try:
            content = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise MiniOSError("IO_ERROR", f"Unable to read workload file: {exc}") from exc

        loaded = self._parse_csv_content(content)
        self.reset()
        for pcb in loaded:
            self._pcbs[pcb.pid] = pcb
        self._next_pid = max(pcb.pid for pcb in loaded) + 1
        return loaded

    def _parse_csv_content(self, content: str) -> list[PCB]:
        """Parse and validate CSV text into a list of canonical PCBs."""
        # Lecture 4 (Ch. 3): Process Control Block & Workload Validation
        rows = list(csv.reader(content.splitlines()))
        if not rows:
            raise MiniOSError("INVALID_CSV", "CSV file is empty")

        header = [col.strip() for col in rows[0]]
        if header != CSV_HEADER:
            raise MiniOSError(
                "INVALID_CSV",
                f"Expected CSV header {','.join(CSV_HEADER)}, got {','.join(header)}",
            )

        loaded: list[PCB] = []
        seen_pids: set[int] = set()
        for line_num, row in enumerate(rows[1:], start=2):
            if not row or all(not cell.strip() for cell in row):
                continue
            pcb = self._parse_csv_row(row, line_num, seen_pids)
            loaded.append(pcb)

        if not loaded:
            raise MiniOSError("INVALID_CSV", "CSV contains header only and no process rows")
        return loaded

    def _parse_csv_row(self, row: list[str], line_num: int, seen_pids: set[int]) -> PCB:
        """Validate one CSV row and construct its PCB."""
        # Lecture 4 (Ch. 3): Process Control Block & Workload Validation
        if len(row) != len(CSV_HEADER):
            raise MiniOSError(
                "INVALID_CSV",
                f"Line {line_num}: expected {len(CSV_HEADER)} columns, got {len(row)}",
            )
        pid = _parse_int(row[0], "pid", line_num, minimum=1)
        if pid in seen_pids:
            raise MiniOSError("DUPLICATE_PID", f"Line {line_num}: duplicate PID {pid}")
        seen_pids.add(pid)

        name = row[1].strip()
        if not name:
            raise MiniOSError("INVALID_CSV", f"Line {line_num}: process name cannot be empty")

        arrival = _parse_int(row[2], "arrival", line_num, minimum=0)
        burst = _parse_int(row[3], "burst", line_num, minimum=1)
        priority = _parse_int(row[4], "priority", line_num, minimum=0)
        return PCB(
            pid=pid,
            name=name,
            state=ProcessState.NEW,
            arrival=arrival,
            burst=burst,
            remaining=burst,
            priority=priority,
        )

    def spawn(
        self,
        name: str,
        arrival: int = 0,
        burst: int = 1,
        priority: int = 0,
        tick: int = 0,
    ) -> PCB:
        """Create a new PCB, admit it from NEW to READY, and return it."""
        # Lecture 4 (Ch. 3): Process Creation & Admission (NEW -> READY)
        cleaned_name = name.strip() if isinstance(name, str) else ""
        if not cleaned_name:
            raise MiniOSError("INVALID_ARG", "Process name must be a non-empty string")

        valid_arrival = _validate_int_arg(arrival, "arrival", minimum=0)
        valid_burst = _validate_int_arg(burst, "burst", minimum=1)
        valid_priority = _validate_int_arg(priority, "priority", minimum=0)
        valid_tick = _validate_int_arg(tick, "tick", minimum=0)

        pid = self._next_pid
        self._next_pid += 1
        pcb = PCB(
            pid=pid,
            name=cleaned_name,
            state=ProcessState.NEW,
            arrival=valid_arrival,
            burst=valid_burst,
            remaining=valid_burst,
            priority=valid_priority,
        )
        self._pcbs[pid] = pcb
        self.transition(pid, ProcessState.READY, tick=valid_tick)
        return pcb

    def kill(self, pid: int, tick: int = 0) -> PCB:
        """Terminate an existing non-terminated process and log the transition."""
        # Lecture 4 (Ch. 3): Process Termination & State Transition
        _validate_int_arg(pid, "pid", minimum=1)
        _validate_int_arg(tick, "tick", minimum=0)
        pcb = self.get(pid)
        if pcb.state == ProcessState.TERMINATED:
            raise MiniOSError("INVALID_STATE", f"Process PID {pid} is already terminated")
        return self.transition(pid, ProcessState.TERMINATED, tick=tick)

    def fork(self, pid: int, tick: int = 0) -> PCB:
        """Create a child PCB duplicating parent attributes and link parent/child PIDs."""
        # Lecture 4 (Ch. 3): Process Creation via fork() & Process Hierarchy
        _validate_int_arg(pid, "pid", minimum=1)
        _validate_int_arg(tick, "tick", minimum=0)
        parent = self.get(pid)
        if parent.state == ProcessState.TERMINATED:
            raise MiniOSError("INVALID_STATE", f"Cannot fork terminated process PID {pid}")

        child_pid = self._next_pid
        self._next_pid += 1
        child = PCB(
            pid=child_pid,
            name=parent.name,
            state=ProcessState.NEW,
            arrival=parent.arrival,
            burst=parent.burst,
            remaining=parent.remaining,
            priority=parent.priority,
            parent_pid=parent.pid,
        )
        parent.children.append(child_pid)
        self._pcbs[child_pid] = child
        self.transition(child_pid, ProcessState.READY, tick=tick)
        return child

    def format_ps(self) -> str:
        """Return an aligned table summarizing all PCBs in the process table."""
        # Lecture 4 (Ch. 3): Process Table Inspection (ps)
        if not self._pcbs:
            return "No processes in process table."

        headers = [
            "PID",
            "NAME",
            "STATE",
            "ARRIVAL",
            "BURST",
            "REMAINING",
            "PRIORITY",
            "FIRST_RUN",
            "FINISH",
            "PPID",
        ]
        rows: list[list[str]] = []
        for pcb in self._pcbs.values():
            first_run_str = "-" if pcb.first_run_time == -1 else str(pcb.first_run_time)
            finish_str = "-" if pcb.finish_time == -1 else str(pcb.finish_time)
            ppid_str = "-" if pcb.parent_pid is None else str(pcb.parent_pid)
            rows.append(
                [
                    str(pcb.pid),
                    pcb.name,
                    pcb.state.value,
                    str(pcb.arrival),
                    str(pcb.burst),
                    str(pcb.remaining),
                    str(pcb.priority),
                    first_run_str,
                    finish_str,
                    ppid_str,
                ]
            )

        widths = [
            max(len(headers[i]), *(len(row[i]) for row in rows))
            for i in range(len(headers))
        ]
        header_line = "  ".join(headers[i].ljust(widths[i]) for i in range(len(headers)))
        sep_line = "  ".join("-" * widths[i] for i in range(len(headers)))
        body_lines = [
            "  ".join(row[i].ljust(widths[i]) for i in range(len(headers)))
            for row in rows
        ]
        return "\n".join([header_line, sep_line, *body_lines])

    def format_tree(self) -> str:
        """Return an ASCII hierarchy tree of processes (ps --tree)."""
        # Lecture 4 (Ch. 3): Process Hierarchy Tree (Parent-Child Relationships)
        if not self._pcbs:
            return "No processes in process table."

        roots = [
            pcb
            for pcb in self._pcbs.values()
            if pcb.parent_pid is None or pcb.parent_pid not in self._pcbs
        ]
        lines: list[str] = []
        for root in roots:
            lines.append(f"{root.name} (PID {root.pid}, {root.state.value})")
            self._append_tree_children(root, "", lines)
        return "\n".join(lines)

    def _append_tree_children(self, parent: PCB, prefix: str, lines: list[str]) -> None:
        """Recursively render ASCII branches for child processes."""
        # Lecture 4 (Ch. 3): Process Hierarchy Tree Traversal
        valid_children = [
            self._pcbs[cid] for cid in parent.children if cid in self._pcbs
        ]
        for idx, child in enumerate(valid_children):
            is_last = idx == len(valid_children) - 1
            branch = "`-- " if is_last else "|-- "
            lines.append(f"{prefix}{branch}{child.name} (PID {child.pid}, {child.state.value})")
            child_prefix = prefix + ("    " if is_last else "|   ")
            self._append_tree_children(child, child_prefix, lines)

    def format_log(self) -> str:
        """Return the chronological state transition log."""
        if not self.transition_log:
            return "No state transitions recorded."
        return "\n".join(self.transition_log)
