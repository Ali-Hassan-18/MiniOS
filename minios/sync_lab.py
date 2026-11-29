"""MiniOS M2: Synchronization Lab using real OS threads and primitives."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import queue
import threading
import time


BUFFER_CAPACITY = 5
RACE_INCREMENTS_PER_THREAD = 1_000_000
RACE_YIELD_MASK = 511
POLL_INTERVAL_S = 0.05


class SyncEventLogger:
    """Thread-safe event logger backed by a FIFO queue."""

    def __init__(self) -> None:
        self._start = time.perf_counter()
        self._queue: queue.Queue[str] = queue.Queue()

    def log(self, message: str) -> None:
        """Record a timestamped event line safely from any thread."""
        elapsed = time.perf_counter() - self._start
        self._queue.put(f"[+{elapsed:0.4f}s] {message}")

    def drain(self, max_lines: int | None = None) -> list[str]:
        """Drain all queued event lines in FIFO order, optionally truncating display."""
        lines: list[str] = []
        while True:
            try:
                lines.append(self._queue.get_nowait())
            except queue.Empty:
                break
        if max_lines is not None and len(lines) > max_lines:
            omitted = len(lines) - max_lines
            return lines[:max_lines] + [f"... ({omitted} more events omitted)"]
        return lines


@dataclass
class _BufferStats:
    produced: int = 0
    consumed: int = 0
    max_len: int = 0
    overflow_violations: int = 0


def _join_threads(threads: list[threading.Thread], timeout: float = 2.0) -> None:
    """Join all worker threads cleanly so no orphan threads remain."""
    for thread in threads:
        thread.join(timeout=timeout)


def _format_report(title: str, summary_lines: list[str], logs: list[str]) -> str:
    """Format a synchronization run summary and event log into a single string."""
    sections = [f"=== {title} ===", *summary_lines, "--- Event Log ---", *logs]
    return "\n".join(sections)


def run_bounded_buffer(
    pairs: int = 2,
    seconds: float = 2.0,
    capacity: int = BUFFER_CAPACITY,
) -> str:
    """Run bounded-buffer producers and consumers with mutex and counting semaphores."""
    # Lecture 8-9 (Ch. 5): Bounded-Buffer Producer-Consumer with Semaphores
    if pairs < 1:
        raise ValueError("pairs must be at least 1")
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    if capacity < 1:
        raise ValueError("capacity must be at least 1")

    buffer: deque[str] = deque()
    mutex = threading.Lock()
    empty = threading.Semaphore(capacity)
    full = threading.Semaphore(0)
    stop_event = threading.Event()
    logger = SyncEventLogger()
    stats = _BufferStats()

    def producer(pid: int) -> None:
        # Lecture 8-9 (Ch. 5): Producer waits on empty semaphore, locks mutex, signals full
        seq = 0
        while not stop_event.is_set():
            if not empty.acquire(timeout=POLL_INTERVAL_S):
                continue
            if stop_event.is_set():
                empty.release()
                break
            seq += 1
            item = f"P{pid}-{seq}"
            with mutex:
                buffer.append(item)
                stats.produced += 1
                if len(buffer) > stats.max_len:
                    stats.max_len = len(buffer)
                if len(buffer) > capacity:
                    stats.overflow_violations += 1
                logger.log(
                    f"Producer-{pid} PRODUCED {item} (buffer={len(buffer)}/{capacity})"
                )
            full.release()
            time.sleep(0.012)

    def consumer(cid: int) -> None:
        # Lecture 8-9 (Ch. 5): Consumer waits on full semaphore, locks mutex, signals empty
        while not stop_event.is_set():
            if not full.acquire(timeout=POLL_INTERVAL_S):
                continue
            if stop_event.is_set():
                full.release()
                break
            with mutex:
                item = buffer.popleft()
                stats.consumed += 1
                logger.log(
                    f"Consumer-{cid} CONSUMED {item} (buffer={len(buffer)}/{capacity})"
                )
            empty.release()
            time.sleep(0.016)

    workers: list[threading.Thread] = []
    for idx in range(pairs):
        workers.append(
            threading.Thread(
                target=producer, args=(idx,), name=f"bb-producer-{idx}"
            )
        )
        workers.append(
            threading.Thread(
                target=consumer, args=(idx,), name=f"bb-consumer-{idx}"
            )
        )

    for worker in workers:
        worker.start()
    time.sleep(seconds)
    stop_event.set()
    _join_threads(workers)

    remaining = len(buffer)
    summary = [
        f"Capacity: {capacity} | Producers: {pairs} | Consumers: {pairs} | Duration: {seconds:.2f}s",
        f"Produced: {stats.produced} | Consumed: {stats.consumed} | Remaining: {remaining}",
        f"Max Buffer Occupancy: {stats.max_len}/{capacity} | Violations: {stats.overflow_violations}",
    ]
    return _format_report("Bounded-Buffer (Mutex + Semaphores)", summary, logger.drain(200))


def _run_counter_phase(
    threads: int,
    increments: int,
    use_lock: bool,
    logger: SyncEventLogger,
) -> tuple[int, float]:
    """Execute one race-condition phase with or without a threading.Lock."""
    # Lecture 7-8 (Ch. 5): Critical-Section Race Condition vs Mutex Lock
    counter = 0
    lock = threading.Lock()
    start_barrier = threading.Barrier(threads)
    phase_name = "LOCKED" if use_lock else "UNSYNCHRONIZED"

    def worker(tid: int) -> None:
        # Lecture 7-8 (Ch. 5): Read-Yield-Write race vs Lock-protected increment
        nonlocal counter
        start_barrier.wait()
        logger.log(f"[{phase_name}] Thread-{tid} started ({increments:,} increments)")
        if use_lock:
            for i in range(increments):
                with lock:
                    tmp = counter
                    if (i & RACE_YIELD_MASK) == 0:
                        time.sleep(0)
                    counter = tmp + 1
        else:
            for i in range(increments):
                tmp = counter
                if (i & RACE_YIELD_MASK) == 0:
                    time.sleep(0)
                counter = tmp + 1
        logger.log(f"[{phase_name}] Thread-{tid} finished")

    workers = [
        threading.Thread(target=worker, args=(idx,), name=f"race-{phase_name.lower()}-{idx}")
        for idx in range(threads)
    ]
    t0 = time.perf_counter()
    for worker_thread in workers:
        worker_thread.start()
    _join_threads(workers, timeout=30.0)
    elapsed = time.perf_counter() - t0
    return counter, elapsed


def run_race(threads: int = 2, increments: int = RACE_INCREMENTS_PER_THREAD) -> str:
    """Demonstrate lost updates without a lock and exact increments with a Lock."""
    # Lecture 7-8 (Ch. 5): Race Condition Lost Updates and Mutual Exclusion with Lock
    if threads < 2:
        raise ValueError("race scenario requires at least 2 threads")
    if increments < 1:
        raise ValueError("increments must be positive")

    expected = threads * increments
    logger = SyncEventLogger()

    unlocked_total, unlocked_time = _run_counter_phase(
        threads=threads, increments=increments, use_lock=False, logger=logger
    )
    lost_unlocked = expected - unlocked_total
    logger.log(
        f"[UNSYNCHRONIZED] Final={unlocked_total:,} Expected={expected:,} Lost={lost_unlocked:,}"
    )

    locked_total, locked_time = _run_counter_phase(
        threads=threads, increments=increments, use_lock=True, logger=logger
    )
    lost_locked = expected - locked_total
    logger.log(
        f"[LOCKED] Final={locked_total:,} Expected={expected:,} Lost={lost_locked:,}"
    )

    summary = [
        f"Threads: {threads} | Increments/thread: {increments:,} | Expected total: {expected:,}",
        (
            f"Without Lock -> Total: {unlocked_total:,} | "
            f"Lost updates: {lost_unlocked:,} | Time: {unlocked_time:.3f}s"
        ),
        (
            f"With Lock    -> Total: {locked_total:,} | "
            f"Lost updates: {lost_locked:,} | Time: {locked_time:.3f}s"
        ),
    ]
    return _format_report("Race Condition vs Mutex Lock", summary, logger.drain(200))


def _find_wait_for_cycle(wait_for_owner: dict[int, int]) -> list[int]:
    """Find a directed cycle in a Wait-For Graph mapping waiter -> holder."""
    # Lecture 10-11 (Ch. 7): Deadlock Detection via Wait-For Graph Cycle Search
    visited: set[int] = set()
    for start in sorted(wait_for_owner):
        if start in visited:
            continue
        path: list[int] = []
        index_in_path: dict[int, int] = {}
        curr: int | None = start
        while curr is not None and curr not in visited:
            if curr in index_in_path:
                return path[index_in_path[curr] :] + [curr]
            index_in_path[curr] = len(path)
            path.append(curr)
            curr = wait_for_owner.get(curr)
        visited.update(path)
    return []


def _run_philosophers_safe(num_philosophers: int, seconds: float) -> str:
    """Run deadlock-free dining philosophers using resource hierarchy ordering."""
    # Lecture 9 (Ch. 5/7): Dining Philosophers Deadlock Prevention via Resource Hierarchy
    chopsticks = [threading.Lock() for _ in range(num_philosophers)]
    eat_counts = [0] * num_philosophers
    count_lock = threading.Lock()
    start_barrier = threading.Barrier(num_philosophers)
    stop_event = threading.Event()
    logger = SyncEventLogger()

    def philosopher(pid: int) -> None:
        # Lecture 9 (Ch. 5/7): Ordered lock acquisition breaks circular wait (Coffman #4)
        left = pid
        right = (pid + 1) % num_philosophers
        first = min(left, right)
        second = max(left, right)

        start_barrier.wait()
        while not stop_event.is_set():
            logger.log(f"P{pid} THINKING")
            time.sleep(0.004)
            if stop_event.is_set():
                break

            logger.log(f"P{pid} HUNGRY (needs C{first} then C{second})")
            got_first = False
            while not stop_event.is_set():
                if chopsticks[first].acquire(timeout=POLL_INTERVAL_S):
                    got_first = True
                    break
            if not got_first:
                break

            got_second = False
            try:
                while not stop_event.is_set():
                    if chopsticks[second].acquire(timeout=POLL_INTERVAL_S):
                        got_second = True
                        break
                if not got_second:
                    break
                try:
                    logger.log(f"P{pid} EATING (holds C{first}, C{second})")
                    with count_lock:
                        eat_counts[pid] += 1
                    time.sleep(0.005)
                finally:
                    chopsticks[second].release()
            finally:
                chopsticks[first].release()

    workers = [
        threading.Thread(target=philosopher, args=(i,), name=f"philosopher-{i}")
        for i in range(num_philosophers)
    ]
    for worker in workers:
        worker.start()
    time.sleep(seconds)
    stop_event.set()
    _join_threads(workers)

    all_ate = all(count >= 1 for count in eat_counts)
    meal_summary = ", ".join(f"P{i}={count}" for i, count in enumerate(eat_counts))
    summary = [
        f"Philosophers: {num_philosophers} | Mode: DEADLOCK-FREE (Resource Hierarchy) | Duration: {seconds:.2f}s",
        f"Meals eaten: {meal_summary}",
        f"Every philosopher ate at least once: {'YES' if all_ate else 'NO'}",
    ]
    return _format_report("Dining Philosophers (Deadlock-Free)", summary, logger.drain(200))


def _run_philosophers_deadlock(num_philosophers: int, seconds: float) -> str:
    """Deliberately induce circular wait with Barrier, detect cycle, and recover cleanly."""
    # Lecture 10-11 (Ch. 7): Dining Philosophers Circular Wait Deadlock & Watchdog Detection
    chopsticks = [threading.Lock() for _ in range(num_philosophers)]
    state_lock = threading.Lock()
    holding: list[int | None] = [None] * num_philosophers
    waiting_for: list[int | None] = [None] * num_philosophers
    start_barrier = threading.Barrier(num_philosophers)
    abort_event = threading.Event()
    logger = SyncEventLogger()
    detected_cycles: list[list[int]] = []

    def philosopher(pid: int) -> None:
        # Lecture 10-11 (Ch. 7): Hold-and-Wait + Circular Wait via simultaneous left acquire
        left = pid
        right = (pid + 1) % num_philosophers
        chopsticks[left].acquire()
        with state_lock:
            holding[pid] = left
        logger.log(f"P{pid} acquired left chopstick C{left}")

        try:
            try:
                start_barrier.wait(timeout=max(1.0, seconds))
            except threading.BrokenBarrierError:
                return

            with state_lock:
                waiting_for[pid] = right
            logger.log(f"P{pid} waiting for right chopstick C{right} (held by P{right})")

            acquired_right = False
            while not abort_event.is_set():
                if chopsticks[right].acquire(timeout=POLL_INTERVAL_S):
                    acquired_right = True
                    break
            if acquired_right:
                chopsticks[right].release()
        finally:
            with state_lock:
                holding[pid] = None
                waiting_for[pid] = None
            chopsticks[left].release()
            logger.log(f"P{pid} released C{left} and exited cleanly")

    def watchdog() -> None:
        # Lecture 10-11 (Ch. 7): Background watchdog builds Wait-For Graph and triggers recovery
        deadline = time.perf_counter() + seconds
        while time.perf_counter() < deadline and not abort_event.is_set():
            with state_lock:
                all_waiting = all(
                    holding[i] is not None and waiting_for[i] is not None
                    for i in range(num_philosophers)
                )
                if all_waiting:
                    holder_of = {
                        holding[i]: i
                        for i in range(num_philosophers)
                        if holding[i] is not None
                    }
                    edges = {
                        i: holder_of[waiting_for[i]]
                        for i in range(num_philosophers)
                        if waiting_for[i] is not None and waiting_for[i] in holder_of
                    }
                    cycle = _find_wait_for_cycle(edges)
                    if cycle:
                        detected_cycles.append(cycle)
                        cycle_str = " -> ".join(f"P{node}" for node in cycle)
                        logger.log(f"WATCHDOG DEADLOCK DETECTED: Wait-For Cycle: {cycle_str}")
                        abort_event.set()
                        return
            time.sleep(0.02)

        if not abort_event.is_set():
            logger.log("WATCHDOG TIMEOUT: forcing deadlock recovery")
            abort_event.set()

    workers = [
        threading.Thread(target=philosopher, args=(i,), name=f"deadlock-phil-{i}")
        for i in range(num_philosophers)
    ]
    watchdog_thread = threading.Thread(target=watchdog, name="deadlock-watchdog")

    for worker in workers:
        worker.start()
    watchdog_thread.start()
    _join_threads([watchdog_thread, *workers], timeout=max(3.0, seconds + 2.0))

    cycle_text = (
        " -> ".join(f"P{node}" for node in detected_cycles[0])
        if detected_cycles
        else "None"
    )
    summary = [
        f"Philosophers: {num_philosophers} | Mode: DELIBERATE DEADLOCK (--deadlock) | Timeout: {seconds:.2f}s",
        f"Deadlock Detected: {'YES' if detected_cycles else 'NO'}",
        f"Wait-For Cycle: {cycle_text}",
        "Recovery: Watchdog signaled abort; all locks released and threads exited cleanly",
    ]
    return _format_report("Dining Philosophers (Deadlock + Watchdog)", summary, logger.drain(200))


def run_philosophers(
    num_philosophers: int = 5,
    seconds: float = 2.0,
    deadlock: bool = False,
) -> str:
    """Run dining philosophers in either deadlock-free or deadlock-demo mode."""
    if num_philosophers < 2:
        raise ValueError("num_philosophers must be at least 2")
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    if deadlock:
        return _run_philosophers_deadlock(num_philosophers, seconds)
    return _run_philosophers_safe(num_philosophers, seconds)


class WriterPriorityRWLock:
    """Reader-writer lock granting strict priority to waiting writers."""

    # Lecture 8-9 (Ch. 5): Second Readers-Writers Problem (Writer Priority Monitor)
    def __init__(self) -> None:
        self._cond = threading.Condition()
        self.active_readers = 0
        self.active_writer = False
        self.waiting_writers = 0
        self.reader_yields_to_writer = 0

    def acquire_read(self, stop_event: threading.Event) -> bool:
        """Acquire shared read access unless writers are active or waiting."""
        with self._cond:
            while self.active_writer or self.waiting_writers > 0:
                if self.waiting_writers > 0:
                    self.reader_yields_to_writer += 1
                if stop_event.is_set():
                    return False
                self._cond.wait(timeout=POLL_INTERVAL_S)
            if stop_event.is_set():
                return False
            self.active_readers += 1
            return True

    def release_read(self) -> None:
        """Release shared read access and wake waiting writers when last reader leaves."""
        with self._cond:
            self.active_readers -= 1
            if self.active_readers == 0:
                self._cond.notify_all()

    def acquire_write(self, stop_event: threading.Event) -> bool:
        """Acquire exclusive write access, blocking any new readers while waiting."""
        # Lecture 8-9 (Ch. 5): Writer registers waiting count to block incoming readers
        with self._cond:
            self.waiting_writers += 1
            try:
                while self.active_writer or self.active_readers > 0:
                    if stop_event.is_set():
                        return False
                    self._cond.wait(timeout=POLL_INTERVAL_S)
                if stop_event.is_set():
                    return False
                self.active_writer = True
                return True
            finally:
                self.waiting_writers -= 1
                if stop_event.is_set() and not self.active_writer:
                    self._cond.notify_all()

    def release_write(self) -> None:
        """Release exclusive write access and notify waiting writers/readers."""
        with self._cond:
            self.active_writer = False
            self._cond.notify_all()


@dataclass
class _RWStats:
    read_ops: int = 0
    write_ops: int = 0
    max_concurrent_readers: int = 0
    mutual_exclusion_violations: int = 0
    shared_value: int = 0


def run_readers_writers(
    readers: int = 3,
    writers: int = 2,
    seconds: float = 2.0,
) -> str:
    """Run writer-priority readers-writers synchronization with real threads."""
    # Lecture 8-9 (Ch. 5): Readers-Writers Synchronization with Writer Priority
    if readers < 1 or writers < 1:
        raise ValueError("readers and writers must each be at least 1")
    if seconds <= 0:
        raise ValueError("seconds must be positive")

    rw_lock = WriterPriorityRWLock()
    stop_event = threading.Event()
    stats_lock = threading.Lock()
    stats = _RWStats()
    logger = SyncEventLogger()

    def reader(rid: int) -> None:
        # Lecture 8-9 (Ch. 5): Concurrent reader execution under writer-priority RWLock
        while not stop_event.is_set():
            if not rw_lock.acquire_read(stop_event):
                break
            try:
                with stats_lock:
                    stats.read_ops += 1
                    if rw_lock.active_writer:
                        stats.mutual_exclusion_violations += 1
                    if rw_lock.active_readers > stats.max_concurrent_readers:
                        stats.max_concurrent_readers = rw_lock.active_readers
                    val = stats.shared_value
                    concurrent = rw_lock.active_readers
                logger.log(
                    f"Reader-{rid} READ value={val} (concurrent_readers={concurrent})"
                )
                time.sleep(0.012)
            finally:
                rw_lock.release_read()
            time.sleep(0.008)

    def writer(wid: int) -> None:
        # Lecture 8-9 (Ch. 5): Exclusive writer execution under writer-priority RWLock
        while not stop_event.is_set():
            if not rw_lock.acquire_write(stop_event):
                break
            try:
                with stats_lock:
                    if rw_lock.active_readers != 0 or not rw_lock.active_writer:
                        stats.mutual_exclusion_violations += 1
                    stats.shared_value += 1
                    stats.write_ops += 1
                    val = stats.shared_value
                logger.log(f"Writer-{wid} WROTE value={val} (exclusive)")
                time.sleep(0.015)
            finally:
                rw_lock.release_write()
            time.sleep(0.02)

    threads: list[threading.Thread] = []
    for idx in range(readers):
        threads.append(
            threading.Thread(target=reader, args=(idx,), name=f"rw-reader-{idx}")
        )
    for idx in range(writers):
        threads.append(
            threading.Thread(target=writer, args=(idx,), name=f"rw-writer-{idx}")
        )

    for thread in threads:
        thread.start()
    time.sleep(seconds)
    stop_event.set()
    _join_threads(threads)

    summary = [
        f"Readers: {readers} | Writers: {writers} | Priority: WRITER | Duration: {seconds:.2f}s",
        f"Read ops: {stats.read_ops} | Write ops: {stats.write_ops} | Final shared value: {stats.shared_value}",
        (
            f"Max concurrent readers: {stats.max_concurrent_readers} | "
            f"Reader yields to waiting writer: {rw_lock.reader_yields_to_writer} | "
            f"Mutual exclusion violations: {stats.mutual_exclusion_violations}"
        ),
    ]
    return _format_report("Readers-Writers (Writer Priority)", summary, logger.drain(200))


def run_sync(
    problem: str,
    threads: int | None = None,
    seconds: float = 2.0,
    deadlock: bool = False,
) -> str:
    """Run an M2 synchronization scenario cleanly and return formatted output."""
    # Lecture 7-11 (Ch. 5 & 7): Synchronization & Deadlock Lab Entry Point
    normalized = problem.strip().lower().replace("_", "-")
    if normalized in {"bounded-buffer", "producer-consumer"}:
        pairs = 2 if threads is None else threads
        return run_bounded_buffer(pairs=pairs, seconds=seconds)
    if normalized == "race":
        worker_count = 2 if threads is None else threads
        return run_race(threads=worker_count)
    if normalized == "philosophers":
        count = 5 if threads is None else threads
        return run_philosophers(num_philosophers=count, seconds=seconds, deadlock=deadlock)
    if normalized in {"readers-writers", "reader-writer"}:
        if threads is None:
            return run_readers_writers(readers=3, writers=2, seconds=seconds)
        if threads < 2:
            raise ValueError("readers-writers requires threads >= 2 (at least 1 reader and 1 writer)")
        writer_count = max(1, threads // 2)
        reader_count = threads - writer_count
        return run_readers_writers(readers=reader_count, writers=writer_count, seconds=seconds)
    raise ValueError(
        f"Unknown synchronization problem '{problem}'. "
        "Choose from: bounded-buffer, race, philosophers, readers-writers."
    )
