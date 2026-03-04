"""
Traffic Service - Concurrent Background Traffic Updater

CONCURRENCY FEATURES:
1. Background thread collects traffic reports from the simulation
2. Batches edge-weight updates and pushes them to GraphManager
   using batch_update_edge_travel_times (parallel per-edge locks)
3. Single producer-consumer pattern via a thread-safe queue
"""

import threading
import time
import random
import queue
from typing import Optional, List, Tuple, Dict, Any


class TrafficService:
    """
    Background service that ingests traffic observations and
    pushes them into GraphManager in parallel batches.

    CONCURRENCY:
    - report_traffic() is called by any thread (Flask request, simulator).
      It only enqueues into a thread-safe queue (lock-free for callers).
    - A **single background consumer** drains the queue, groups updates,
      then calls graph_manager.batch_update_edge_travel_times() which
      fans out edge updates across a thread pool (per-edge locks).
    """

    def __init__(self, graph_manager=None, num_workers: int = 4,
                 flush_interval: float = 1.0, batch_size: int = 50):
        """
        Args:
            graph_manager: GraphManager with per-edge locks
            num_workers:   Workers used inside batch_update_edge_travel_times
            flush_interval: Seconds between background flushes
            batch_size:     Max reports to flush at once
        """
        self.graph_manager = graph_manager
        self.num_workers = num_workers
        self.flush_interval = flush_interval
        self.batch_size = batch_size

        # Thread-safe queue for incoming reports
        self._queue: queue.Queue = queue.Queue()

        # Background consumer
        self._running = False
        self._thread: Optional[threading.Thread] = None

        # Stats
        self._total_reports = 0
        self._total_flushes = 0
        self._stats_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Public API (called from any thread)
    # ------------------------------------------------------------------

    def report_traffic(self, from_node: int, to_node: int,
                       measured_speed: float):
        """
        Submit a single traffic observation.

        Thread-safe: just puts on the queue; returns immediately.
        """
        self._queue.put((from_node, to_node, measured_speed))

    def report_traffic_batch(self, reports: List[Tuple[int, int, float]]):
        """Submit multiple observations at once."""
        for r in reports:
            self._queue.put(r)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self):
        """Start the background consumer thread."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._consumer_loop,
                                        daemon=True, name="traffic-service")
        self._thread.start()

    def stop(self):
        """Stop the background consumer (drains remaining items)."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=5.0)
            self._thread = None

    # ------------------------------------------------------------------
    # Background consumer
    # ------------------------------------------------------------------

    def _consumer_loop(self):
        """
        Drain the queue periodically and push batched updates to the
        graph manager.  Each batch is applied in parallel via
        batch_update_edge_travel_times (thread pool + per-edge locks).
        """
        while self._running:
            batch: List[Tuple[int, int, float]] = []

            # Drain up to batch_size items (non-blocking after the first)
            try:
                item = self._queue.get(timeout=self.flush_interval)
                batch.append(item)
            except queue.Empty:
                continue  # Nothing queued; sleep again

            # Grab more if available
            while len(batch) < self.batch_size:
                try:
                    batch.append(self._queue.get_nowait())
                except queue.Empty:
                    break

            if batch and self.graph_manager:
                try:
                    self.graph_manager.batch_update_edge_travel_times(batch)
                except Exception as e:
                    print(f"[TrafficService] batch update error: {e}")

                with self._stats_lock:
                    self._total_reports += len(batch)
                    self._total_flushes += 1

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    def get_stats(self) -> Dict[str, Any]:
        with self._stats_lock:
            return {
                'running': self._running,
                'queue_size': self._queue.qsize(),
                'total_reports': self._total_reports,
                'total_flushes': self._total_flushes,
                'flush_interval': self.flush_interval,
                'batch_size': self.batch_size,
            }
