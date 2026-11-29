"""Modular Kernel Registry & command dispatcher for MiniOS."""

from __future__ import annotations

import io
import math
from typing import Callable, Sequence

from minios.banker import BankerError, BankerManager
from minios.errors import CommandResult, MiniOSError
from minios.memory import (
    ContiguousMemoryManager,
    PagedMemoryManager,
    demonstrate_belady_anomaly,
    page_replacement,
)
from minios.pcb import ProcessState, ProcessTable
from minios.probe import run_probe
from minios.scheduler import animate_gantt, schedule
from minios.sync_lab import run_sync

COMMAND_HELP: dict[str, str] = {
    "help": "help [command]  -- Show available commands or details for one command",
    "load": "load <file>  -- Load processes from a workload CSV file",
    "ps": "ps [--tree]  -- Show process table or ASCII process hierarchy tree",
    "spawn": "spawn <name> <arrival> <burst> <priority>  -- Create and admit a process",
    "fork": "fork <pid>  -- Fork an existing process into a child PCB",
    "kill": "kill <pid>  -- Terminate a process by PID",
    "log": "log  -- Show chronological process state transition log",
    "reset": "reset  -- Reset process table, banker, memory, and TLB state",
    "exit": "exit  -- Exit the MiniOS shell",
    "sched": "sched <algo> [quantum] [--preempt] [--aging] [--animate]  -- Run CPU scheduler (fcfs|sjf|srtf|rr|priority|mlfq)",
    "sync": "sync <problem> [threads] [seconds] [--deadlock]  -- Run M2 concurrency lab (bounded-buffer|race|philosophers|readers-writers)",
    "bankers": "bankers <file>  -- Load Banker's matrices, show Need and safety sequence",
    "request": "request <pid> <r1 r2 ...>  -- Run Banker's resource-request algorithm",
    "detect": "detect  -- Run deadlock detection and Wait-For Graph analysis",
    "mem": "mem [init <KB>]  -- Initialize contiguous memory or inspect memory map",
    "malloc": "malloc <pid> <KB> <first|best|worst>  -- Allocate contiguous memory block",
    "free": "free <pid>  -- Free process memory and coalesce adjacent holes",
    "pagesize": "pagesize <bytes>  -- Set paging page size in bytes",
    "pagetable": "pagetable <pid> <f0 f1 ...>  -- Configure page table frames for PID",
    "translate": "translate <pid> <logical> [--tlb]  -- Translate logical address to physical",
    "tlb": "tlb [reset]  -- Display TLB statistics/EAT or reset TLB",
    "pagerep": "pagerep <fifo|lru|opt|belady> [frames] [ref...]  -- Simulate page replacement",
    "probe": "probe [--no-pin] [--duration S] [--policy P] [--compare-cores]  -- Run Linux /proc & CFS probe",
    "bench": "bench [--seeds N] [--processes M]  -- Run M6 scheduling benchmark suite",
}


def _parse_int_token(raw: str, name: str) -> int:
    """Parse a string token as an integer or raise MiniOSError."""
    try:
        return int(raw)
    except ValueError as exc:
        raise MiniOSError(
            "INVALID_ARG",
            f"'{name}' must be an integer, got {raw!r}",
        ) from exc


def _parse_float_token(raw: str, name: str) -> float:
    """Parse a string token as a finite float or raise MiniOSError."""
    try:
        value = float(raw)
    except ValueError as exc:
        raise MiniOSError(
            "INVALID_ARG",
            f"'{name}' must be a number, got {raw!r}",
        ) from exc
    if not math.isfinite(value):
        raise MiniOSError("INVALID_ARG", f"'{name}' must be finite, got {raw!r}")
    return value


def _split_flag_value(args: list[str], index: int, flag: str) -> tuple[str, int]:
    """Extract value for '--flag VAL' or '--flag=VAL' and return (value, next_index)."""
    token = args[index]
    if "=" in token:
        _, val = token.split("=", 1)
        if not val:
            raise MiniOSError("SYNTAX", f"Flag {flag} requires a value")
        return val, index + 1
    if index + 1 >= len(args):
        raise MiniOSError("SYNTAX", f"Flag {flag} requires a value")
    return args[index + 1], index + 2


class MiniOSKernel:
    """Central kernel holding isolated MiniOS subsystems and command handlers."""

    def __init__(self, seed: int | None = None) -> None:
        # Lecture 2-3 (Ch. 2): OS Kernel Architecture & Modular Subsystem Isolation
        if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int)):
            raise MiniOSError("INVALID_ARG", f"seed must be an integer or None, got {seed!r}")
        self.seed: int | None = seed
        self.process_table = ProcessTable()
        self.banker = BankerManager()
        self.contiguous_mem = ContiguousMemoryManager()
        self.paged_mem = PagedMemoryManager()
        self.should_exit: bool = False
        self._handlers: dict[str, Callable[[list[str]], CommandResult]] = {
            "help": self.handle_help,
            "load": self.handle_load,
            "ps": self.handle_ps,
            "spawn": self.handle_spawn,
            "fork": self.handle_fork,
            "kill": self.handle_kill,
            "log": self.handle_log,
            "reset": self.handle_reset,
            "exit": self.handle_exit,
            "sched": self.handle_sched,
            "sync": self.handle_sync,
            "bankers": self.handle_bankers,
            "request": self.handle_request,
            "detect": self.handle_detect,
            "mem": self.handle_mem,
            "malloc": self.handle_malloc,
            "free": self.handle_free,
            "pagesize": self.handle_pagesize,
            "pagetable": self.handle_pagetable,
            "translate": self.handle_translate,
            "tlb": self.handle_tlb,
            "pagerep": self.handle_pagerep,
            "probe": self.handle_probe,
            "bench": self.handle_bench,
        }

    def execute(self, tokens: Sequence[str]) -> CommandResult:
        """Dispatch parsed command tokens to the registered kernel handler safely."""
        # Lecture 2-3 (Ch. 2): System-Call Dispatch Table & Kernel Trap Boundary (C6)
        if not tokens:
            return CommandResult.ok("")
        cmd = tokens[0].lower()
        args = list(tokens[1:])
        handler = self._handlers.get(cmd)
        if handler is None:
            return CommandResult.error(
                "UNKNOWN_CMD",
                f"Unknown command {cmd!r}. Type 'help' for available commands.",
            )
        try:
            return handler(args)
        except MiniOSError as exc:
            return CommandResult.from_exception(exc)
        except BankerError as exc:
            return CommandResult.error("BANKER_ERROR", str(exc))
        except ValueError as exc:
            return CommandResult.error("INVALID_ARG", str(exc))
        except OSError as exc:
            return CommandResult.error("IO_ERROR", str(exc))
        except Exception as exc:  # pragma: no cover - defensive crash-proof guard
            return CommandResult.error("INTERNAL", str(exc))

    def handle_help(self, args: list[str]) -> CommandResult:
        """List all MiniOS commands or display usage for one command."""
        # Lecture 2 (Ch. 2): Command-Line Interpreter Interface
        if len(args) > 1:
            return CommandResult.error("SYNTAX", "Usage: help [command]")
        if len(args) == 1:
            target = args[0].lower()
            if target not in COMMAND_HELP:
                return CommandResult.error("UNKNOWN_CMD", f"Unknown command {target!r}")
            return CommandResult.ok(COMMAND_HELP[target])
        lines = ["MiniOS Commands:"]
        for usage in COMMAND_HELP.values():
            lines.append(f"  {usage}")
        return CommandResult.ok("\n".join(lines))

    def handle_load(self, args: list[str]) -> CommandResult:
        """Load a process workload CSV into the process table."""
        if len(args) != 1:
            return CommandResult.error("SYNTAX", "Usage: load <file>")
        loaded = self.process_table.load_csv(args[0])
        return CommandResult.ok(f"Loaded {len(loaded)} processes from {args[0]}")

    def handle_ps(self, args: list[str]) -> CommandResult:
        """Display the process table or process hierarchy tree."""
        if not args:
            return CommandResult.ok(self.process_table.format_ps())
        if args == ["--tree"]:
            return CommandResult.ok(self.process_table.format_tree())
        return CommandResult.error("SYNTAX", "Usage: ps [--tree]")

    def handle_spawn(self, args: list[str]) -> CommandResult:
        """Create a new process PCB and admit it to READY."""
        # Lecture 4 (Ch. 3): Process Creation & Admission (NEW -> READY)
        if len(args) != 4:
            return CommandResult.error(
                "SYNTAX", "Usage: spawn <name> <arrival> <burst> <priority>"
            )
        name = args[0]
        arrival = _parse_int_token(args[1], "arrival")
        burst = _parse_int_token(args[2], "burst")
        priority = _parse_int_token(args[3], "priority")
        pcb = self.process_table.spawn(
            name=name, arrival=arrival, burst=burst, priority=priority
        )
        return CommandResult.ok(
            f"Spawned {pcb.name} (PID {pcb.pid}, state={pcb.state.value})"
        )

    def handle_fork(self, args: list[str]) -> CommandResult:
        """Fork an existing process PCB by PID."""
        if len(args) != 1:
            return CommandResult.error("SYNTAX", "Usage: fork <pid>")
        pid = _parse_int_token(args[0], "pid")
        child = self.process_table.fork(pid)
        return CommandResult.ok(
            f"Forked PID {pid} -> child PID {child.pid} ({child.name}, state={child.state.value})"
        )

    def handle_kill(self, args: list[str]) -> CommandResult:
        """Terminate an active process by PID."""
        if len(args) != 1:
            return CommandResult.error("SYNTAX", "Usage: kill <pid>")
        pid = _parse_int_token(args[0], "pid")
        pcb = self.process_table.kill(pid)
        return CommandResult.ok(f"Killed PID {pcb.pid} ({pcb.name})")

    def handle_log(self, args: list[str]) -> CommandResult:
        """Display the chronological PCB state transition log."""
        if args:
            return CommandResult.error("SYNTAX", "Usage: log")
        return CommandResult.ok(self.process_table.format_log())

    def handle_reset(self, args: list[str]) -> CommandResult:
        """Reset all kernel subsystems to clean initial state."""
        if args:
            return CommandResult.error("SYNTAX", "Usage: reset")
        self.process_table.reset()
        self.banker = BankerManager()
        self.contiguous_mem = ContiguousMemoryManager()
        self.paged_mem = PagedMemoryManager()
        self.should_exit = False
        return CommandResult.ok("Kernel state reset.")

    def handle_exit(self, args: list[str]) -> CommandResult:
        """Request exit from the interactive or scripted shell."""
        if args:
            return CommandResult.error("SYNTAX", "Usage: exit")
        self.should_exit = True
        return CommandResult.ok("Exiting MiniOS.")

    def handle_sched(self, args: list[str]) -> CommandResult:
        """Run CPU scheduling simulation on active processes in the process table."""
        # Lecture 6-7 (Ch. 5): CPU Scheduling Dispatch & Gantt Visualization
        if not args:
            return CommandResult.error(
                "SYNTAX",
                "Usage: sched <algo> [quantum] [--preempt] [--aging] [--animate]",
            )
        algo = args[0]
        preempt = False
        aging = False
        animate = False
        positional: list[str] = []
        for tok in args[1:]:
            if tok == "--preempt":
                preempt = True
            elif tok == "--aging":
                aging = True
            elif tok == "--animate":
                animate = True
            elif tok.startswith("--"):
                return CommandResult.error("SYNTAX", f"Unknown flag {tok!r} for sched")
            else:
                positional.append(tok)

        if len(positional) > 1:
            return CommandResult.error(
                "SYNTAX",
                "Usage: sched <algo> [quantum] [--preempt] [--aging] [--animate]",
            )
        quantum = _parse_int_token(positional[0], "quantum") if positional else None
        active = [
            pcb
            for pcb in self.process_table.get_all()
            if pcb.state != ProcessState.TERMINATED
        ]
        result = schedule(
            active,
            algo,
            quantum=quantum,
            preempt=preempt,
            aging=aging,
        )
        if animate:
            buf = io.StringIO()
            animate_gantt(result, stream=buf, delay=0.02)
            return CommandResult.ok(buf.getvalue().rstrip("\n"))
        return CommandResult.ok(result.format_output())

    def handle_sync(self, args: list[str]) -> CommandResult:
        """Run a multi-threaded M2 synchronization lab scenario."""
        # Lecture 7-11 (Ch. 5 & 7): OS Synchronization & Deadlock Lab Command
        if not args:
            return CommandResult.error(
                "SYNTAX",
                "Usage: sync <problem> [threads] [seconds] [--deadlock]",
            )
        problem = args[0]
        deadlock = False
        positional: list[str] = []
        for tok in args[1:]:
            if tok == "--deadlock":
                deadlock = True
            elif tok.startswith("--"):
                return CommandResult.error("SYNTAX", f"Unknown flag {tok!r} for sync")
            else:
                positional.append(tok)

        if len(positional) > 2:
            return CommandResult.error(
                "SYNTAX",
                "Usage: sync <problem> [threads] [seconds] [--deadlock]",
            )
        threads = _parse_int_token(positional[0], "threads") if len(positional) >= 1 else None
        seconds = _parse_float_token(positional[1], "seconds") if len(positional) >= 2 else 2.0
        output = run_sync(
            problem=problem,
            threads=threads,
            seconds=seconds,
            deadlock=deadlock,
        )
        return CommandResult.ok(output)

    def handle_bankers(self, args: list[str]) -> CommandResult:
        """Load Banker's state file and display Need matrix and safety check."""
        if len(args) != 1:
            return CommandResult.error("SYNTAX", "Usage: bankers <file>")
        self.banker.load_file(args[0])
        need_str = self.banker.format_need()
        safety_str = self.banker.format_safety()
        return CommandResult.ok(f"{need_str}\n{safety_str}")

    def handle_request(self, args: list[str]) -> CommandResult:
        """Execute Banker's resource-request algorithm for a process."""
        if len(args) < 2:
            return CommandResult.error("SYNTAX", "Usage: request <pid> <r1 r2 ...>")
        pid = _parse_int_token(args[0], "pid")
        req_vec = [_parse_int_token(tok, f"r{idx}") for idx, tok in enumerate(args[1:])]
        outcome = self.banker.request_resources(pid, req_vec)
        return CommandResult.ok(outcome)

    def handle_detect(self, args: list[str]) -> CommandResult:
        """Run deadlock detection on the loaded Banker's state."""
        if args:
            return CommandResult.error("SYNTAX", "Usage: detect")
        return CommandResult.ok(self.banker.detect())

    def handle_mem(self, args: list[str]) -> CommandResult:
        """Initialize contiguous memory or print the current memory map."""
        if not args:
            return CommandResult.ok(self.contiguous_mem.format_mem_map())
        if len(args) == 2 and args[0].lower() == "init":
            size_kb = _parse_int_token(args[1], "KB")
            return CommandResult.ok(self.contiguous_mem.init_memory(size_kb))
        return CommandResult.error("SYNTAX", "Usage: mem | mem init <KB>")

    def handle_malloc(self, args: list[str]) -> CommandResult:
        """Allocate contiguous memory for a PID using first, best, or worst fit."""
        if len(args) != 3:
            return CommandResult.error("SYNTAX", "Usage: malloc <pid> <KB> <first|best|worst>")
        pid = _parse_int_token(args[0], "pid")
        size_kb = _parse_int_token(args[1], "KB")
        strategy = args[2]
        return CommandResult.ok(self.contiguous_mem.malloc(pid, size_kb, strategy))

    def handle_free(self, args: list[str]) -> CommandResult:
        """Free memory allocated to a PID and coalesce adjacent holes."""
        if len(args) != 1:
            return CommandResult.error("SYNTAX", "Usage: free <pid>")
        pid = _parse_int_token(args[0], "pid")
        return CommandResult.ok(self.contiguous_mem.free(pid))

    def handle_pagesize(self, args: list[str]) -> CommandResult:
        """Set the page size in bytes for virtual memory translation."""
        if len(args) != 1:
            return CommandResult.error("SYNTAX", "Usage: pagesize <bytes>")
        byte_size = _parse_int_token(args[0], "bytes")
        return CommandResult.ok(self.paged_mem.set_pagesize(byte_size))

    def handle_pagetable(self, args: list[str]) -> CommandResult:
        """Set the page table frame mappings for a PID."""
        if len(args) < 2:
            return CommandResult.error("SYNTAX", "Usage: pagetable <pid> <f0 f1 ...>")
        pid = _parse_int_token(args[0], "pid")
        frames = [_parse_int_token(tok, f"frame[{idx}]") for idx, tok in enumerate(args[1:])]
        return CommandResult.ok(self.paged_mem.set_pagetable(pid, frames))

    def handle_translate(self, args: list[str]) -> CommandResult:
        """Translate a logical address to a physical address (optionally via TLB)."""
        # Lecture 14 (Ch. 8): Paging Address Translation & TLB Lookup Command
        if len(args) < 2:
            return CommandResult.error("SYNTAX", "Usage: translate <pid> <logical> [--tlb]")
        use_tlb = False
        positional: list[str] = []
        for tok in args:
            if tok == "--tlb":
                use_tlb = True
            elif tok.startswith("--"):
                return CommandResult.error("SYNTAX", f"Unknown flag {tok!r} for translate")
            else:
                positional.append(tok)

        if len(positional) != 2:
            return CommandResult.error("SYNTAX", "Usage: translate <pid> <logical> [--tlb]")
        pid = _parse_int_token(positional[0], "pid")
        logical = _parse_int_token(positional[1], "logical")
        return CommandResult.ok(self.paged_mem.translate(pid, logical, use_tlb=use_tlb))

    def handle_tlb(self, args: list[str]) -> CommandResult:
        """Show TLB statistics/EAT or reset the TLB cache."""
        if not args:
            return CommandResult.ok(self.paged_mem.format_tlb_stats())
        if len(args) == 1 and args[0].lower() == "reset":
            self.paged_mem.reset_tlb()
            return CommandResult.ok("TLB reset.")
        return CommandResult.error("SYNTAX", "Usage: tlb [reset]")

    def handle_pagerep(self, args: list[str]) -> CommandResult:
        """Simulate FIFO, LRU, OPT page replacement or demonstrate Belady's anomaly."""
        # Lecture 15-16 (Ch. 9): Virtual Memory Page Replacement & Belady's Anomaly
        if not args:
            return CommandResult.error(
                "SYNTAX",
                "Usage: pagerep <fifo|lru|opt|belady> [frames] [ref...]",
            )
        algo = args[0].lower()
        if algo == "belady":
            if len(args) == 1:
                report = demonstrate_belady_anomaly()
            elif len(args) == 2:
                small_frames = _parse_int_token(args[1], "frames")
                report = demonstrate_belady_anomaly(
                    small_frames=small_frames, large_frames=small_frames + 1
                )
            else:
                small_frames = _parse_int_token(args[1], "frames")
                refs = [_parse_int_token(tok, "ref") for tok in args[2:]]
                report = demonstrate_belady_anomaly(
                    ref_string=refs,
                    small_frames=small_frames,
                    large_frames=small_frames + 1,
                )
            small_res = report["small_result"]
            large_res = report["large_result"]
            return CommandResult.ok(f"{report['summary']}\n{small_res}\n{large_res}")

        if algo not in ("fifo", "lru", "opt"):
            return CommandResult.error(
                "INVALID_ARG",
                f"Invalid algorithm {args[0]!r}; expected 'fifo', 'lru', 'opt', or 'belady'.",
            )
        if len(args) < 3:
            return CommandResult.error(
                "SYNTAX",
                f"Usage: pagerep {algo} <frames> <ref1> [ref2 ...]",
            )
        frames = _parse_int_token(args[1], "frames")
        refs = [_parse_int_token(tok, "ref") for tok in args[2:]]
        result = page_replacement(algo, frames, refs)
        return CommandResult.ok(result.format())

    def handle_probe(self, args: list[str]) -> CommandResult:
        """Execute M5 Linux /proc and CFS scheduler probe."""
        # Lecture 4-6 (Ch. 3 & Ch. 5): Kernel /proc Inspection & CFS Validation Probe
        pin_core = True
        compare_cores = False
        duration = 1.5
        policy = "SCHED_OTHER"

        idx = 0
        while idx < len(args):
            tok = args[idx]
            if tok == "--no-pin":
                pin_core = False
                idx += 1
            elif tok == "--compare-cores":
                compare_cores = True
                idx += 1
            elif tok == "--duration" or tok.startswith("--duration="):
                raw_dur, idx = _split_flag_value(args, idx, "--duration")
                duration = _parse_float_token(raw_dur, "duration")
                if duration <= 0:
                    raise MiniOSError("INVALID_ARG", "duration must be positive (> 0)")
            elif tok == "--policy" or tok.startswith("--policy="):
                policy, idx = _split_flag_value(args, idx, "--policy")
            else:
                return CommandResult.error(
                    "SYNTAX",
                    "Usage: probe [--no-pin] [--duration S] [--policy P] [--compare-cores]",
                )

        summary = run_probe(
            duration=duration,
            pin_core=pin_core,
            policy=policy,
            compare_cores=compare_cores,
            print_summary=False,
        )
        return CommandResult.ok(summary)

    def handle_bench(self, args: list[str]) -> CommandResult:
        """Execute M6 scheduling benchmark suite via lazy decoupled import."""
        # Lecture 6-7 (Ch. 5): Multi-Workload Scheduling Benchmark & Evaluation
        num_seeds = 10
        num_processes = 50
        idx = 0
        while idx < len(args):
            tok = args[idx]
            if tok == "--seeds" or tok.startswith("--seeds="):
                raw_seeds, idx = _split_flag_value(args, idx, "--seeds")
                num_seeds = _parse_int_token(raw_seeds, "seeds")
                if num_seeds <= 0:
                    raise MiniOSError("INVALID_ARG", "seeds must be positive (> 0)")
            elif tok == "--processes" or tok.startswith("--processes="):
                raw_procs, idx = _split_flag_value(args, idx, "--processes")
                num_processes = _parse_int_token(raw_procs, "processes")
                if num_processes <= 0:
                    raise MiniOSError("INVALID_ARG", "processes must be positive (> 0)")
            else:
                return CommandResult.error(
                    "SYNTAX", "Usage: bench [--seeds N] [--processes M]"
                )

        try:
            import minios.bench as bench_mod
        except ImportError:
            return CommandResult.error(
                "UNAVAILABLE",
                "Benchmark module (minios.bench) is not available.",
            )

        base_seed = 0 if self.seed is None else self.seed
        summary = bench_mod.run_benchmark(
            num_processes=num_processes,
            num_seeds=num_seeds,
            base_seed=base_seed,
        )
        return CommandResult.ok(summary)
