"""Discrete-time CPU scheduling simulation engine and metrics for MiniOS (M1)."""

from __future__ import annotations

import sys
import time
from collections import deque
from dataclasses import dataclass
from typing import Sequence, TextIO

from minios.errors import MiniOSError
from minios.pcb import PCB, ProcessState

SUPPORTED_ALGORITHMS: tuple[str, ...] = (
    "fcfs",
    "sjf",
    "srtf",
    "rr",
    "priority",
    "mlfq",
)
MLFQ_QUANTA: tuple[int | None, ...] = (4, 8, None)
DEFAULT_PRIORITY_AGING_INTERVAL = 4
DEFAULT_MLFQ_AGING_INTERVAL = 20


@dataclass
class ProcessMetrics:
    """Per-process scheduling metrics computed after simulation completes."""

    pid: int
    name: str
    arrival: int
    burst: int
    priority: int
    ct: int
    tat: int
    wt: int
    rt: int


@dataclass
class ScheduleResult:
    """Structured outcome of a discrete-time CPU scheduling simulation."""

    gantt: list[tuple[int, str, int]]
    process_metrics: list[ProcessMetrics]
    avg_wt: float
    avg_tat: float
    avg_rt: float
    max_wt: int
    jains_index: float
    cpu_util: float
    throughput: float
    switches: int
    total_time: int
    algorithm: str = ""

    def format_output(self) -> str:
        """Render Gantt chart, per-process metrics table, and summary line (C7)."""
        # Lecture 6 (Ch. 5): CPU Scheduling Metrics & Gantt Visualization
        gantt_str = " ".join(f"[{start}-{label}-{end}]" for start, label, end in self.gantt)
        lines = [f"GANTT: {gantt_str}", "PID CT TAT WT RT"]
        for metric in self.process_metrics:
            lines.append(
                f"{metric.name} {metric.ct} {metric.tat} {metric.wt} {metric.rt}"
            )
        lines.append(
            f"AVG_WT={self.avg_wt:.2f} "
            f"AVG_TAT={self.avg_tat:.2f} "
            f"AVG_RT={self.avg_rt:.2f} "
            f"CPU_UTIL={self.cpu_util:.2f}% "
            f"THROUGHPUT={self.throughput:.2f} "
            f"SWITCHES={self.switches}"
        )
        return "\n".join(lines)

    def format_animation_frames(self) -> list[str]:
        """Build progressive Gantt frames for post-simulation terminal playback."""
        # Lecture 6 (Ch. 5): Discrete-Time Gantt Chart Animation Frames
        frames: list[str] = []
        for idx in range(1, len(self.gantt) + 1):
            prefix = " ".join(
                f"[{start}-{label}-{end}]" for start, label, end in self.gantt[:idx]
            )
            frames.append(f"GANTT: {prefix}")
        return frames


@dataclass
class _SimProcess:
    """Internal per-process simulation state wrapping a cloned PCB."""

    pcb: PCB
    eff_priority: int
    queue_level: int = 0
    quantum_used: int = 0
    wait_ticks: int = 0


class _SimulationState:
    """Holds mutable discrete-time clock, Gantt segments, and context switch counts."""

    def __init__(self, procs: list[_SimProcess]) -> None:
        self.total_procs = len(procs)
        self.pending: deque[_SimProcess] = deque(
            sorted(procs, key=lambda sp: (sp.pcb.arrival, sp.pcb.pid))
        )
        self.running: _SimProcess | None = None
        self.last_pid: int | None = None
        self.last_gantt_key: tuple[str, int | None] | None = None
        self.gantt: list[tuple[int, str, int]] = []
        self.switches = 0
        self.completed = 0
        self.tick = 0


def _validate_inputs(
    processes: Sequence[PCB],
    algorithm: str,
    quantum: int | None,
    aging_interval: int | None,
) -> tuple[str, list[_SimProcess]]:
    """Validate scheduling arguments and clone input PCBs without mutating templates."""
    # Lecture 6 (Ch. 5): CPU Scheduler Input Validation & PCB Isolation
    if not processes:
        raise MiniOSError("EMPTY_WORKLOAD", "Cannot schedule an empty process list")

    algo = algorithm.strip().lower() if isinstance(algorithm, str) else ""
    if algo not in SUPPORTED_ALGORITHMS:
        raise MiniOSError(
            "INVALID_ALGO",
            f"Unsupported scheduling algorithm {algorithm!r}; expected one of {', '.join(SUPPORTED_ALGORITHMS)}",
        )

    if algo == "rr":
        if isinstance(quantum, bool) or not isinstance(quantum, int) or quantum <= 0:
            raise MiniOSError(
                "INVALID_QUANTUM",
                "Round Robin requires a positive integer quantum (> 0)",
            )
    elif quantum is not None:
        if isinstance(quantum, bool) or not isinstance(quantum, int) or quantum <= 0:
            raise MiniOSError(
                "INVALID_QUANTUM",
                "Quantum must be a positive integer (> 0)",
            )

    if aging_interval is not None:
        if (
            isinstance(aging_interval, bool)
            or not isinstance(aging_interval, int)
            or aging_interval <= 0
        ):
            raise MiniOSError(
                "INVALID_ARG",
                "aging_interval must be a positive integer (> 0)",
            )

    cloned: list[_SimProcess] = []
    seen_pids: set[int] = set()
    for pcb in processes:
        if pcb.pid <= 0 or pcb.arrival < 0 or pcb.burst <= 0 or pcb.priority < 0:
            raise MiniOSError(
                "INVALID_PCB",
                f"Invalid PCB attributes for PID {pcb.pid}: arrival={pcb.arrival}, burst={pcb.burst}, priority={pcb.priority}",
            )
        if pcb.pid in seen_pids:
            raise MiniOSError("DUPLICATE_PID", f"Duplicate PID {pcb.pid} in workload")
        seen_pids.add(pcb.pid)

        copy = pcb.clone()
        copy.state = ProcessState.NEW
        copy.remaining = copy.burst
        copy.first_run_time = -1
        copy.finish_time = -1
        cloned.append(_SimProcess(pcb=copy, eff_priority=copy.priority))

    return algo, cloned


def _admit_arrivals(sim: _SimulationState, on_arrive: deque[_SimProcess] | list[_SimProcess]) -> None:
    """Admit all processes arriving at sim.tick into the target ready container (C5 order)."""
    while sim.pending and sim.pending[0].pcb.arrival == sim.tick:
        proc = sim.pending.popleft()
        proc.pcb.state = ProcessState.READY
        proc.queue_level = 0
        proc.quantum_used = 0
        proc.wait_ticks = 0
        on_arrive.append(proc)


def _record_gantt_tick(
    sim: _SimulationState,
    key: tuple[str, int | None],
    label: str,
) -> None:
    """Append or extend a 1-tick Gantt interval for the current tick."""
    if sim.gantt and sim.last_gantt_key == key and sim.gantt[-1][2] == sim.tick:
        start, prev_label, _ = sim.gantt[-1]
        sim.gantt[-1] = (start, prev_label, sim.tick + 1)
    else:
        sim.gantt.append((sim.tick, label, sim.tick + 1))
    sim.last_gantt_key = key


def _execute_tick(sim: _SimulationState, chosen: _SimProcess | None) -> None:
    """Advance the CPU by exactly one integer tick for the selected process or IDLE."""
    # Lecture 6 (Ch. 5): Discrete-Time CPU Dispatch & Context Switch Accounting
    if chosen is None:
        _record_gantt_tick(sim, ("IDLE", None), "IDLE")
        sim.tick += 1
        return

    if sim.last_pid is not None and chosen.pcb.pid != sim.last_pid:
        sim.switches += 1
    sim.last_pid = chosen.pcb.pid

    if chosen.pcb.first_run_time == -1:
        chosen.pcb.first_run_time = sim.tick
    chosen.pcb.state = ProcessState.RUNNING
    _record_gantt_tick(sim, ("PROC", chosen.pcb.pid), chosen.pcb.name)

    chosen.pcb.remaining -= 1
    chosen.quantum_used += 1

    if chosen.pcb.remaining == 0:
        chosen.pcb.state = ProcessState.TERMINATED
        chosen.pcb.finish_time = sim.tick + 1
        sim.completed += 1
        sim.running = None
    else:
        sim.running = chosen

    sim.tick += 1


def _simulate_fcfs(procs: list[_SimProcess]) -> _SimulationState:
    """Run non-preemptive First-Come, First-Served scheduling."""
    # Lecture 6 (Ch. 5): First-Come, First-Served (FCFS) Scheduling
    sim = _SimulationState(procs)
    ready: deque[_SimProcess] = deque()
    while sim.completed < sim.total_procs:
        _admit_arrivals(sim, ready)
        chosen = sim.running if sim.running is not None else (ready.popleft() if ready else None)
        _execute_tick(sim, chosen)
    return sim


def _simulate_sjf(procs: list[_SimProcess]) -> _SimulationState:
    """Run non-preemptive Shortest Job First scheduling with (arrival, pid) tie-break."""
    # Lecture 6 (Ch. 5): Non-Preemptive Shortest-Job-First (SJF) Scheduling
    sim = _SimulationState(procs)
    ready: list[_SimProcess] = []
    while sim.completed < sim.total_procs:
        _admit_arrivals(sim, ready)
        if sim.running is not None:
            chosen = sim.running
        elif ready:
            chosen = min(ready, key=lambda sp: (sp.pcb.burst, sp.pcb.arrival, sp.pcb.pid))
            ready.remove(chosen)
        else:
            chosen = None
        _execute_tick(sim, chosen)
    return sim


def _simulate_srtf(procs: list[_SimProcess]) -> _SimulationState:
    """Run preemptive Shortest Remaining Time First scheduling."""
    # Lecture 6 (Ch. 5): Preemptive Shortest-Remaining-Time-First (SRTF) Scheduling
    sim = _SimulationState(procs)
    ready: list[_SimProcess] = []
    while sim.completed < sim.total_procs:
        _admit_arrivals(sim, ready)
        if sim.running is not None:
            sim.running.pcb.state = ProcessState.READY
            ready.append(sim.running)
            sim.running = None
        if ready:
            chosen = min(ready, key=lambda sp: (sp.pcb.remaining, sp.pcb.arrival, sp.pcb.pid))
            ready.remove(chosen)
        else:
            chosen = None
        _execute_tick(sim, chosen)
    return sim


def _simulate_rr(procs: list[_SimProcess], quantum: int) -> _SimulationState:
    """Run Round Robin scheduling; new arrivals enter ready queue before quantum expiry (C5)."""
    # Lecture 6 (Ch. 5): Round-Robin (RR) Time-Quantum Scheduling
    sim = _SimulationState(procs)
    ready: deque[_SimProcess] = deque()
    while sim.completed < sim.total_procs:
        _admit_arrivals(sim, ready)
        if sim.running is not None and sim.running.quantum_used >= quantum:
            sim.running.pcb.state = ProcessState.READY
            sim.running.quantum_used = 0
            ready.append(sim.running)
            sim.running = None

        if sim.running is not None:
            chosen = sim.running
        elif ready:
            chosen = ready.popleft()
            chosen.quantum_used = 0
        else:
            chosen = None
        _execute_tick(sim, chosen)
    return sim


def _simulate_priority(
    procs: list[_SimProcess],
    preempt: bool,
    aging: bool,
    aging_interval: int,
) -> _SimulationState:
    """Run Priority scheduling (lower number = higher priority) with optional preemption and aging."""
    # Lecture 6 (Ch. 5): Priority Scheduling with Preemption & Aging (Starvation Prevention)
    sim = _SimulationState(procs)
    ready: list[_SimProcess] = []
    while sim.completed < sim.total_procs:
        _admit_arrivals(sim, ready)
        if preempt and sim.running is not None:
            sim.running.pcb.state = ProcessState.READY
            sim.running.wait_ticks = 0
            ready.append(sim.running)
            sim.running = None

        if sim.running is not None:
            chosen = sim.running
        elif ready:
            chosen = min(
                ready,
                key=lambda sp: (sp.eff_priority, sp.pcb.arrival, sp.pcb.pid),
            )
            ready.remove(chosen)
            chosen.wait_ticks = 0
        else:
            chosen = None

        _execute_tick(sim, chosen)

        if aging:
            for sp in ready:
                sp.wait_ticks += 1
                if sp.wait_ticks >= aging_interval:
                    sp.eff_priority = max(0, sp.eff_priority - 1)
                    sp.wait_ticks = 0
    return sim


def _promote_mlfq_queues(
    queues: list[deque[_SimProcess]],
    running: _SimProcess | None,
) -> None:
    """Promote all processes in Q1 and Q2 back to Q0 to prevent starvation."""
    # Lecture 7 (Ch. 5): Multi-Level Feedback Queue (MLFQ) Periodic Aging Boost
    for level in (1, 2):
        while queues[level]:
            proc = queues[level].popleft()
            proc.queue_level = 0
            proc.quantum_used = 0
            queues[0].append(proc)
    if running is not None and running.queue_level > 0:
        running.queue_level = 0
        running.quantum_used = 0


def _simulate_mlfq(procs: list[_SimProcess], aging_interval: int) -> _SimulationState:
    """Run 3-level MLFQ (Q0 q=4, Q1 q=8, Q2 FCFS) with demotion and periodic Q0 aging."""
    # Lecture 7 (Ch. 5): Multi-Level Feedback Queue (MLFQ) Scheduling
    sim = _SimulationState(procs)
    queues: list[deque[_SimProcess]] = [deque(), deque(), deque()]

    while sim.completed < sim.total_procs:
        # C5: Newly arriving processes enter Q0 BEFORE expired-quantum re-enqueues at tick t.
        _admit_arrivals(sim, queues[0])

        if sim.running is not None:
            q_limit = MLFQ_QUANTA[sim.running.queue_level]
            if q_limit is not None and sim.running.quantum_used >= q_limit:
                sim.running.pcb.state = ProcessState.READY
                sim.running.quantum_used = 0
                sim.running.queue_level = min(2, sim.running.queue_level + 1)
                queues[sim.running.queue_level].append(sim.running)
                sim.running = None

        if sim.tick > 0 and sim.tick % aging_interval == 0:
            _promote_mlfq_queues(queues, sim.running)

        if sim.running is not None and any(queues[lvl] for lvl in range(sim.running.queue_level)):
            sim.running.pcb.state = ProcessState.READY
            queues[sim.running.queue_level].appendleft(sim.running)
            sim.running = None

        if sim.running is not None:
            chosen = sim.running
        else:
            chosen = None
            for lvl in (0, 1, 2):
                if queues[lvl]:
                    chosen = queues[lvl].popleft()
                    break

        _execute_tick(sim, chosen)
    return sim


def _compute_jains_index(waiting_times: list[int]) -> float:
    """Compute Jain's fairness index across per-process waiting times."""
    n = len(waiting_times)
    if n == 0:
        return 1.0
    sum_wt = sum(waiting_times)
    sum_sq = sum(wt * wt for wt in waiting_times)
    if sum_sq == 0:
        return 1.0
    return (sum_wt * sum_wt) / (n * sum_sq)


def _build_result(
    procs: list[_SimProcess],
    sim: _SimulationState,
    algorithm: str,
) -> ScheduleResult:
    """Compute per-process and aggregate scheduling metrics from simulation state."""
    # Lecture 6 (Ch. 5): Scheduling Criteria (CT, TAT, WT, RT, Utilization, Throughput, Fairness)
    ordered = sorted(procs, key=lambda sp: sp.pcb.pid)
    metrics: list[ProcessMetrics] = []
    for sp in ordered:
        pcb = sp.pcb
        ct = pcb.finish_time
        tat = ct - pcb.arrival
        wt = tat - pcb.burst
        rt = pcb.first_run_time - pcb.arrival
        metrics.append(
            ProcessMetrics(
                pid=pcb.pid,
                name=pcb.name,
                arrival=pcb.arrival,
                burst=pcb.burst,
                priority=pcb.priority,
                ct=ct,
                tat=tat,
                wt=wt,
                rt=rt,
            )
        )

    n = len(metrics)
    total_time = sim.tick
    busy_ticks = sum(end - start for start, label, end in sim.gantt if label != "IDLE")
    avg_wt = sum(m.wt for m in metrics) / n
    avg_tat = sum(m.tat for m in metrics) / n
    avg_rt = sum(m.rt for m in metrics) / n
    max_wt = max(m.wt for m in metrics)
    jains_index = _compute_jains_index([m.wt for m in metrics])
    cpu_util = (busy_ticks / total_time) * 100.0 if total_time > 0 else 0.0
    throughput = n / total_time if total_time > 0 else 0.0

    return ScheduleResult(
        gantt=sim.gantt,
        process_metrics=metrics,
        avg_wt=avg_wt,
        avg_tat=avg_tat,
        avg_rt=avg_rt,
        max_wt=max_wt,
        jains_index=jains_index,
        cpu_util=cpu_util,
        throughput=throughput,
        switches=sim.switches,
        total_time=total_time,
        algorithm=algorithm,
    )


def schedule(
    processes: Sequence[PCB],
    algorithm: str,
    quantum: int | None = None,
    preempt: bool = False,
    aging: bool = False,
    aging_interval: int | None = None,
) -> ScheduleResult:
    """Simulate a CPU scheduling algorithm over cloned PCBs using an integer tick clock."""
    # Lecture 6-7 (Ch. 5): Discrete-Time CPU Scheduling Simulation Dispatcher
    algo, sim_procs = _validate_inputs(processes, algorithm, quantum, aging_interval)

    if algo == "fcfs":
        sim = _simulate_fcfs(sim_procs)
    elif algo == "sjf":
        sim = _simulate_sjf(sim_procs)
    elif algo == "srtf":
        sim = _simulate_srtf(sim_procs)
    elif algo == "rr":
        assert quantum is not None
        sim = _simulate_rr(sim_procs, quantum)
    elif algo == "priority":
        interval = (
            DEFAULT_PRIORITY_AGING_INTERVAL
            if aging_interval is None
            else aging_interval
        )
        sim = _simulate_priority(sim_procs, preempt=preempt, aging=aging, aging_interval=interval)
    else:
        interval = (
            DEFAULT_MLFQ_AGING_INTERVAL
            if aging_interval is None
            else aging_interval
        )
        sim = _simulate_mlfq(sim_procs, aging_interval=interval)

    return _build_result(sim_procs, sim, algorithm=algo)


def animate_gantt(
    result: ScheduleResult,
    stream: TextIO | None = None,
    delay: float = 0.15,
) -> None:
    """Render progressive Gantt animation frames and final summary after simulation."""
    # Lecture 6 (Ch. 5): Post-Simulation Animated Gantt Playback
    if delay < 0:
        raise MiniOSError("INVALID_ARG", f"Animation delay must be >= 0, got {delay}")

    target = sys.stdout if stream is None else stream
    frames = result.format_animation_frames()
    is_tty = bool(getattr(target, "isatty", lambda: False)())

    for idx, frame in enumerate(frames):
        if is_tty:
            target.write(f"\r{frame}")
        else:
            target.write(f"{frame}\n")
        target.flush()
        if delay > 0 and idx < len(frames) - 1:
            time.sleep(delay)

    if is_tty and frames:
        target.write("\n")

    lines = result.format_output().splitlines()
    for line in lines[1:]:
        target.write(f"{line}\n")
    target.flush()
