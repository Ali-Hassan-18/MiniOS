"""Unit tests for MiniOS M2 Synchronization Lab (minios/sync_lab.py)."""

from __future__ import annotations

import re
import threading
import time
import unittest

from minios.sync_lab import (
    WriterPriorityRWLock,
    run_bounded_buffer,
    run_philosophers,
    run_race,
    run_readers_writers,
    run_sync,
)


class TestM2SyncLab(unittest.TestCase):
    """Verify all 5 M2 synchronization scenarios, invariants, and thread cleanup."""

    def test_bounded_buffer_produces_consumes_and_cleans_up(self) -> None:
        """Verify bounded-buffer logs produce/consume events, respects capacity 5, and leaks no threads."""
        # Lecture 8-9 (Ch. 5): Bounded-Buffer Producer-Consumer with Semaphores
        before_threads = threading.active_count()
        output = run_sync("bounded-buffer", threads=2, seconds=0.4)
        after_threads = threading.active_count()

        self.assertEqual(before_threads, after_threads)
        self.assertIn("Capacity: 5", output)
        self.assertIn("PRODUCED", output)
        self.assertIn("CONSUMED", output)
        self.assertIn("Violations: 0", output)

        match = re.search(
            r"Produced:\s*(\d+)\s*\|\s*Consumed:\s*(\d+)\s*\|\s*Remaining:\s*(\d+)",
            output,
        )
        self.assertIsNotNone(match)
        produced, consumed, remaining = map(int, match.groups())
        self.assertGreater(produced, 0)
        self.assertGreater(consumed, 0)
        self.assertEqual(produced - consumed, remaining)
        self.assertGreaterEqual(remaining, 0)
        self.assertLessEqual(remaining, 5)

    def test_race_loses_updates_without_lock_and_is_exact_with_lock(self) -> None:
        """Verify unsynchronized race loses updates while Lock produces exact 2,000,000."""
        # Lecture 7-8 (Ch. 5): Critical-Section Race Condition vs Mutex Lock
        before_threads = threading.active_count()
        output = run_sync("race", threads=2)
        after_threads = threading.active_count()

        self.assertEqual(before_threads, after_threads)
        self.assertIn("Expected total: 2,000,000", output)

        unlocked = re.search(
            r"Without Lock\s*->\s*Total:\s*([\d,]+)\s*\|\s*Lost updates:\s*([\d,]+)",
            output,
        )
        locked = re.search(
            r"With Lock\s*->\s*Total:\s*([\d,]+)\s*\|\s*Lost updates:\s*([\d,]+)",
            output,
        )
        self.assertIsNotNone(unlocked)
        self.assertIsNotNone(locked)

        unlocked_total = int(unlocked.group(1).replace(",", ""))
        unlocked_lost = int(unlocked.group(2).replace(",", ""))
        locked_total = int(locked.group(1).replace(",", ""))
        locked_lost = int(locked.group(2).replace(",", ""))

        self.assertLess(unlocked_total, 2_000_000)
        self.assertGreater(unlocked_lost, 0)
        self.assertEqual(unlocked_total + unlocked_lost, 2_000_000)
        self.assertEqual(locked_total, 2_000_000)
        self.assertEqual(locked_lost, 0)

    def test_philosophers_deadlock_free_all_eat(self) -> None:
        """Verify 5 dining philosophers run without deadlock and every philosopher eats."""
        # Lecture 9 (Ch. 5/7): Dining Philosophers Deadlock Prevention via Resource Hierarchy
        before_threads = threading.active_count()
        output = run_sync("philosophers", threads=5, seconds=0.5, deadlock=False)
        after_threads = threading.active_count()

        self.assertEqual(before_threads, after_threads)
        self.assertIn("DEADLOCK-FREE", output)
        self.assertIn("Every philosopher ate at least once: YES", output)
        self.assertIn("EATING", output)
        self.assertIn("THINKING", output)
        for pid in range(5):
            match = re.search(rf"P{pid}=(\d+)", output)
            self.assertIsNotNone(match)
            self.assertGreaterEqual(int(match.group(1)), 1)

    def test_philosophers_deadlock_detection_and_recovery(self) -> None:
        """Verify --deadlock induces circular wait, detects Wait-For cycle, and exits cleanly."""
        # Lecture 10-11 (Ch. 7): Dining Philosophers Circular Wait & Watchdog Cycle Detection
        before_threads = threading.active_count()
        output = run_sync("philosophers", threads=5, seconds=1.0, deadlock=True)
        after_threads = threading.active_count()

        self.assertEqual(before_threads, after_threads)
        self.assertIn("Deadlock Detected: YES", output)
        self.assertIn("WATCHDOG DEADLOCK DETECTED: Wait-For Cycle:", output)
        self.assertIn("P0 -> P1 -> P2 -> P3 -> P4 -> P0", output)
        self.assertIn("released C0 and exited cleanly", output)

    def test_readers_writers_writer_priority_and_no_starvation(self) -> None:
        """Verify readers-writers executes both readers and writers with zero mutual-exclusion violations."""
        # Lecture 8-9 (Ch. 5): Second Readers-Writers Problem (Writer Priority)
        before_threads = threading.active_count()
        output = run_sync("readers-writers", threads=5, seconds=0.5)
        after_threads = threading.active_count()

        self.assertEqual(before_threads, after_threads)
        self.assertIn("Priority: WRITER", output)
        self.assertIn("Mutual exclusion violations: 0", output)

        ops = re.search(
            r"Read ops:\s*(\d+)\s*\|\s*Write ops:\s*(\d+)\s*\|\s*Final shared value:\s*(\d+)",
            output,
        )
        self.assertIsNotNone(ops)
        read_ops, write_ops, final_val = map(int, ops.groups())
        self.assertGreater(read_ops, 0)
        self.assertGreater(write_ops, 0)
        self.assertEqual(write_ops, final_val)

    def test_writer_priority_blocks_new_readers_while_writer_waits(self) -> None:
        """Verify WriterPriorityRWLock gives an incoming writer priority over newly arriving readers."""
        # Lecture 8-9 (Ch. 5): Writer Priority Synchronization Invariant Check
        rw = WriterPriorityRWLock()
        stop_event = threading.Event()
        order: list[str] = []
        order_lock = threading.Lock()
        writer_waiting = threading.Event()

        self.assertTrue(rw.acquire_read(stop_event))

        def writer_task() -> None:
            writer_waiting.set()
            if rw.acquire_write(stop_event):
                with order_lock:
                    order.append("writer")
                rw.release_write()

        def late_reader_task() -> None:
            writer_waiting.wait(timeout=1.0)
            time.sleep(0.02)
            if rw.acquire_read(stop_event):
                with order_lock:
                    order.append("late_reader")
                rw.release_read()

        w_thread = threading.Thread(target=writer_task)
        r_thread = threading.Thread(target=late_reader_task)
        w_thread.start()
        r_thread.start()
        time.sleep(0.08)
        rw.release_read()
        w_thread.join(timeout=2.0)
        r_thread.join(timeout=2.0)

        self.assertEqual(order, ["writer", "late_reader"])

    def test_validation_and_direct_helpers(self) -> None:
        """Verify invalid problem/parameter inputs raise ValueError and direct helpers work."""
        with self.assertRaises(ValueError):
            run_sync("unknown-problem")
        with self.assertRaises(ValueError):
            run_bounded_buffer(pairs=0, seconds=0.1)
        with self.assertRaises(ValueError):
            run_race(threads=1)
        with self.assertRaises(ValueError):
            run_philosophers(num_philosophers=1, seconds=0.1)
        with self.assertRaises(ValueError):
            run_readers_writers(readers=0, writers=1, seconds=0.1)
        with self.assertRaises(ValueError):
            run_sync("bounded-buffer", seconds=0)


if __name__ == "__main__":
    unittest.main()
