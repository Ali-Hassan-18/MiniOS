"""M3: Deadlock avoidance (Banker's Algorithm) and deadlock detection."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


class BankerError(ValueError):
    """Raised on malformed input, invalid PID/vector sizes, or unloaded state."""


@dataclass(frozen=True)
class DeadlockReport:
    """Structured result of deadlock detection and Wait-For Graph analysis."""

    deadlocked: list[int]
    is_deadlocked: bool
    wait_for_graph: dict[int, list[int]]
    edges: list[tuple[int, int]]
    cycles: list[list[int]]
    formatted: str

    def __str__(self) -> str:
        return self.formatted


def _is_valid_int(value: object) -> bool:
    """Return True if value is an int and not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_int_vector(
    vec: Sequence[int],
    name: str,
    expected_len: int | None = None,
) -> list[int]:
    # Lecture 10-11 (Ch. 7): Resource Vector Validation for Deadlock Algorithms
    if isinstance(vec, (str, bytes)) or not isinstance(vec, Sequence):
        raise BankerError(f"{name} must be a sequence of non-negative integers")
    if len(vec) == 0:
        raise BankerError(f"{name} must not be empty")
    if expected_len is not None and len(vec) != expected_len:
        raise BankerError(
            f"{name} length {len(vec)} does not match expected {expected_len}"
        )
    result: list[int] = []
    for idx, val in enumerate(vec):
        if not _is_valid_int(val) or val < 0:
            raise BankerError(
                f"{name}[{idx}] must be a non-negative integer, got {val!r}"
            )
        result.append(val)
    return result


def _validate_matrix(
    mat: Sequence[Sequence[int]],
    name: str,
    expected_rows: int | None = None,
    expected_cols: int | None = None,
) -> list[list[int]]:
    # Lecture 10-11 (Ch. 7): Allocation / Max / Request Matrix Validation
    if isinstance(mat, (str, bytes)) or not isinstance(mat, Sequence):
        raise BankerError(f"{name} must be a 2D sequence of non-negative integers")
    if len(mat) == 0:
        raise BankerError(f"{name} must contain at least one process row")
    if expected_rows is not None and len(mat) != expected_rows:
        raise BankerError(
            f"{name} row count {len(mat)} does not match expected {expected_rows}"
        )
    cols = expected_cols
    rows: list[list[int]] = []
    for r_idx, row in enumerate(mat):
        parsed = _validate_int_vector(row, f"{name}[{r_idx}]", expected_len=cols)
        if cols is None:
            cols = len(parsed)
        rows.append(parsed)
    return rows


def _parse_int_tokens(tokens: list[str], context: str) -> list[int]:
    """Parse whitespace-separated string tokens into non-negative integers."""
    if not tokens:
        raise BankerError(f"Empty numeric row in {context}")
    values: list[int] = []
    for tok in tokens:
        try:
            val = int(tok)
        except ValueError as exc:
            raise BankerError(f"Non-integer token {tok!r} in {context}") from exc
        if val < 0:
            raise BankerError(f"Negative value {val} not allowed in {context}")
        values.append(val)
    return values


def _find_cycles(graph: dict[int, list[int]]) -> list[list[int]]:
    # Lecture 10-11 (Ch. 7): Wait-For Graph Cycle Detection (DFS)
    cycles: list[list[int]] = []
    seen_keys: set[tuple[int, ...]] = set()

    def dfs(start: int, current: int, path: list[int], visited: set[int]) -> None:
        for nxt in graph.get(current, []):
            if nxt == start:
                min_pos = min(range(len(path)), key=lambda idx: path[idx])
                canonical = tuple(path[min_pos:] + path[:min_pos])
                if canonical not in seen_keys:
                    seen_keys.add(canonical)
                    cycles.append(path[:] + [start])
            elif nxt not in visited and nxt > start:
                visited.add(nxt)
                path.append(nxt)
                dfs(start, nxt, path, visited)
                path.pop()
                visited.remove(nxt)

    for node in sorted(graph):
        dfs(node, node, [node], {node})
    return cycles


class BankerManager:
    """Implements Banker's Algorithm (avoidance) and Deadlock Detection."""

    def __init__(self) -> None:
        self.available: list[int] = []
        self.allocation: list[list[int]] = []
        self.max_matrix: list[list[int]] = []
        self.need: list[list[int]] = []
        self._loaded: bool = False

    @property
    def num_processes(self) -> int:
        """Return number of processes in the loaded state."""
        return len(self.allocation)

    @property
    def num_resources(self) -> int:
        """Return number of resource types in the loaded state."""
        return len(self.available)

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            raise BankerError("No banker state loaded; call load_file() or load_matrices() first")

    def load_matrices(
        self,
        available: Sequence[int],
        allocation: Sequence[Sequence[int]],
        max_matrix: Sequence[Sequence[int]],
    ) -> None:
        # Lecture 10-11 (Ch. 7): Banker's State Initialization & Need = Max - Allocation
        avail = _validate_int_vector(available, "available")
        m = len(avail)
        alloc = _validate_matrix(allocation, "allocation", expected_cols=m)
        n = len(alloc)
        max_mat = _validate_matrix(
            max_matrix, "max", expected_rows=n, expected_cols=m
        )

        need: list[list[int]] = []
        for i in range(n):
            row_need: list[int] = []
            for j in range(m):
                diff = max_mat[i][j] - alloc[i][j]
                if diff < 0:
                    raise BankerError(
                        f"Allocation exceeds Max at P{i} R{j}: "
                        f"alloc={alloc[i][j]} > max={max_mat[i][j]}"
                    )
                row_need.append(diff)
            need.append(row_need)

        self.available = avail
        self.allocation = alloc
        self.max_matrix = max_mat
        self.need = need
        self._loaded = True

    def load_file(self, filepath: str | Path) -> None:
        # Lecture 10-11 (Ch. 7): Banker's Workload Parser & Validation
        path = Path(filepath)
        try:
            content = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise BankerError(f"Failed to read banker file {filepath!r}: {exc}") from exc

        available: list[int] | None = None
        allocation: list[list[int]] = []
        max_matrix: list[list[int]] = []
        section: str | None = None
        seen_sections: set[str] = set()

        for line_no, raw_line in enumerate(content.splitlines(), start=1):
            line = raw_line.split("#", 1)[0].strip()
            if not line:
                continue
            tokens = line.split()
            head = tokens[0].lower().rstrip(":")

            if head == "available":
                if "available" in seen_sections:
                    raise BankerError(f"Duplicate 'available' section at line {line_no}")
                seen_sections.add("available")
                if len(tokens) > 1:
                    available = _parse_int_tokens(tokens[1:], f"line {line_no} (available)")
                    section = None
                else:
                    section = "available"
            elif head in ("allocation", "max"):
                if head in seen_sections:
                    raise BankerError(f"Duplicate '{head}' section at line {line_no}")
                if len(tokens) > 1:
                    raise BankerError(
                        f"Unexpected tokens on '{head}' header at line {line_no}"
                    )
                seen_sections.add(head)
                section = head
            elif section == "available":
                if available is not None:
                    raise BankerError(f"Unexpected extra row in 'available' at line {line_no}")
                available = _parse_int_tokens(tokens, f"line {line_no} (available)")
                section = None
            elif section == "allocation":
                allocation.append(_parse_int_tokens(tokens, f"line {line_no} (allocation)"))
            elif section == "max":
                max_matrix.append(_parse_int_tokens(tokens, f"line {line_no} (max)"))
            else:
                raise BankerError(f"Unexpected content before section header at line {line_no}: {line!r}")

        if available is None or "allocation" not in seen_sections or "max" not in seen_sections:
            raise BankerError("Banker file must define 'available', 'allocation', and 'max' sections")

        self.load_matrices(available, allocation, max_matrix)

    def format_need(self) -> str:
        # Lecture 10-11 (Ch. 7): Need Matrix Display (Need = Max - Allocation)
        self._ensure_loaded()
        n, m = self.num_processes, self.num_resources
        col_w = max(
            4,
            max((len(str(val)) for row in self.need for val in row), default=1) + 1,
        )
        res_headers = "".join(f"{f'R{j}':>{col_w}}" for j in range(m))
        header = f"{'Proc':<5}|{res_headers}"
        sep = f"{'-' * 5}+{'-' * (len(header) - 6)}"
        lines = [
            f"Need Matrix ({n} processes, {m} resources):",
            header,
            sep,
        ]
        for i, row in enumerate(self.need):
            vals = "".join(f"{val:>{col_w}}" for val in row)
            lines.append(f"{f'P{i}':<5}|{vals}")
        lines.append(f"Available: [{' '.join(str(x) for x in self.available)}]")
        return "\n".join(lines)

    def check_safety(self) -> tuple[bool, list[int]]:
        # Lecture 10-11 (Ch. 7): Banker's Safety Algorithm
        self._ensure_loaded()
        n = self.num_processes
        m = self.num_resources
        work = self.available[:]
        finish = [False] * n
        sequence: list[int] = []

        while len(sequence) < n:
            progressed = False
            for i in range(n):
                if not finish[i] and all(self.need[i][j] <= work[j] for j in range(m)):
                    for j in range(m):
                        work[j] += self.allocation[i][j]
                    finish[i] = True
                    sequence.append(i)
                    progressed = True
            if not progressed:
                break

        if all(finish):
            return True, sequence
        return False, []

    def format_safety(self, result: tuple[bool, list[int]] | None = None) -> str:
        """Format safety algorithm outcome as `SAFE: <P1,...>` or `UNSAFE`."""
        is_safe, sequence = self.check_safety() if result is None else result
        if is_safe:
            names = ",".join(f"P{pid}" for pid in sequence)
            return f"SAFE: <{names}>"
        return "UNSAFE"

    def request_resources(self, pid: int, req: Sequence[int]) -> str:
        # Lecture 10-11 (Ch. 7): Banker's Resource-Request Algorithm
        self._ensure_loaded()
        if not _is_valid_int(pid) or pid < 0 or pid >= self.num_processes:
            raise BankerError(
                f"Invalid PID {pid!r}; expected integer in range 0..{self.num_processes - 1}"
            )
        request = _validate_int_vector(req, "request", expected_len=self.num_resources)

        for j in range(self.num_resources):
            if request[j] > self.need[pid][j]:
                return "DENIED (exceeds need)"

        for j in range(self.num_resources):
            if request[j] > self.available[j]:
                return "DENIED (insufficient available)"

        # Trial allocation
        for j in range(self.num_resources):
            self.available[j] -= request[j]
            self.allocation[pid][j] += request[j]
            self.need[pid][j] -= request[j]

        is_safe, _ = self.check_safety()
        if is_safe:
            return "GRANTED"

        # Roll back unsafe trial allocation
        for j in range(self.num_resources):
            self.available[j] += request[j]
            self.allocation[pid][j] -= request[j]
            self.need[pid][j] += request[j]
        return "DENIED (unsafe state)"

    def detect_deadlock(
        self,
        allocation: Sequence[Sequence[int]] | None = None,
        request: Sequence[Sequence[int]] | None = None,
        available: Sequence[int] | None = None,
    ) -> DeadlockReport:
        # Lecture 10-11 (Ch. 7): Deadlock Detection Algorithm & Wait-For Graph
        if allocation is None or request is None or available is None:
            self._ensure_loaded()

        avail = (
            self.available[:]
            if available is None
            else _validate_int_vector(available, "available")
        )
        m = len(avail)
        alloc = (
            [row[:] for row in self.allocation]
            if allocation is None
            else _validate_matrix(allocation, "allocation", expected_cols=m)
        )
        n = len(alloc)
        req = (
            [row[:] for row in self.need]
            if request is None
            else _validate_matrix(request, "request", expected_rows=n, expected_cols=m)
        )

        work = avail[:]
        finish = [all(alloc[i][j] == 0 for j in range(m)) for i in range(n)]

        while True:
            progressed = False
            for i in range(n):
                if not finish[i] and all(req[i][j] <= work[j] for j in range(m)):
                    for j in range(m):
                        work[j] += alloc[i][j]
                    finish[i] = True
                    progressed = True
            if not progressed:
                break

        deadlocked = [i for i in range(n) if not finish[i]]
        deadlocked_set = set(deadlocked)

        # Build Wait-For Graph: edge Pi -> Pj if Pi is blocked on resource r held by Pj
        wfg: dict[int, list[int]] = {i: [] for i in range(n)}
        edges: list[tuple[int, int]] = []
        for i in deadlocked:
            targets: set[int] = set()
            for r in range(m):
                if req[i][r] > work[r]:
                    for j in range(n):
                        if j != i and alloc[j][r] > 0:
                            targets.add(j)
            wfg[i] = sorted(targets)
            for j in wfg[i]:
                edges.append((i, j))

        cycles = _find_cycles({i: wfg[i] for i in deadlocked_set}) if deadlocked else []
        formatted = self._format_deadlock_report(deadlocked, wfg, edges, cycles)
        return DeadlockReport(
            deadlocked=deadlocked,
            is_deadlocked=bool(deadlocked),
            wait_for_graph=wfg,
            edges=edges,
            cycles=cycles,
            formatted=formatted,
        )

    def _format_deadlock_report(
        self,
        deadlocked: list[int],
        wfg: dict[int, list[int]],
        edges: list[tuple[int, int]],
        cycles: list[list[int]],
    ) -> str:
        # Lecture 10-11 (Ch. 7): Deadlock Detection & Wait-For Graph Formatting
        if not deadlocked:
            return "NO DEADLOCK: all processes can finish\nWait-For Graph: (no cycles)"

        proc_list = ", ".join(f"P{pid}" for pid in deadlocked)
        lines = [f"DEADLOCK DETECTED: {proc_list}", "Wait-For Graph:"]
        if edges:
            for src in sorted(wfg):
                if wfg[src]:
                    targets = ", ".join(f"P{dst}" for dst in wfg[src])
                    lines.append(f"  P{src} -> {targets}")
        else:
            lines.append("  (no inter-process wait edges)")

        if cycles:
            lines.append("Cycles:")
            for cyc in cycles:
                lines.append("  " + " -> ".join(f"P{pid}" for pid in cyc))
        return "\n".join(lines)

    def detect(
        self,
        allocation: Sequence[Sequence[int]] | None = None,
        request: Sequence[Sequence[int]] | None = None,
        available: Sequence[int] | None = None,
    ) -> str:
        """Convenience wrapper returning the formatted deadlock detection report."""
        return self.detect_deadlock(
            allocation=allocation,
            request=request,
            available=available,
        ).formatted
