# MiniOS Explanation of Features (`explanation_of_features.md`)

This document provides a complete technical breakdown of every implemented feature across **M0 through M6** (Core, Stretch, and Bonus `--animate`) in **MiniOS**: what each feature does, its verified outputs/test coverage, and the underlying operating systems theory, data structures, and algorithms.

---

## Verification Summary (Current Codebase)

- **Automated Test Suite**: `python3 -m unittest discover -s tests -p "test_*.py" -v` -> **87 tests across 9 test files** (`test_m0_pcb.py`: 11, `test_m0_shell.py`: 11, `test_m1_scheduler.py`: 14, `test_m2_sync.py`: 7, `test_m3_banker.py`: 11, `test_m4_memory.py`: 11, `test_m5_probe.py`: 10, `test_m6_bench.py`: 10, `test_integration.py`: 2).
- **Live Linux Probe Artifacts**: [`results/probe.csv`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/results/probe.csv) and [`results/system.txt`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/results/system.txt) captured on Linux `7.0.0-43-generic`.
- **Benchmark Telemetry**: [`results/bench.csv`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/results/bench.csv) (300 rows: 3 workloads x 10 seeds x 10 policies) verified with `python3 analysis.py --dry-run`.

---

## M0: Process Management, Kernel Dispatcher & Crash-Proof Shell

**Files**: [`minios/errors.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/errors.py), [`minios/pcb.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/pcb.py), [`minios/kernel.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/kernel.py), [`minios/shell.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/shell.py), [`minios/__main__.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/__main__.py)

### What It Does & What Is Working
- **Interactive & Scripted CLI (`python3 -m minios`)**:
  - Interactive REPL with prompt `minios> ` (`MiniOSShell.run_interactive()`), handling `EOF` (Ctrl-D) and `KeyboardInterrupt` cleanly.
  - Script mode `--script <file>` (`MiniOSShell.run_script()`), ignoring blank lines and `#` comments (inline `#` comments supported via `shlex.split(..., comments=True)`).
  - Deterministic seed flag `--seed <N>` stored on `MiniOSKernel.seed`.
  - Direct subcommands `probe` and `bench` for non-interactive experiments.
- **Process Table & Lifecycle Commands**:
  - `help [command]`: Lists all 24 registered commands or usage for a specific command.
  - `load <file>`: Loads and validates CSV files with exact header `pid,name,arrival,burst,priority` (e.g., [`workloads/sample.csv`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/workloads/sample.csv)). Preserves existing process table if validation fails.
  - `ps`: Prints aligned table (`PID  NAME  STATE  ARRIVAL  BURST  REMAINING  PRIORITY  PPID`).
  - `spawn <name> <arrival> <burst> <priority>`: Allocates next PID, creates `NEW` PCB, and admits it to `READY`.
  - `kill <pid>`: Transitions active process to `TERMINATED`; excluded from subsequent `sched` runs.
  - `reset`: Reinitializes `ProcessTable`, `BankerManager`, `ContiguousMemoryManager`, and `PagedMemoryManager`.
  - `exit`: Sets `kernel.should_exit = True` and terminates the REPL/script cleanly.
- **Stretch Features**:
  - `fork <pid>`: Duplicates an active parent PCB into a new child PCB (`parent_pid` and `parent.children` linked, admitted as `READY`).
  - `ps --tree`: Renders an ASCII hierarchy tree (`|--` and `` `-- `` branches).
  - `log`: Prints chronological state transitions (`tick 0: Alpha (PID 1) NEW -> READY`).
- **Crash-Proofing (C6)**: Unclosed quotes (`spawn "unclosed`), unknown commands, non-integer arguments, negative values, or missing files return `ERR <code>: <message>` (`SYNTAX`, `UNKNOWN_CMD`, `INVALID_ARG`, `INVALID_CSV`, `DUPLICATE_PID`, `PROC_NOT_FOUND`, `INVALID_STATE`, `INVALID_TRANSITION`, `FILE_NOT_FOUND`, `IO_ERROR`, `BANKER_ERROR`, `UNAVAILABLE`, `INTERNAL`) without raising unhandled exceptions.

### Why & How It Works
- **Five-State Process Model**: `ProcessState` (`NEW`, `READY`, `RUNNING`, `WAITING`, `TERMINATED`) mirrors the OS process lifecycle (Silberschatz Ch. 3). `ProcessTable.transition()` validates every transition against `VALID_TRANSITIONS` so illegal moves (such as `TERMINATED -> READY`) are rejected.
- **Template Isolation (`PCB.clone()`)**: Loaded or spawned PCBs remain canonical templates in `ProcessTable`; scheduling clones active PCBs before execution so running `sched fcfs` followed by `sched sjf` or `sched rr 4` never corrupts remaining burst times or states.
- **Dispatch Boundary**: `MiniOSShell` tokenizes lines and delegates to `MiniOSKernel.execute(tokens)`, which routes via `self._handlers` inside a uniform `try/except` wrapper returning `CommandResult`.

---

## M1: Discrete-Event CPU Scheduler

**File**: [`minios/scheduler.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/scheduler.py)

### What It Does & What Is Working
Command: `sched <algo> [quantum] [--preempt] [--aging] [--animate]`
- **Core Algorithms**:
  - `fcfs`: Non-preemptive First-Come, First-Served.
  - `sjf`: Non-preemptive Shortest Job First.
  - `srtf`: Preemptive Shortest Remaining Time First.
  - `rr <quantum>`: Round Robin with positive integer time quantum.
  - `priority`: Non-preemptive priority scheduling (lower integer = higher priority).
- **Stretch Algorithms & Flags**:
  - `priority --preempt`: Preemptive priority scheduling (re-evaluates priority every tick).
  - `priority --aging` (and `--preempt --aging`): Aging prevents starvation by decrementing effective priority (`max(0, eff_priority - 1)`) every `aging_interval` ticks (default `DEFAULT_PRIORITY_AGING_INTERVAL = 4`) while waiting in the ready queue.
  - `mlfq`: 3-level Multi-Level Feedback Queue:
    - Queue 0: Round Robin (`q = 4`)
    - Queue 1: Round Robin (`q = 8`)
    - Queue 2: FCFS (`q = None`)
    - Demotion occurs when a process exhausts its queue's quantum; periodic aging boost (`DEFAULT_MLFQ_AGING_INTERVAL = 20`) promotes all Q1/Q2 processes back to Q0 and resets quantum usage.
- **Bonus `--animate`**: `animate_gantt()` replays progressive Gantt frames (`GANTT: [0-P1-4]`, then `[0-P1-4] [4-P2-7]`, ...) followed by the metrics table and summary line. Uses `\r` carriage return on TTYs and newline frames on non-TTY/captured streams.
- **Verified Exact Output on [`workloads/sample.csv`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/workloads/sample.csv)** (`P1: 0,5,2`, `P2: 1,3,1`, `P3: 2,8,4`, `P4: 3,6,3`):

| Algorithm | Gantt Chart | `AVG_WT` | `AVG_TAT` | `AVG_RT` | `CPU_UTIL` | `THROUGHPUT` | `SWITCHES` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `fcfs` | `[0-P1-5] [5-P2-8] [8-P3-16] [16-P4-22]` | `5.75` | `11.25` | `5.75` | `100.00%` | `0.18` | `3` |
| `sjf` | `[0-P1-5] [5-P2-8] [8-P4-14] [14-P3-22]` | `5.25` | `10.75` | `5.25` | `100.00%` | `0.18` | `3` |
| `srtf` | `[0-P1-1] [1-P2-4] [4-P1-8] [8-P4-14] [14-P3-22]` | `5.00` | `10.50` | `4.25` | `100.00%` | `0.18` | `4` |
| `rr 4` | `[0-P1-4] [4-P2-7] [7-P3-11] [11-P4-15] [15-P1-16] [16-P3-20] [20-P4-22]` | `9.25` | `14.75` | `4.00` | `100.00%` | `0.18` | `6` |
| `priority` | `[0-P1-5] [5-P2-8] [8-P4-14] [14-P3-22]` | `5.25` | `10.75` | `5.25` | `100.00%` | `0.18` | `3` |
| `mlfq` | `[0-P1-4] [4-P2-7] [7-P3-11] [11-P4-15] [15-P1-16] [16-P3-20] [20-P4-22]` | `9.25` | `14.75` | `4.00` | `100.00%` | `0.18` | `6` |

### Why & How It Works
- **Discrete Integer Tick Clock (C2)**: Simulation advances strictly by `sim.tick += 1` inside `_execute_tick()` with zero `time.sleep()` calls.
- **Deterministic Tie-Breaking & Quantum Ordering (C5)**:
  - Unarrived processes are sorted by `(arrival, pid)` in `sim.pending`.
  - SJF, SRTF, and Priority break ties using `(primary_key, arrival, pid)` (earliest arrival first, then lowest PID).
  - In RR and MLFQ, `_admit_arrivals(sim, ...)` executes **before** checking `quantum_used >= quantum`, ensuring a process arriving at tick `t` enters the ready queue ahead of a process whose quantum expires at tick `t`.
- **Context Switches & Idle Time**: `_execute_tick()` records `[start-IDLE-end]` whenever no process is ready and counts a context switch whenever `sim.last_pid is not None and chosen.pcb.pid != sim.last_pid` (including switches across `IDLE` gaps).
- **Metrics Formulas**:
  - `TAT = CT - Arrival`, `WT = TAT - Burst`, `RT = FirstRun - Arrival`
  - `CPU_UTIL = (busy_ticks / total_time) * 100`, `THROUGHPUT = N / total_time`
  - `jains_index = (sum(wt_i))^2 / (N * sum(wt_i^2))` (in `(0, 1]`, where `1.0` means equal waiting time for all jobs).

---

## M2: Concurrency & Synchronization Lab

**File**: [`minios/sync_lab.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/sync_lab.py)

### What It Does & What Is Working
Command: `sync <problem> [threads] [seconds] [--deadlock]` (7/7 tests passing in `tests/test_m2_sync.py`):
1. **`sync bounded-buffer [pairs] [seconds]`**:
   - Runs `pairs` producer and `pairs` consumer `threading.Thread` workers (default `2` pairs = 4 threads, `2.0s`) sharing a capacity-5 `collections.deque`.
   - Observed run (`pairs=2, seconds=0.40`): `Produced: 55 | Consumed: 50 | Remaining: 5 | Max Buffer Occupancy: 5/5 | Violations: 0`.
2. **`sync race [threads]`**:
   - Runs two phases of `1,000,000` increments per thread (`2,000,000` expected for 2 threads).
   - Observed run (`threads=2`):
     - `Without Lock -> Total: 1,000,000 | Lost updates: 1,000,000 | Time: 0.205s`
     - `With Lock    -> Total: 2,000,000 | Lost updates: 0 | Time: 4.753s`
3. **`sync philosophers [N] [seconds]`** (Deadlock-Free, default `N=5`):
   - Runs `N` real threads competing for `N` chopstick `threading.Lock` objects.
   - Observed run (`N=5, seconds=0.40`): `Meals eaten: P0=28, P1=32, P2=33, P3=32, P4=28 | Every philosopher ate at least once: YES`.
4. **Stretch — `sync philosophers [N] [seconds] --deadlock`**:
   - Deliberately induces circular wait across all `N` philosophers, detects the Wait-For cycle via a background watchdog, and cleans up all locks/threads.
   - Observed run (`N=5, seconds=1.00`): `Deadlock Detected: YES | Wait-For Cycle: P0 -> P1 -> P2 -> P3 -> P4 -> P0`.
5. **Stretch — `sync readers-writers [threads] [seconds]`**:
   - Runs concurrent readers and exclusive writers with strict writer priority (default 3 readers, 2 writers; if `threads` is given, `writers = max(1, threads // 2)` and `readers = threads - writers`).
   - Observed run (`readers=3, writers=2, seconds=0.40`): `Read ops: 30 | Write ops: 18 | Max concurrent readers: 3 | Reader yields to waiting writer: 34 | Mutual exclusion violations: 0`.

### Why & How It Works
- **Real OS Synchronization Primitives (C3)**: Uses `threading.Thread`, `threading.Lock`, `threading.Semaphore`, `threading.Condition`, `threading.Barrier`, `threading.Event`, and `queue.Queue`.
- **Bounded-Buffer Synchronization**: Classic Dijkstra/Silberschatz semaphore pattern (`empty = Semaphore(5)`, `full = Semaphore(0)`, `mutex = Lock()`). Producers wait on `empty` before acquiring `mutex` and release `full`; consumers wait on `full` before acquiring `mutex` and release `empty`, avoiding deadlock from nested lock-then-semaphore ordering. Timeout polling (`POLL_INTERVAL_S = 0.05s`) lets threads exit promptly when `stop_event` is set.
- **Python 3.12 Race Exposure**: Splitting the increment into `tmp = counter`, `if (i & 511) == 0: time.sleep(0)`, `counter = tmp + 1` forces thread scheduling preemption between the read and write even under Python 3.12's GIL bytecode check interval.
- **Resource Hierarchy vs. Circular Wait**: Deadlock-free Dining Philosophers always acquire `min(left, right)` before `max(left, right)`, breaking Coffman's *Circular Wait* condition. With `--deadlock`, all threads acquire `left` simultaneously and synchronize at `threading.Barrier(N)` before requesting `right`, guaranteeing circular wait; the watchdog inspects `(holding, waiting_for)` and runs `_find_wait_for_cycle()` to break the deadlock via `abort_event`.
- **Writer-Priority Monitor (`WriterPriorityRWLock`)**: Uses a `threading.Condition` where `acquire_read()` waits while `active_writer or waiting_writers > 0`, ensuring waiting writers block new readers from jumping ahead and starving writers.
- **Thread-Safe Event Logging**: `SyncEventLogger` pushes timestamped strings into a FIFO `queue.Queue` and drains up to 200 lines at completion, preventing garbled `stdout` interleaving and ensuring zero leaked threads via `_join_threads()`.

---

## M3: Deadlock Avoidance & Detection (`minios/banker.py`)

**File**: [`minios/banker.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/banker.py)

### What It Does & What Is Working
Commands: `bankers <file>`, `request <pid> <r1 r2 ...>`, `detect` (11/11 tests passing in `tests/test_m3_banker.py`):
- **`bankers workloads/bankers.txt`**: Loads `available`, `allocation`, and `max` matrices, prints the `Need` matrix and safety sequence:
  - `Available: [3 3 2]`
  - `Need`: `P0=[7,4,3]`, `P1=[1,2,2]`, `P2=[6,0,0]`, `P3=[0,1,1]`, `P4=[4,3,1]`
  - Output: `SAFE: <P1,P3,P4,P0,P2>`
- **`request <pid> <r1 r2 ...>`** (verified on [`workloads/bankers.txt`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/workloads/bankers.txt)):
  - `request 1 1 0 2` -> `GRANTED` (trial allocation leaves system safe)
  - `request 0 3 3 0` -> `DENIED (insufficient available)`
  - `request 0 0 2 0` -> `DENIED (unsafe state)` (rolls back trial allocation cleanly)
  - `request 4 9 0 0` (exceeding `Need[4] = [4,3,1]`) -> `DENIED (exceeds need)`
- **Stretch — `detect`** (`detect_deadlock()`):
  - Runs the $O(m \cdot n^2)$ Deadlock Detection Algorithm on allocation/request matrices, builds a directed **Wait-For Graph** (`Pi -> Pj` when `Pi` needs more of resource `r` than `Work[r]` while `Pj` holds `alloc[j][r] > 0`), and enumerates canonical Wait-For cycles via DFS (`_find_cycles()`).
  - Returns `NO DEADLOCK: all processes can finish` on safe states, or `DEADLOCK DETECTED: P1, P2, ...` with edges and cycles on deadlocked states.

### Why & How It Works
- **Banker's Safety Algorithm**: Initializes `Work = Available[:]` and `Finish = [False] * n`, repeatedly finds an unfinished `Pi` with `Need[i] <= Work`, simulates completion (`Work += Allocation[i]`, `Finish[i] = True`), and returns `SAFE` iff `all(Finish)` is `True`.
- **Resource-Request Transaction & Rollback**: Verifies `Request <= Need[pid]` and `Request <= Available` before tentatively subtracting `Request` from `Available`/`Need[pid]` and adding to `Allocation[pid]`. If `check_safety()` returns `False`, the state is atomically restored so unsafe requests never leave partial mutations.
- **Deadlock Detection vs. Avoidance**: Unlike Banker's Safety check (which marks `Finish = [False] * n`), `detect_deadlock()` initializes `Finish[i] = True` for processes with zero allocated resources (`all(alloc[i][j] == 0)`), then tests whether remaining processes can satisfy `Request[i] <= Work`. Any process still `False` when progress stops is deadlocked.

---

## M4: Memory Management Subsystem

**File**: [`minios/memory.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/memory.py)

### What It Does & What Is Working
Commands: `mem [init <KB>]`, `malloc <pid> <KB> <first|best|worst>`, `free <pid>`, `pagesize <bytes>`, `pagetable <pid> <f0 f1 ...>`, `translate <pid> <logical> [--tlb]`, `tlb [reset]`, `pagerep <fifo|lru|opt|belady> [frames] [ref...]` (11/11 tests passing in `tests/test_m4_memory.py`):
- **Contiguous Allocation (`ContiguousMemoryManager`)**:
  - Tracks `[start, end)` `MemorySegment` blocks (`pid` or `FREE`).
  - `first`: Picks lowest-address free hole `>= size_kb`.
  - `best`: Picks smallest sufficient free hole (ties broken by lowest start address).
  - `worst`: Picks largest free hole (ties broken by lowest start address).
  - `free <pid>`: Releases allocation and coalesces adjacent `FREE` segments.
  - `mem`: Displays segment table + `External Fragmentation: <sum> KB (Sum of holes: <sum> KB, Largest hole: <max> KB, Holes: <k>)`.
- **Paging & Exact Self-Check (`PagedMemoryManager`)**:
  - With `pagesize 4096` and `pagetable 1 5 2 7 1`:
    - `translate 1 9000` -> `PAGE=2 OFFSET=808 FRAME=7 PHYSICAL=29480`
    - `translate 1 16400` -> `INVALID: page beyond page table`
- **Stretch — 4-Entry LRU TLB & EAT (`--tlb`, `tlb [reset]`)**:
  - Caches `(pid, page) -> frame` with capacity 4 (`OrderedDict` LRU eviction).
  - Computes hit ratio $h$ and Effective Access Time (`EAT = h*(10+100) + (1-h)*(10+200)` ns).
  - Verified example (5 translations: `9000, 1000, 9000, 4096, 9000`): `hits=2, misses=3, hit_ratio=0.4000 (40.00%), EAT=170.00 ns`.
- **Stretch — Page Replacement & Belady's Anomaly (`pagerep`)**:
  - Simulates `fifo`, `lru`, and `opt` with step-by-step trace tables (`STEP`, `PAGE`, `RESULT`, `EVICTED`, `FRAMES`).
  - Verified on `7 0 1 2 0 3 0 4 2 3 0 3 2` with `3` frames: `FIFO` = `10` faults (`76.92%`), `LRU` = `9` faults (`69.23%`), `OPT` = `7` faults (`53.85%`).
  - `pagerep belady`: Demonstrates Belady's anomaly on `[1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5]`: FIFO with `3` frames = `9` faults vs. `4` frames = `10` faults (`OBSERVED`).

### Why & How It Works
- **Dynamic Storage Allocation & Coalescing**: Splitting a free hole inserts `[allocated, remainder]`; `_coalesce_holes()` scans segments linearly on `free()` and merges adjacent `FREE` nodes, directly modeling external fragmentation (free memory exists in total, yet may not be contiguous).
- **Paging Hardware & TLB EAT**: Logical address splits via integer division (`page = addr // pagesize`, `offset = addr % pagesize`). A TLB hit avoids the extra memory read for the page table (`10 + 100 = 110 ns`), whereas a TLB miss pays both TLB lookup, page table read, and data read (`10 + 200 = 210 ns`).
- **Stack vs. Non-Stack Replacement Algorithms**: OPT and LRU satisfy the inclusion property (*stack algorithms*), so adding frames never increases page faults. FIFO does not satisfy the inclusion property, enabling Belady's anomaly.

---

## M5: Real Linux Kernel Validation Probe

**File**: [`minios/probe.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/probe.py)

### What It Does & What Is Working
Command: `probe [--no-pin] [--duration S] [--policy P] [--compare-cores]` or `python3 -m minios probe` (10/10 tests passing in `tests/test_m5_probe.py`):
- Launches **6 concurrent child processes** (3 `cpu`-bound modular arithmetic loops, 3 `io`-bound temp-file write/read + 5 ms sleep loops) at `nice` levels `0`, `5`, and `10`, pinned to CPU core `0` by default via `taskset -c 0` + `os.sched_setaffinity(0, {0})`.
- Writes [`results/probe.csv`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/results/probe.csv) (10-column schema) and [`results/system.txt`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/results/system.txt) (`uname -r`, `ps -eo pid,ni,pri,stat,comm`, `pstree -p`).
- **Verified Live Observation on Linux `7.0.0-43-generic`** ([`results/probe.csv`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/results/probe.csv)):

| Group | Nice | PID | Wall (s) | User (s) | Sys (s) | Voluntary CS | Non-Voluntary CS | Policy | Core |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `cpu` | `0` | `27` | `1.5024` | `1.0800` | `0.0000` | `254` | `545` | `SCHED_OTHER` | `0` |
| `cpu` | `5` | `28` | `1.5106` | `0.3800` | `0.0000` | `253` | `223` | `SCHED_OTHER` | `0` |
| `cpu` | `10` | `29` | `1.5035` | `0.1600` | `0.0000` | `253` | `82` | `SCHED_OTHER` | `0` |
| `io` | `0` | `30` | `1.5002` | `0.0500` | `0.0000` | `539` | `32` | `SCHED_OTHER` | `0` |
| `io` | `5` | `31` | `1.5026` | `0.0500` | `0.0000` | `542` | `20` | `SCHED_OTHER` | `0` |
| `io` | `10` | `32` | `1.5036` | `0.0500` | `0.0000` | `539` | `24` | `SCHED_OTHER` | `0` |

- **Key Linux CFS Findings**:
  - On a single pinned core (`core 0`), CPU-bound tasks show clear **CFS nice-weight CPU share differentiation**: `nice=0` received `1.08s` user CPU, `nice=5` received `0.38s` (~`0.35x` of `nice=0`), and `nice=10` received `0.16s` (~`0.15x`), closely matching Linux CFS's ~1.25x weight ratio per nice step ($1.25^{-5} \approx 0.33$, $1.25^{-10} \approx 0.11$).
  - CPU-bound tasks incur predominantly **non-voluntary context switches** (`545` at `nice=0`, preempted at CFS slice expiry), whereas I/O-bound tasks incur predominantly **voluntary context switches** (`539–542`, blocking on `sleep`/I/O) and consume almost identical minimal CPU (`0.05s`) regardless of `nice`.
  - Live `ps` output in [`results/system.txt`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/results/system.txt) confirms `R+`/`RN+` runnable states for CPU workers and `S+`/`SN+` sleeping states for I/O workers.
- **Stretch Features**:
  - `--policy SCHED_BATCH | SCHED_RR | SCHED_FIFO`: Attempts `os.sched_setscheduler()`; falls back gracefully to `SCHED_OTHER` if `EPERM` occurs without `CAP_SYS_NICE`.
  - `--compare-cores`: Runs 1-core (`taskset -c 0`) vs. all-cores comparison and summarizes total CPU-group `user_time_s`.

### Why & How It Works
- **Race-Free `/proc` Accounting**: Workers pause on `stdin` after printing `READY` (synchronizing simultaneous start via `GO`) and pause again after printing `DONE <json>` **before** exiting. The parent reads `/proc/<pid>/status` (`voluntary_ctxt_switches`, `nonvoluntary_ctxt_switches`) and `/proc/<pid>/stat` (`utime`, `stime` divided by `os.sysconf("SC_CLK_TCK")`) while the child is still alive, then sends `EXIT` and calls `proc.wait()`.
- **Safe `stat` Parsing**: `parse_proc_stat()` scans from `rfind(")")` so binary/command names with spaces or parentheses cannot corrupt field offsets.

---

## M6: Benchmarking, Statistical Analysis & Queueing Verification

**Files**: [`minios/bench.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/bench.py), [`analysis.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/analysis.py)

### What It Does & What Is Working
Commands: `bench [--seeds N] [--processes M]`, `python3 -m minios bench`, and `python3 analysis.py [--dry-run]` (10/10 tests passing in `tests/test_m6_bench.py`):
- **Synthetic Workloads (`generate_workload`, 50 processes each, seeded)**:
  - `cpu-heavy`: bursts `20..50`, interarrival `0..12`, priority `0..9`.
  - `interactive`: bursts `1..6`, interarrival `0..3`, priority `0..9`.
  - `mixed`: 80% short bursts (`1..6`) + 20% long bursts (`20..50`), shuffled, interarrival `0..5`, priority `0..9`.
- **Parameter Sweep (`run_benchmark_suite`)**: Evaluates `fcfs`, `sjf`, `srtf`, `priority`, `mlfq`, and `rr` (`quantum` in `1, 2, 4, 8, 16`) across 10 seeds (`0..9`) -> **300 rows** written to [`results/bench.csv`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/results/bench.csv).
- **Verified 10-Seed (50-Process, `base_seed=0`) Benchmark Results & Recommendations** (from `python3 analysis.py --dry-run`):
  - **`cpu-heavy` -> Recommended: `srtf`** (minimizes batch waiting/turnaround time):
    - `WT = 579.43 +/- 26.33` ticks, `TAT = 614.50 +/- 27.31` ticks, `RT = 569.89 +/- 22.58` ticks, `CPU = 100.00%`, `Switches = 50.4` (`Jain's = 0.5798`).
    - Compare `fcfs` (`WT=700.67`, `Switches=49.0`, `Jain's=0.7385`) vs. `rr(q=1)` (`WT=1230.76`, `RT=23.38`, `Switches=1746.9`, `Jain's=0.9508`): small quanta slash response time but double waiting time and explode context switches (`1746.9` vs `49.0`).
  - **`interactive` -> Recommended: `rr(q=1)`** (minimizes interactive response time):
    - `WT = 60.44 +/- 8.76` ticks, `TAT = 63.84 +/- 8.90` ticks, `RT = 14.91 +/- 1.68` ticks, `CPU = 99.66%`, `Switches = 167.7` (`Jain's = 0.7060`).
    - As `q` grows (`1 -> 2 -> 4 -> 8 -> 16`), `interactive` RR switches fall (`167.7 -> 96.3 -> 64.8 -> 49.0 -> 49.0`), converging to `fcfs` once `q >= 8` exceeds max burst `6`.
  - **`mixed` -> Recommended: `srtf`** (balances fast short-job response with low overall waiting time):
    - `WT = 49.21 +/- 3.68` ticks, `TAT = 59.01 +/- 4.07` ticks, `RT = 44.95 +/- 3.42` ticks, `CPU = 99.96%`, `Switches = 57.3`.
    - Note the fairness trade-off: `srtf` achieves `49.21` mean WT but has `Jain's = 0.2101` (`MAX_WT = 382.8`) because long bursts wait behind short bursts; `mlfq` achieves much lower `RT = 40.52` and higher `Jain's = 0.4854` (`WT = 117.26`).
- **Little's Law Verification (`verify_littles_law`)**:
  - Verified exact identity $L = \lambda W$ and $L_q = \lambda W_q$ on all 3 workloads (`seed=0`, `fcfs`):
    - `cpu-heavy`: $\lambda = 0.0272$, $W = 784.36$, $L_{\text{obs}} = 21.3489 = \lambda W$ (`err = 0.00e+00`) -> `HOLDS`
    - `interactive`: $\lambda = 0.2793$, $W = 54.90$, $L_{\text{obs}} = 15.3352 = \lambda W$ (`err = 0.00e+00`) -> `HOLDS`
    - `mixed`: $\lambda = 0.0982$, $W = 156.20$, $L_{\text{obs}} = 15.3438 = \lambda W$ (`err = 1.78e-15`) -> `HOLDS`
- **Starvation & Aging Verification (`demonstrate_starvation_and_aging`)**:
  - 20 continuous high-priority jobs (`priority=0, burst=4`) vs. `LowPrio` (`priority=10, burst=6`):
    - Without aging: `LowPrio WT = 80` ticks (`CT = 86`).
    - With aging (`aging_interval=4`): `LowPrio WT = 40` ticks (`CT = 46`) — waiting time cut in half (`40` ticks saved).
- **Plot Generation (`analysis.py`)**:
  - Computes 95% confidence intervals via `mean +/- t_{0.975, n-1} * (s / sqrt(n))` using exact Student's $t$ critical values (`_T_CRIT_95`, e.g., `2.262` for $n=10, \text{df}=9$).
  - When `pandas` and `matplotlib` are installed, renders `avg_wt_by_algo.png`, `rr_quantum_sweep.png`, and `metrics_tradeoff.png` into `results/plots/`; when absent, `python3 analysis.py --dry-run` computes and prints the full statistical report in pure stdlib.


---

## Complete Line-by-Line Code Walkthrough & Change-Request Playbook

This section explains **every file, class, function, and line range** in the codebase so you can explain any line during the viva (Constraint C10) and quickly locate exactly where to edit if the instructor issues **Change Request A/B** or asks for a live modification.

---

### 1. [`minios/errors.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/errors.py) (Lines 1–49)
- **L8–19 (`MiniOSError`)**: Subclass of `Exception` storing `.code` (e.g., `"INVALID_CSV"`) and `.message`. `.format()` returns `"ERR <code>: <message>"` to satisfy **Constraint C6**.
- **L21–49 (`CommandResult`)**: Dataclass returned by every kernel handler (`success`, `output`, `error_code`, `error_msg`). Factories `.ok(output)`, `.error(code, msg)`, and `.from_exception(exc)` ensure callers never have to format error prefixes manually.
- **How to Modify**: To change the global error format (e.g., `[ERROR]` instead of `ERR`), edit L14, L18, and L49.

### 2. [`minios/pcb.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/pcb.py) (Lines 1–385)
- **L12 (`CSV_HEADER`)**: Expected CSV columns `["pid", "name", "arrival", "burst", "priority"]`.
- **L15–38 (`ProcessState` & `VALID_TRANSITIONS`)**: Five-state enum (`NEW`, `READY`, `RUNNING`, `WAITING`, `TERMINATED`) and an explicit state transition adjacency dictionary preventing illegal transitions (like `TERMINATED -> READY`).
- **L41–73 (`PCB`)**: Holds `pid`, `name`, `state`, `arrival`, `burst`, `remaining`, `priority`, `first_run_time=-1`, `finish_time=-1`, `parent_pid=None`, `children=[]`. `.clone()` deep-copies the PCB and its `children` list so simulations never mutate loaded workload templates.
- **L75–105 (`_parse_int`, `_validate_int_arg`)**: Strict bounds/type guards (rejecting `bool` since `isinstance(True, int)` is `True` in Python!).
- **L107–153 (`ProcessTable.__init__`, `reset`, `get`, `get_all`, `clone_all`, `transition`)**: `transition()` (L136–153) verifies `new_state in VALID_TRANSITIONS[old_state]`, sets `first_run_time = tick` on first `RUNNING`, sets `finish_time = tick` on `TERMINATED`, and appends `"tick <t>: <name> (PID <pid>) <OLD> -> <NEW>"` to `transition_log`.
- **L154–228 (`load_csv`, `_parse_csv_content`, `_parse_csv_row`)**: Parses the entire CSV into `loaded` **before** calling `self.reset()` (L167), guaranteeing transactional safety if the file is malformed. Validates `pid >= 1`, unique PIDs, non-empty `name`, `arrival >= 0`, `burst >= 1`, `priority >= 0`.
- **L229–299 (`spawn`, `kill`, `fork`)**: `spawn()` creates `NEW` then calls `transition(..., READY)`; `kill()` validates active state and transitions to `TERMINATED`; `fork()` duplicates parent attributes (`arrival`, `burst`, `remaining`, `priority`), assigns `_next_pid`, links `parent.children` & `child.parent_pid`, and admits child to `READY`.
- **L301–385 (`format_ps`, `format_tree`, `_append_tree_children`, `format_log`)**: `format_ps()` formats `PID NAME STATE ARRIVAL BURST REMAINING PRIORITY FIRST_RUN FINISH PPID`; `format_tree()` finds root PCBs and recursively renders `|--` and `` `-- `` ASCII branches.
- **Change Playbook**:
  - *Add a new CSV column (e.g., `io_freq`)*: Update `CSV_HEADER` (L12), add field to `PCB` (L42) & `clone()` (L60), parse in `_parse_csv_row()` (L199).
  - *Allow priority/burst = 0 or negative nice*: Adjust `minimum` in `_parse_csv_row()` (L216–218).

### 3. [`minios/scheduler.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating%20System/Lab/Project/MiniOS/minios/scheduler.py) (Lines 1–546)
- **L14–25 (Constants)**: `SUPPORTED_ALGORITHMS`, `MLFQ_QUANTA = (4, 8, None)`, `DEFAULT_PRIORITY_AGING_INTERVAL = 4`, `DEFAULT_MLFQ_AGING_INTERVAL = 20`.
- **L27–88 (`ProcessMetrics`, `ScheduleResult`)**: `.format_output()` (L59–76) formats the exact C7 output (`GANTT: ...`, `PID CT TAT WT RT`, and `AVG_WT=... AVG_TAT=... AVG_RT=... CPU_UTIL=...% THROUGHPUT=... SWITCHES=...`). `.format_animation_frames()` (L78–87) builds progressive prefixes for `--animate`.
- **L90–116 (`_SimProcess`, `_SimulationState`)**: Wraps each cloned PCB with mutable `eff_priority`, `queue_level`, `quantum_used`, `wait_ticks`. `pending` is pre-sorted by `(arrival, pid)` (Constraint C5).
- **L118–180 (`_validate_inputs`)**: Validates algorithm/quantum/aging_interval, rejects empty workloads or duplicate/invalid PIDs, clones PCBs, and resets simulation fields.
- **L182–236 (`_admit_arrivals`, `_record_gantt_tick`, `_execute_tick`)**:
  - `_admit_arrivals()` pops all processes whose `arrival == sim.tick` into the ready queue.
  - `_execute_tick()` advances `sim.tick += 1`, records `IDLE` if `chosen is None`, increments `sim.switches` whenever `sim.last_pid is not None and chosen.pcb.pid != sim.last_pid`, records `first_run_time` on first tick, decrements `remaining`, and sets `finish_time = sim.tick + 1` on completion.
- **L238–350 (`_simulate_fcfs`, `_simulate_sjf`, `_simulate_srtf`, `_simulate_rr`, `_simulate_priority`)**:
  - `_simulate_sjf` picks `min(ready, key=(burst, arrival, pid))` only when `sim.running is None`.
  - `_simulate_srtf` returns `sim.running` to `ready` every tick before picking `min(ready, key=(remaining, arrival, pid))` (preemptive).
  - `_simulate_rr` calls `_admit_arrivals(sim, ready)` (L294) **before** checking `quantum_used >= quantum` (L295) — enforcing C5 so arriving processes precede quantum-expired processes.
  - `_simulate_priority` supports `preempt` (re-evaluates every tick) and `aging` (increments `wait_ticks` for ready processes after each tick and decrements `eff_priority` toward `0` every `aging_interval` ticks).
- **L353–408 (`_promote_mlfq_queues`, `_simulate_mlfq`)**: 3-queue MLFQ (`Q0` q=4, `Q1` q=8, `Q2` FCFS). On quantum expiry, demotes `queue_level = min(2, queue_level + 1)`. Every `aging_interval` ticks (`sim.tick > 0 and sim.tick % aging_interval == 0`), promotes Q1/Q2 to Q0. If a higher queue becomes non-empty, preempts running process back to the front (`appendleft`) of its queue.
- **L410–476 (`_compute_jains_index`, `_build_result`)**: Computes `CT`, `TAT = CT - arrival`, `WT = TAT - burst`, `RT = first_run - arrival`, Jain's fairness index, `cpu_util`, and `throughput`.
- **L478–546 (`schedule`, `animate_gantt`)**: Public entry points. Note `time.sleep(delay)` appears ONLY in post-simulation `animate_gantt()` (L538), keeping all `_simulate_*` functions pure integer-tick (C2).
- **Change Playbook**:
  - *Change MLFQ quanta or aging boost period*: Edit `MLFQ_QUANTA` (L22) or `DEFAULT_MLFQ_AGING_INTERVAL` (L24).
  - *Add a new algorithm (e.g., HRRN)*: Add name to `SUPPORTED_ALGORITHMS` (L14), write `_simulate_hrrn()`, and dispatch in `schedule()` (L490–512).
  - *Count context switch overhead ticks (e.g., 1 tick penalty)*: Add penalty tick logic in `_execute_tick()` (L215–217) whenever `sim.switches` increments.

### 4. [`minios/sync_lab.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating System/Lab/Project/MiniOS/minios/sync_lab.py) (Lines 1–632)
- **L12–62 (`SyncEventLogger`, `_BufferStats`, `_join_threads`, `_format_report`)**: Thread-safe `queue.Queue` logger preventing mangled console output across concurrent threads.
- **L64–153 (`run_bounded_buffer`)**: Uses `mutex = threading.Lock()`, `empty = threading.Semaphore(capacity)`, `full = threading.Semaphore(0)`, `stop_event = threading.Event()`. Acquire uses `timeout=POLL_INTERVAL_S` (0.05s) so workers exit cleanly when `stop_event` fires.
- **L155–239 (`_run_counter_phase`, `run_race`)**: Uses `threading.Barrier(threads)` so threads start simultaneously, then executes read-yield-write (`tmp = counter`, `if (i & 511) == 0: time.sleep(0)`, `counter = tmp + 1`) first unlocked, then with `threading.Lock()`.
- **L241–448 (`_find_wait_for_cycle`, `_run_philosophers_safe`, `_run_philosophers_deadlock`, `run_philosophers`)**:
  - Safe mode (L261–330) breaks Coffman's Circular Wait by always locking `min(left, right)` before `max(left, right)`.
  - Deadlock mode (L332–433) locks `left`, waits on `Barrier(N)` so all N hold `left`, updates `holding`/`waiting_for`, and relies on a `watchdog` thread (L377–409) to detect the cycle via `_find_wait_for_cycle()` and set `abort_event` so all threads release locks and exit cleanly.
- **L450–601 (`WriterPriorityRWLock`, `run_readers_writers`)**: Monitor using `threading.Condition()`. `acquire_read()` waits on `active_writer or waiting_writers > 0` (L464) so waiting writers block incoming readers.
- **L603–632 (`run_sync`)**: Unified dispatcher mapping `"bounded-buffer"`, `"race"`, `"philosophers"`, and `"readers-writers"`.
- **Change Playbook**:
  - *Change bounded-buffer size (e.g., from 5 to 10)*: Edit `BUFFER_CAPACITY = 5` (L12).
  - *Switch Readers-Writers to Reader-Priority*: Remove `or self.waiting_writers > 0` from `acquire_read()` (L464).

### 5. [`minios/banker.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating System/Lab/Project/MiniOS/minios/banker.py) (Lines 1–435)
- **L10–97 (`BankerError`, `DeadlockReport`, vector/matrix validators)**: Input sanity checks raising `BankerError`.
- **L99–122 (`_find_cycles`)**: Canonical DFS cycle extraction across directed wait-for edges.
- **L124–259 (`BankerManager`, `load_matrices`, `load_file`, `format_need`)**: Parses `available`, `allocation`, and `max` (supporting `#` comments and multi-line/inline `available`), computes `Need[i][j] = Max[i][j] - Allocation[i][j]`, and rejects `Allocation > Max`.
- **L260–292 (`check_safety`, `format_safety`)**: Runs Banker's safety check (`work = available[:]`, `finish = [False]*n`, scans for `need[i] <= work`, releases `work += allocation[i]`).
- **L293–326 (`request_resources`)**: Implements 3-step validation: (1) `request <= need[pid]` else `"DENIED (exceeds need)"`; (2) `request <= available` else `"DENIED (insufficient available)"`; (3) trial allocate -> `check_safety()`, returning `"GRANTED"` if safe or rolling back and returning `"DENIED (unsafe state)"`.
- **L327–435 (`detect_deadlock`, `_format_deadlock_report`, `detect`)**: Marks `finish[i] = True` for processes with zero allocation, loops satisfying `req[i] <= work`, identifies deadlocked processes (`not finish[i]`), builds Wait-For edges `Pi -> Pj`, and finds cycles.
- **Change Playbook**:
  - *Use 1-based PIDs in `request` (e.g., `request 1` for `P1`)*: Adjust `pid` bounds check and index in `request_resources()` (L296–324) and formatting in `format_need()`/`format_safety()`.

### 6. [`minios/memory.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating System/Lab/Project/MiniOS/minios/memory.py) (Lines 1–578)
- **L24–187 (`MemorySegment`, `ContiguousMemoryManager`)**:
  - `init_memory()` creates one `FREE` segment `[0, size_kb)`.
  - `_select_hole_index()` selects `first` (`candidates[0]`), `best` (`min(..., key=(size, start))`), or `worst` (`max(..., key=(size, -start))`).
  - `malloc()` splits oversized holes into `[allocated, remainder]`.
  - `free()` sets `seg.pid = None` and calls `_coalesce_holes()` (L139–152) to merge adjacent free segments.
  - `get_fragmentation()` & `format_mem_map()` report sum of all free holes and largest hole.
- **L189–421 (`PageReplacementResult`, `_run_fifo_replacement`, `_run_lru_replacement`, `_run_opt_replacement`, `page_replacement`, `demonstrate_belady_anomaly`)**:
  - FIFO uses `deque` eviction; LRU tracks `last_used[page] = step`; OPT inspects `ref_string[idx + 1:]` for furthest future use.
  - `demonstrate_belady_anomaly()` compares FIFO on 3 vs 4 frames over `[1,2,3,4,1,2,5,1,2,3,4,5]` (`9` vs `10` faults).
- **L423–578 (`PagedMemoryManager`)**:
  - `set_pagesize()` and `set_pagetable()` invalidate stale TLB entries (`OrderedDict` capacity 4).
  - `_lookup_frame_with_tlb()` (L464–478) tracks `tlb_hits` / `tlb_misses`, refreshes MRU via `move_to_end(key)`, and evicts LRU via `popitem(last=False)`.
  - `translate()` computes `page = logical_addr // pagesize`, `offset = logical_addr % pagesize`, returns `"INVALID: page beyond page table"` if out of range, or `"PAGE=... OFFSET=... FRAME=... PHYSICAL=..."`.
  - `get_tlb_stats()` computes `EAT = h * (tlb + mem) + (1 - h) * (tlb + 2 * mem)` (defaults `10.0 ns` and `100.0 ns`).
- **Change Playbook**:
  - *Change TLB size or memory/TLB access times*: Edit `tlb_capacity=4` (L429) or `DEFAULT_TLB_TIME_NS` / `DEFAULT_MEM_TIME_NS` (L426–427).
  - *Add contiguous memory compaction*: Add a `compact()` method in `ContiguousMemoryManager` that shifts allocated segments to start at `0` and leaves one contiguous `FREE` hole at the end.

### 7. [`minios/probe.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating System/Lab/Project/MiniOS/minios/probe.py) (Lines 1–588)
- **L89–150 (`parse_proc_status`, `parse_proc_stat`, `read_proc_metrics`)**: Parses `voluntary_ctxt_switches`, `nonvoluntary_ctxt_switches`, and `utime`/`stime` (using `rfind(")")` to survive spaces/parentheses in `(comm)` and dividing ticks by `os.sysconf("SC_CLK_TCK")`).
- **L152–208 (`format_cpuset`, `apply_sched_policy`)**: Formats CPU sets (e.g., `{0}` -> `"0"`) and attempts `os.sched_setscheduler()` with safe `EPERM` fallback to `SCHED_OTHER`.
- **L210–293 (`_run_cpu_workload`, `_run_io_workload`, `_worker_main`)**: Child process runs either compute loop (`acc = (acc * 1664525 + i) % modulus`) or temp-file write/flush/read + `5 ms` sleep, synchronized via two stdin/stdout handshakes (`READY`/`GO` and `DONE <json>`/`EXIT`).
- **L295–505 (`_build_worker_command`, `capture_system_snapshot`, `write_probe_csv`, `format_summary_table`, `_execute_probe_batch`)**: Spawns 6 workers (`taskset -c 0` when pinned), snapshots `uname -r`, `ps -eo pid,ni,pri,stat,comm`, and `pstree -p` mid-run, reads `/proc/<pid>` **before** sending `EXIT` and calling `proc.wait()`, and cleans up children in `finally`.
- **L507–588 (`compare_pinning`, `run_probe`)**: Orchestrates single run or 1-core vs. all-cores comparison.
- **Change Playbook**:
  - *Change nice levels or worker counts*: Edit `NICE_LEVELS = (0, 5, 10)` (L40) or `GROUPS = ("cpu", "io")` (L41).

### 8. [`minios/bench.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating System/Lab/Project/MiniOS/minios/bench.py) & [`analysis.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating System/Lab/Project/MiniOS/analysis.py)
- **`minios/bench.py` (Lines 1–519)**:
  - **L18–32**: `WORKLOAD_TYPES`, `BASE_ALGORITHMS`, `RR_QUANTA = (1, 2, 4, 8, 16)`, `BENCH_CSV_HEADER`.
  - **L123–169 (`generate_workload`)**: Deterministic `random.Random(seed)` generation for `cpu-heavy` (20..50), `interactive` (1..6), and `mixed` (80% 1..6, 20% 20..50, shuffled).
  - **L183–246 (`verify_littles_law`)**: Uses a tick-level difference array `sys_diff` to compute exact time-averaged system occupancy $L_{\text{obs}}$ and queue occupancy $L_{q,\text{obs}}$ and compares against $\lambda W$ and $\lambda W_q$.
  - **L248–316 (`demonstrate_starvation_and_aging`)**: Schedules 20 high-priority jobs vs. 1 `LowPrio` job with `aging=False` (`WT=80`) vs. `aging=True, aging_interval=4` (`WT=40`).
  - **L344–519 (`run_benchmark_suite`, `write_benchmark_csv`, `format_benchmark_summary`, `run_benchmark`)**: Executes 300 runs, writes `results/bench.csv`, and prints summary table + analytical checks.
- **`analysis.py` (Lines 1–476)**:
  - **L23–102 (`_T_CRIT_95`, `mean_ci95`)**: Student's $t$ 95% confidence interval calculation in pure stdlib.
  - **L104–247 (`read_bench_csv_stdlib`, `summarize_bench_rows`, `recommend_policies`, `compute_littles_law_summary`, `format_analysis_report`)**: Pure-stdlib analytics powering `--dry-run`.
  - **L249–416 (`_require_plotting_libs`, `generate_plots`)**: Lazy `pandas`/`matplotlib` imports generating `avg_wt_by_algo.png`, `rr_quantum_sweep.png`, and `metrics_tradeoff.png`.

### 9. [`minios/kernel.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating System/Lab/Project/MiniOS/minios/kernel.py), [`minios/shell.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating System/Lab/Project/MiniOS/minios/shell.py), [`minios/__main__.py`](file:///media/emperor/New%20Volume/University/Fifth%20Semester/Operating System/Lab/Project/MiniOS/minios/__main__.py)
- **`kernel.py` (L22–541)**: `COMMAND_HELP` (L22–47), `MiniOSKernel._handlers` (L101–126) maps 24 commands; `execute()` (L128–153) catches all subsystem errors and formats `CommandResult`. Individual handlers (`handle_help` through `handle_bench`) parse tokens/flags and call the corresponding subsystem without leaking state across modules.
- **`shell.py` (L14–127)**: `MiniOSShell.execute_line()` (L47–63) splits lines via `shlex.split(stripped, comments=True)`; `run_interactive()` (L64–99) handles TTY/non-TTY streams, `EOFError`, and `KeyboardInterrupt`; `run_script()` (L100–127) executes scripts line-by-line until EOF or `exit`.
- **`__main__.py` (L14–146)**: `argparse` routing for `--script`, `--seed`, `probe`, `bench`, and interactive REPL.
- **Change Playbook (Adding a New Command)**:
  1. Add usage text to `COMMAND_HELP` in `kernel.py` (L22–47).
  2. Register `"mycmd": self.handle_mycmd` in `self._handlers` (`kernel.py` L101–126).
  3. Implement `def handle_mycmd(self, args: list[str]) -> CommandResult:` in `MiniOSKernel`.
