"""Unified interactive menu-driven terminal UI for MiniOS (M0-M6)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, TextIO

from minios.errors import CommandResult
from minios.kernel import MiniOSKernel
from minios.pcb import ProcessState
from minios.scheduler import animate_gantt_pretty, schedule
from minios.shell import MiniOSShell

DEFAULT_SAMPLE_CSV = "workloads/sample.csv"
DEFAULT_BANKERS_TXT = "workloads/bankers.txt"
BANNER_WIDTH = 62


class MiniOSMenu:
    """Looping interactive terminal menu exposing all MiniOS modules in one place."""

    def __init__(
        self,
        kernel: MiniOSKernel | None = None,
        input_stream: TextIO | None = None,
        output_stream: TextIO | None = None,
    ) -> None:
        self.kernel = kernel if kernel is not None else MiniOSKernel()
        self.input_stream = input_stream
        self.output_stream = output_stream
        self._eof_reached = False

    def _in(self) -> TextIO:
        """Return configured input stream or sys.stdin."""
        return sys.stdin if self.input_stream is None else self.input_stream

    def _out(self) -> TextIO:
        """Return configured output stream or sys.stdout."""
        return sys.stdout if self.output_stream is None else self.output_stream

    def _write(self, text: str = "") -> None:
        """Write a line to the output stream and flush immediately."""
        out = self._out()
        out.write(f"{text}\n")
        out.flush()

    def _prompt(self, label: str, default: str | None = None) -> str:
        """Read one line from the user with optional default value and EOF/Ctrl-C safety."""
        # Lecture 2 (Ch. 2): Safe Interactive Terminal Input Handling
        suffix = f" [{default}]" if default is not None and default != "" else ""
        prompt_text = f"{label}{suffix}: "
        inp = self._in()
        out = self._out()
        use_builtin = (
            self.input_stream is None
            and self.output_stream is None
            and bool(getattr(inp, "isatty", lambda: False)())
        )
        try:
            if use_builtin:
                raw = input(prompt_text)
            else:
                out.write(prompt_text)
                out.flush()
                raw = inp.readline()
                if raw == "":
                    self._eof_reached = True
                    return "" if default is None else default
        except EOFError:
            self._eof_reached = True
            self._write()
            return "" if default is None else default
        except KeyboardInterrupt:
            self._write("\nCancelled.")
            return "" if default is None else default

        cleaned = raw.strip()
        if not cleaned and default is not None:
            return default
        return cleaned

    def _pause(self) -> None:
        """Pause before redrawing the menu unless EOF was already reached."""
        if self._eof_reached:
            return
        inp = self._in()
        if self.input_stream is None and not bool(getattr(inp, "isatty", lambda: False)()):
            return
        self._prompt("\nPress Enter to continue", default="")

    def _run_tokens(self, tokens: list[str]) -> CommandResult:
        """Execute kernel tokens, print formatted output, and return the CommandResult."""
        result = self.kernel.execute(tokens)
        text = result.format()
        if text:
            self._write()
            self._write(text)
        return result

    def _header(self, title: str, subtitle: str = "") -> None:
        """Print a consistent menu header banner."""
        self._write()
        self._write("=" * BANNER_WIDTH)
        self._write(f"  {title}")
        if subtitle:
            self._write(f"  {subtitle}")
        self._write("=" * BANNER_WIDTH)

    def _run_submenu(
        self,
        title: str,
        options: list[tuple[str, Callable[[], None]]],
        status_fn: Callable[[], str] | None = None,
    ) -> None:
        """Run a numbered submenu loop until the user chooses Back (0) or exits."""
        # Lecture 2 (Ch. 2): Menu-Driven OS Control Loop
        while not self.kernel.should_exit and not self._eof_reached:
            subtitle = status_fn() if status_fn is not None else ""
            self._header(title, subtitle)
            for idx, (label, _) in enumerate(options, start=1):
                self._write(f"  [{idx}] {label}")
            self._write("  [0] Back to Main Menu")
            self._write("-" * BANNER_WIDTH)

            choice = self._prompt("Select option")
            if self._eof_reached or choice == "0":
                break
            if not choice.isdigit():
                self._write("ERR INVALID_CHOICE: Enter a valid menu number.")
                continue
            num = int(choice)
            if 1 <= num <= len(options):
                options[num - 1][1]()
                self._pause()
            else:
                self._write(f"ERR INVALID_CHOICE: Choose between 0 and {len(options)}.")

    def _menu_m0(self) -> None:
        """Interactive submenu for M0 Process Management."""
        # Lecture 4 (Ch. 3): Process Control Block & Lifecycle Operations
        def status() -> str:
            count = len(self.kernel.process_table.get_all())
            return f"Loaded PCBs: {count}"

        def do_load() -> None:
            path = self._prompt("Workload CSV path", DEFAULT_SAMPLE_CSV)
            self._run_tokens(["load", path])

        def do_spawn() -> None:
            name = self._prompt("Process name", "P_new")
            arrival = self._prompt("Arrival tick", "0")
            burst = self._prompt("Burst ticks", "4")
            prio = self._prompt("Priority (lower = higher)", "1")
            self._run_tokens(["spawn", name, arrival, burst, prio])

        def do_fork() -> None:
            pid = self._prompt("Parent PID to fork", "1")
            self._run_tokens(["fork", pid])

        def do_kill() -> None:
            pid = self._prompt("PID to terminate", "1")
            self._run_tokens(["kill", pid])

        options: list[tuple[str, Callable[[], None]]] = [
            ("Load workload CSV", do_load),
            ("Show Process Table (ps)", lambda: self._run_tokens(["ps"])),
            ("Show Process Tree (ps --tree)", lambda: self._run_tokens(["ps", "--tree"])),
            ("Spawn new process", do_spawn),
            ("Fork existing process", do_fork),
            ("Kill process by PID", do_kill),
            ("Show State Transition Log", lambda: self._run_tokens(["log"])),
            ("Reset all kernel state", lambda: self._run_tokens(["reset"])),
        ]
        self._run_submenu("M0: Process Management & PCB Table", options, status_fn=status)

    def _menu_m1(self) -> None:
        """Interactive submenu for M1 CPU Scheduling."""
        # Lecture 6-7 (Ch. 5): CPU Scheduling Policies & Gantt Visualization
        def status() -> str:
            active = sum(
                1 for p in self.kernel.process_table.get_all() if p.state.value != "TERMINATED"
            )
            return f"Active schedulable processes: {active}"

        def ensure_loaded_prompt() -> bool:
            if self.kernel.process_table.get_all():
                return True
            ans = self._prompt(
                f"No workload loaded. Load {DEFAULT_SAMPLE_CSV} now? (y/n)", "y"
            ).lower()
            if ans in ("y", "yes"):
                res = self._run_tokens(["load", DEFAULT_SAMPLE_CSV])
                return res.success
            return False

        def _run_pretty_sched(
            algo: str,
            quantum: int | None = None,
            preempt: bool = False,
            aging: bool = False,
            animate: bool = False,
        ) -> None:
            active = [
                pcb
                for pcb in self.kernel.process_table.get_all()
                if pcb.state != ProcessState.TERMINATED
            ]
            try:
                res = schedule(active, algo, quantum=quantum, preempt=preempt, aging=aging)
            except Exception as exc:
                self._write(f"\nERR SCHED: {exc}")
                return
            self._write()
            if animate:
                animate_gantt_pretty(res, stream=self._out(), delay=0.25)
            else:
                self._write(res.format_pretty())

        def run_algo(algo: str, quantum: int | None = None) -> None:
            if not ensure_loaded_prompt():
                return
            anim = self._prompt("Animate Gantt playback? (y/n)", "n").lower() in ("y", "yes")
            _run_pretty_sched(algo, quantum=quantum, animate=anim)

        def do_rr() -> None:
            raw_q = self._prompt("Round-Robin time quantum", "4")
            try:
                quantum = int(raw_q)
            except ValueError:
                self._write(f"\nERR INVALID_ARG: 'quantum' must be an integer, got {raw_q!r}")
                return
            run_algo("rr", quantum=quantum)

        def do_priority_custom() -> None:
            if not ensure_loaded_prompt():
                return
            preempt = self._prompt("Preemptive? (y/n)", "y").lower() in ("y", "yes")
            aging = self._prompt("Enable aging? (y/n)", "y").lower() in ("y", "yes")
            anim = self._prompt("Animate Gantt playback? (y/n)", "n").lower() in ("y", "yes")
            _run_pretty_sched("priority", preempt=preempt, aging=aging, animate=anim)

        options: list[tuple[str, Callable[[], None]]] = [
            ("FCFS (First-Come, First-Served)", lambda: run_algo("fcfs")),
            ("SJF (Shortest Job First, non-preemptive)", lambda: run_algo("sjf")),
            ("SRTF (Shortest Remaining Time First)", lambda: run_algo("srtf")),
            ("Round Robin (custom quantum)", do_rr),
            ("Priority (non-preemptive)", lambda: run_algo("priority")),
            ("Priority (with --preempt / --aging options)", do_priority_custom),
            ("MLFQ (3-level: q=4, q=8, FCFS + aging)", lambda: run_algo("mlfq")),
        ]
        self._run_submenu("M1: Discrete CPU Scheduler", options, status_fn=status)

    def _menu_m2(self) -> None:
        """Interactive submenu for M2 Multithreaded Synchronization Lab."""
        # Lecture 8-11 (Ch. 5 & 7): Real OS Threads, Semaphores & Deadlock Watchdog
        def do_bb() -> None:
            pairs = self._prompt("Producer/consumer pairs", "2")
            secs = self._prompt("Duration (seconds)", "1.5")
            self._run_tokens(["sync", "bounded-buffer", pairs, secs])

        def do_race() -> None:
            threads = self._prompt("Number of racing threads", "2")
            self._run_tokens(["sync", "race", threads])

        def do_phil(deadlock: bool) -> None:
            count = self._prompt("Number of philosophers", "5")
            secs = self._prompt("Duration (seconds)", "1.5")
            tokens = ["sync", "philosophers", count, secs]
            if deadlock:
                tokens.append("--deadlock")
            self._run_tokens(tokens)

        def do_rw() -> None:
            threads = self._prompt("Total reader+writer threads", "5")
            secs = self._prompt("Duration (seconds)", "1.5")
            self._run_tokens(["sync", "readers-writers", threads, secs])

        options: list[tuple[str, Callable[[], None]]] = [
            ("Bounded-Buffer (Mutex + Semaphores, cap=5)", do_bb),
            ("Race Condition Demo (Unlocked vs Lock)", do_race),
            ("Dining Philosophers (Deadlock-Free)", lambda: do_phil(False)),
            ("Dining Philosophers (--deadlock + Watchdog Cycle)", lambda: do_phil(True)),
            ("Readers-Writers (Writer Priority)", do_rw),
        ]
        self._run_submenu("M2: Concurrency & Synchronization Lab", options)

    def _menu_m3(self) -> None:
        """Interactive submenu for M3 Banker's Algorithm & Deadlock Detection."""
        # Lecture 10-11 (Ch. 7): Banker's Safety, Request & Wait-For Graph Detection
        def status() -> str:
            loaded = self.kernel.banker._loaded
            return "Banker state: LOADED" if loaded else "Banker state: Not loaded"

        def do_load_bankers() -> None:
            path = self._prompt("Banker matrix file", DEFAULT_BANKERS_TXT)
            self._run_tokens(["bankers", path])

        def do_request() -> None:
            if not self.kernel.banker._loaded:
                self._run_tokens(["bankers", DEFAULT_BANKERS_TXT])
            pid = self._prompt("Process index (0-based)", "1")
            vec = self._prompt("Request vector (space-separated)", "1 0 2")
            self._run_tokens(["request", pid, *vec.split()])

        def do_detect() -> None:
            if not self.kernel.banker._loaded:
                self._run_tokens(["bankers", DEFAULT_BANKERS_TXT])
            self._run_tokens(["detect"])

        options: list[tuple[str, Callable[[], None]]] = [
            ("Load Banker file & run Safety Check", do_load_bankers),
            ("Request resources for a process", do_request),
            ("Run Deadlock Detection & Wait-For Graph", do_detect),
        ]
        self._run_submenu("M3: Deadlock Avoidance & Detection", options, status_fn=status)

    def _menu_m4(self) -> None:
        """Interactive submenu for M4 Contiguous & Paged Memory Management."""
        # Lecture 12-16 (Ch. 8 & 9): Contiguous Fit, Paging, TLB & Page Replacement
        def status() -> str:
            mem_kb = self.kernel.contiguous_mem.total_size_kb
            psize = self.kernel.paged_mem.pagesize
            return f"Contiguous RAM: {mem_kb} KB | Page Size: {psize or 'unset'}"

        def do_init() -> None:
            kb = self._prompt("Total contiguous memory (KB)", "1024")
            self._run_tokens(["mem", "init", kb])

        def do_malloc() -> None:
            if self.kernel.contiguous_mem.total_size_kb == 0:
                self._run_tokens(["mem", "init", "1024"])
            pid = self._prompt("Process PID", "1")
            kb = self._prompt("Allocation size (KB)", "200")
            strat = self._prompt("Strategy (first/best/worst)", "first")
            self._run_tokens(["malloc", pid, kb, strat])

        def do_free() -> None:
            pid = self._prompt("Process PID to free", "1")
            self._run_tokens(["free", pid])

        def do_pagesize() -> None:
            b = self._prompt("Page size (bytes)", "4096")
            self._run_tokens(["pagesize", b])

        def do_pagetable() -> None:
            if self.kernel.paged_mem.pagesize is None:
                self._run_tokens(["pagesize", "4096"])
            pid = self._prompt("Process PID", "1")
            frames = self._prompt("Frame list (space-separated)", "5 2 7 1")
            self._run_tokens(["pagetable", pid, *frames.split()])

        def do_translate() -> None:
            if self.kernel.paged_mem.pagesize is None:
                self._run_tokens(["pagesize", "4096"])
            if not self.kernel.paged_mem.pagetables:
                self._run_tokens(["pagetable", "1", "5", "2", "7", "1"])
            pid = self._prompt("Process PID", "1")
            addr = self._prompt("Logical address", "9000")
            use_tlb = self._prompt("Use 4-entry LRU TLB? (y/n)", "y").lower() in ("y", "yes")
            tokens = ["translate", pid, addr]
            if use_tlb:
                tokens.append("--tlb")
            self._run_tokens(tokens)

        def do_pagerep() -> None:
            algo = self._prompt("Algorithm (fifo/lru/opt/belady)", "lru")
            if algo.lower() == "belady":
                self._run_tokens(["pagerep", "belady"])
                return
            frames = self._prompt("Frame count", "3")
            refs = self._prompt("Reference string", "7 0 1 2 0 3 0 4 2 3 0 3 2")
            self._run_tokens(["pagerep", algo, frames, *refs.split()])

        options: list[tuple[str, Callable[[], None]]] = [
            ("Initialize contiguous memory (mem init)", do_init),
            ("Allocate contiguous block (malloc)", do_malloc),
            ("Free process memory (free)", do_free),
            ("Inspect memory map & fragmentation (mem)", lambda: self._run_tokens(["mem"])),
            ("Set paging page size (pagesize)", do_pagesize),
            ("Set process page table (pagetable)", do_pagetable),
            ("Translate logical address (translate)", do_translate),
            ("View TLB hits/misses & EAT (tlb)", lambda: self._run_tokens(["tlb"])),
            ("Reset TLB counters & cache (tlb reset)", lambda: self._run_tokens(["tlb", "reset"])),
            ("Simulate Page Replacement / Belady's Anomaly", do_pagerep),
        ]
        self._run_submenu("M4: Memory & Virtual Memory Management", options, status_fn=status)

    def _menu_m5(self) -> None:
        """Interactive submenu for M5 Linux Kernel Validation Probe."""
        # Lecture 4-6 (Ch. 3 & 5): Real Linux /proc & CFS Scheduling Probe
        def do_probe(compare_cores: bool = False) -> None:
            dur = self._prompt("Duration per worker (seconds)", "1.5")
            pin = self._prompt("Pin to core 0 via taskset? (y/n)", "y").lower() in ("y", "yes")
            policy = self._prompt("Policy (SCHED_OTHER/SCHED_BATCH/SCHED_RR)", "SCHED_OTHER")
            tokens = ["probe", "--duration", dur, "--policy", policy]
            if not pin:
                tokens.append("--no-pin")
            if compare_cores:
                tokens.append("--compare-cores")
            self._run_tokens(tokens)

        def view_file(rel: str) -> None:
            path = Path(rel)
            if not path.is_file():
                self._write(f"ERR FILE_NOT_FOUND: {rel} has not been generated yet. Run the probe first.")
                return
            self._write()
            self._write(path.read_text(encoding="utf-8").rstrip())

        options: list[tuple[str, Callable[[], None]]] = [
            ("Run Linux /proc Kernel Probe (6 workers)", lambda: do_probe(False)),
            ("Run 1-Core vs All-Cores Comparison (--compare-cores)", lambda: do_probe(True)),
            ("View results/probe.csv", lambda: view_file("results/probe.csv")),
            ("View results/system.txt", lambda: view_file("results/system.txt")),
        ]
        self._run_submenu("M5: Ubuntu Linux Kernel Probe", options)

    def _menu_m6(self) -> None:
        """Interactive submenu for M6 Benchmarking & Statistical Analysis."""
        # Lecture 6-7 (Ch. 5): Multi-Workload Benchmarks & Statistical Plotting
        def do_bench() -> None:
            seeds = self._prompt("Seeds per workload", "10")
            procs = self._prompt("Processes per workload", "50")
            self._run_tokens(["bench", "--seeds", seeds, "--processes", procs])

        def do_analyze(dry_run: bool) -> None:
            try:
                import analysis
            except ImportError as exc:
                self._write(f"ERR UNAVAILABLE: Could not import analysis.py ({exc})")
                return
            try:
                report, _ = analysis.run_analysis(dry_run=dry_run)
                self._write()
                self._write(report)
            except Exception as exc:
                self._write(f"ERR ANALYSIS: {exc}")

        options: list[tuple[str, Callable[[], None]]] = [
            ("Run M6 Synthetic Benchmark Suite (writes results/bench.csv)", do_bench),
            ("Run Statistical Analysis Summary (--dry-run)", lambda: do_analyze(True)),
            ("Run Full Analysis & Generate PNG Plots (results/plots/)", lambda: do_analyze(False)),
        ]
        self._run_submenu("M6: Benchmarking & Data Analysis", options)

    def _launch_repl(self) -> None:
        """Enter the classic command-line REPL (minios> ) using the same kernel instance."""
        self._write("\nEntering Classic Shell Mode. Type 'help' for commands or 'exit' to return.")
        was_exit = self.kernel.should_exit
        shell = MiniOSShell(
            kernel=self.kernel,
            input_stream=self.input_stream,
            output_stream=self.output_stream,
        )
        shell.run_interactive()
        # 'exit' inside sub-shell returns cleanly to the unified menu unless EOF occurred.
        if not was_exit:
            self.kernel.should_exit = False

    def run(self) -> int:
        """Run the unified interactive MiniOS menu loop until Exit (0) or EOF."""
        # Lecture 2 (Ch. 2): Unified Interactive Operating System Control Shell
        entries: list[tuple[str, Callable[[], None]]] = [
            ("M0: Process Management (Load CSV, ps, Spawn, Fork, Kill, Log)", self._menu_m0),
            ("M1: CPU Scheduler (FCFS, SJF, SRTF, RR, Priority, MLFQ, --animate)", self._menu_m1),
            ("M2: Synchronization Lab (Bounded-Buffer, Race, Philosophers, RW)", self._menu_m2),
            ("M3: Deadlock & Banker's Algorithm (Safety, Request, Detect)", self._menu_m3),
            ("M4: Memory & Paging (Contiguous Fit, Translate, TLB, PageRep)", self._menu_m4),
            ("M5: Linux Kernel Probe (/proc & CFS Experiment)", self._menu_m5),
            ("M6: Benchmarking & Analysis (Sweep, 95% CI, PNG Plots)", self._menu_m6),
            ("Classic Command Shell (minios> REPL)", self._launch_repl),
        ]

        while not self.kernel.should_exit and not self._eof_reached:
            self._header(
                "MiniOS Unified Control Panel  (CS 225 Operating Systems)",
                "Select a module to test interactively, or [8] for raw minios> commands.",
            )
            for idx, (label, _) in enumerate(entries, start=1):
                self._write(f"  [{idx}] {label}")
            self._write("  [0] Exit MiniOS")
            self._write("-" * BANNER_WIDTH)

            choice = self._prompt("Enter choice (0-8)")
            if self._eof_reached or choice == "0":
                self._write("Exiting MiniOS.")
                break
            if not choice.isdigit():
                self._write("ERR INVALID_CHOICE: Enter a number from 0 to 8.")
                continue
            num = int(choice)
            if 1 <= num <= len(entries):
                entries[num - 1][1]()
            else:
                self._write("ERR INVALID_CHOICE: Enter a number from 0 to 8.")
        return 0
