"""
Traffic Service - Parallel Traffic Report Processing with EMA Updates

CONCURRENCY FEATURES:
1. ThreadPoolExecutor for parallel traffic report processing
2. Thread-safe queue for incoming reports (Producer-Consumer)
3. Per-edge locks via GraphManager for concurrent updates
4. Batch processing for efficiency
5. Background workers for continuous processing

This service ingests traffic reports from simulated cars and updates edge weights.
"""

import threading
import queue
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any, Optional, Callable
from dataclasses import dataclass, field
from datetime import datetime
import sys
import os

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import TRAFFIC_WORKERS, TRAFFIC_QUEUE_SIZE, EMA_ALPHA
from graph.graph_manager import GraphManager


@dataclass
class TrafficReport:
    """Traffic report from a simulated car."""
    report_id: str
    user_id: int
    car_id: int
    timestamp: float
    edge_id: int
    from_node: int
    to_node: int
    position_on_edge: float      # 0.0 to 1.0
    speed: float                 # km/h
    
    # Optional fields for ML training data
    hour_of_day: int = field(default_factory=lambda: datetime.now().hour)
    day_of_week: int = field(default_factory=lambda: datetime.now().weekday())


@dataclass
class TrafficUpdateResult:
    """Result of processing a traffic report."""
    report_id: str
    edge_id: int
    from_node: int
    to_node: int
    old_travel_time: float
    new_travel_time: float
    success: bool
    error_message: str = ""
    processing_time: float = 0.0


class TrafficService:
    """
    Thread-safe traffic ingestion and update service.
    
    CONCURRENCY:
    - ThreadPoolExecutor with N workers for parallel report processing
    - Thread-safe queue for incoming reports
    - Per-edge locks (via GraphManager) for concurrent updates
    - Multiple edges updated simultaneously
    """
    
    def __init__(
        self,
        graph_manager: GraphManager,
        num_workers: int = TRAFFIC_WORKERS,
        queue_size: int = TRAFFIC_QUEUE_SIZE,
        log_callback: Callable[[TrafficReport], None] = None
    ):
        """
        Initialize the traffic service.
        
        Args:
            graph_manager: Thread-safe graph manager
            num_workers: Number of worker threads
            queue_size: Maximum pending reports in queue
            log_callback: Optional callback for logging reports (for ML training)
        """
        self.graph_manager = graph_manager
        self.num_workers = num_workers
        self.log_callback = log_callback
        
        # =================================================================
        # CONCURRENCY: ThreadPoolExecutor for parallel processing
        # =================================================================
        self._executor = ThreadPoolExecutor(
            max_workers=num_workers,
            thread_name_prefix="traffic_worker"
        )
        
        # =================================================================
        # CONCURRENCY: Thread-safe queue for incoming reports
        # Producer-Consumer pattern
        # =================================================================
        self._report_queue = queue.Queue(maxsize=queue_size)
        
        # Statistics (thread-safe access)
        self._stats_lock = threading.Lock()
        self._total_reports = 0
        self._processed_reports = 0
        self._failed_reports = 0
        self._total_processing_time = 0.0
        self._reports_per_edge: Dict[int, int] = {}
        
        # Service state
        self._running = False
        self._worker_threads = []
        
        # Build edge lookup for faster processing
        self._edge_lookup = self._build_edge_lookup()
    
    def _build_edge_lookup(self) -> Dict[int, tuple]:
        """Build mapping from edge_id to (from_node, to_node)."""
        lookup = {}
        graph = self.graph_manager.get_graph_for_routing()
        for u, v, data in graph.edges(data=True):
            lookup[data['edge_id']] = (u, v)
        return lookup
    
    # =========================================================================
    # SYNCHRONOUS PROCESSING (Direct update)
    # =========================================================================
    
    def process_report(self, report: TrafficReport) -> TrafficUpdateResult:
        """
        Process a single traffic report synchronously.
        
        Thread-safe: Uses per-edge locks via GraphManager.
        Multiple reports for different edges can be processed in parallel.
        
        Args:
            report: TrafficReport from a car
            
        Returns:
            TrafficUpdateResult with update status
        """
        start_time = time.time()
        
        try:
            # Get edge info
            from_node = report.from_node
            to_node = report.to_node
            
            # Get old travel time first (for result)
            old_travel_time = self.graph_manager.get_edge_weight(from_node, to_node)
            
            # =============================================================
            # UPDATE EDGE WITH EMA (Thread-safe via per-edge lock)
            # This is the core concurrent operation - multiple edges
            # can be updated simultaneously
            # =============================================================
            new_travel_time = self.graph_manager.update_edge_travel_time(
                from_node=from_node,
                to_node=to_node,
                measured_speed=report.speed
            )
            
            processing_time = time.time() - start_time
            
            # Log report for ML training if callback provided
            if self.log_callback:
                try:
                    self.log_callback(report)
                except Exception as e:
                    print(f"Log callback error: {e}")
            
            # Update statistics (thread-safe)
            with self._stats_lock:
                self._total_reports += 1
                self._processed_reports += 1
                self._total_processing_time += processing_time
                self._reports_per_edge[report.edge_id] = \
                    self._reports_per_edge.get(report.edge_id, 0) + 1
            
            return TrafficUpdateResult(
                report_id=report.report_id,
                edge_id=report.edge_id,
                from_node=from_node,
                to_node=to_node,
                old_travel_time=old_travel_time,
                new_travel_time=new_travel_time,
                success=True,
                processing_time=processing_time
            )
            
        except Exception as e:
            processing_time = time.time() - start_time
            with self._stats_lock:
                self._total_reports += 1
                self._failed_reports += 1
            
            return TrafficUpdateResult(
                report_id=report.report_id,
                edge_id=report.edge_id,
                from_node=report.from_node,
                to_node=report.to_node,
                old_travel_time=0,
                new_travel_time=0,
                success=False,
                error_message=str(e),
                processing_time=processing_time
            )
    
    # =========================================================================
    # PARALLEL PROCESSING (ThreadPoolExecutor)
    # =========================================================================
    
    def submit_report(self, report: TrafficReport):
        """
        Submit a traffic report for async processing.
        
        CONCURRENCY: Uses ThreadPoolExecutor to process in worker thread.
        Returns immediately - fire and forget.
        
        Args:
            report: TrafficReport to process
        """
        self._executor.submit(self.process_report, report)
    
    def process_reports_parallel(
        self, 
        reports: List[TrafficReport]
    ) -> List[TrafficUpdateResult]:
        """
        Process multiple traffic reports in parallel.
        
        CONCURRENCY: All reports processed simultaneously by thread pool.
        Reports for different edges update concurrently.
        
        Args:
            reports: List of TrafficReport objects
            
        Returns:
            List of TrafficUpdateResult objects
        """
        futures = {}
        for report in reports:
            future = self._executor.submit(self.process_report, report)
            futures[future] = report.report_id
        
        results = {}
        for future in as_completed(futures.keys()):
            report_id = futures[future]
            try:
                results[report_id] = future.result()
            except Exception as e:
                results[report_id] = TrafficUpdateResult(
                    report_id=report_id,
                    edge_id=0,
                    from_node=0,
                    to_node=0,
                    old_travel_time=0,
                    new_travel_time=0,
                    success=False,
                    error_message=str(e)
                )
        
        # Return in original order
        return [results[r.report_id] for r in reports]
    
    # =========================================================================
    # QUEUE-BASED PROCESSING (Producer-Consumer pattern)
    # =========================================================================
    
    def start_queue_workers(self):
        """
        Start background worker threads for queue processing.
        
        CONCURRENCY: Creates N worker threads that continuously
        pull reports from the queue and process them.
        """
        if self._running:
            return
        
        self._running = True
        
        for i in range(self.num_workers):
            thread = threading.Thread(
                target=self._queue_worker,
                name=f"traffic_queue_worker_{i}",
                daemon=True
            )
            thread.start()
            self._worker_threads.append(thread)
        
        print(f"Started {self.num_workers} traffic queue workers")
    
    def stop_queue_workers(self):
        """Stop the background worker threads."""
        self._running = False
        
        # Send poison pills
        for _ in self._worker_threads:
            try:
                self._report_queue.put(None, timeout=1)
            except queue.Full:
                pass
        
        # Wait for workers
        for thread in self._worker_threads:
            thread.join(timeout=2)
        
        self._worker_threads = []
        print("Stopped traffic queue workers")
    
    def enqueue_report(self, report: TrafficReport, timeout: float = None) -> bool:
        """
        Add a report to the processing queue.
        
        CONCURRENCY: Thread-safe queue operation.
        Used by car simulators to send reports.
        
        Args:
            report: TrafficReport to process
            timeout: Optional timeout for queue put
            
        Returns:
            True if queued successfully
        """
        try:
            self._report_queue.put(report, timeout=timeout)
            return True
        except queue.Full:
            return False
    
    def enqueue_reports_batch(self, reports: List[TrafficReport]) -> int:
        """
        Enqueue multiple reports. Returns count of successfully queued.
        """
        queued = 0
        for report in reports:
            if self.enqueue_report(report, timeout=0.01):
                queued += 1
        return queued
    
    def _queue_worker(self):
        """
        Worker thread that processes reports from the queue.
        
        CONCURRENCY: Runs in its own thread, processes reports
        independently. Multiple workers run in parallel.
        """
        while self._running:
            try:
                report = self._report_queue.get(timeout=1)
                
                if report is None:  # Poison pill
                    break
                
                # Process the report
                self.process_report(report)
                self._report_queue.task_done()
                
            except queue.Empty:
                continue
            except Exception as e:
                print(f"Traffic worker error: {e}")
    
    # =========================================================================
    # BATCH PROCESSING (Efficient bulk updates)
    # =========================================================================
    
    def process_batch_by_edge(
        self, 
        reports: List[TrafficReport]
    ) -> Dict[int, TrafficUpdateResult]:
        """
        Process reports grouped by edge for efficiency.
        
        When multiple reports are for the same edge, we can batch them:
        average the speeds and do one update instead of many.
        
        Args:
            reports: List of TrafficReport objects
            
        Returns:
            Dict mapping edge_id to final TrafficUpdateResult
        """
        # Group reports by edge
        edge_reports: Dict[tuple, List[TrafficReport]] = {}
        for report in reports:
            key = (report.from_node, report.to_node)
            if key not in edge_reports:
                edge_reports[key] = []
            edge_reports[key].append(report)
        
        # Process each edge with average speed
        results = {}
        for (from_node, to_node), edge_reports_list in edge_reports.items():
            # Calculate average speed for this edge
            avg_speed = sum(r.speed for r in edge_reports_list) / len(edge_reports_list)
            
            # Create a synthetic report with average speed
            representative = edge_reports_list[0]
            synthetic_report = TrafficReport(
                report_id=f"batch_{representative.edge_id}",
                user_id=0,
                car_id=0,
                timestamp=time.time(),
                edge_id=representative.edge_id,
                from_node=from_node,
                to_node=to_node,
                position_on_edge=0.5,
                speed=avg_speed
            )
            
            result = self.process_report(synthetic_report)
            results[representative.edge_id] = result
        
        return results
    
    # =========================================================================
    # STATISTICS
    # =========================================================================
    
    def get_stats(self) -> Dict[str, Any]:
        """Get traffic service statistics."""
        with self._stats_lock:
            avg_time = (
                self._total_processing_time / self._processed_reports
                if self._processed_reports > 0 else 0
            )
            return {
                'total_reports': self._total_reports,
                'processed_reports': self._processed_reports,
                'failed_reports': self._failed_reports,
                'success_rate': (
                    self._processed_reports / self._total_reports * 100
                    if self._total_reports > 0 else 0
                ),
                'avg_processing_time_ms': avg_time * 1000,
                'num_workers': self.num_workers,
                'queue_size': self._report_queue.qsize(),
                'queue_capacity': TRAFFIC_QUEUE_SIZE,
                'unique_edges_updated': len(self._reports_per_edge),
                'most_reported_edges': sorted(
                    self._reports_per_edge.items(),
                    key=lambda x: x[1],
                    reverse=True
                )[:5]
            }
    
    def get_edge_report_count(self, edge_id: int) -> int:
        """Get number of reports received for a specific edge."""
        with self._stats_lock:
            return self._reports_per_edge.get(edge_id, 0)
    
    def shutdown(self):
        """Shutdown the traffic service."""
        self.stop_queue_workers()
        self._executor.shutdown(wait=True)


# =============================================================================
# TEST: Demonstrate parallel traffic processing
# =============================================================================
if __name__ == "__main__":
    import uuid
    import random
    
    print("Testing Traffic Service...")
    
    # Create graph manager and traffic service
    graph_manager = GraphManager()
    traffic_service = TrafficService(graph_manager, num_workers=4)
    
    # Get edges for testing
    edges = graph_manager.get_all_edges()[:50]
    
    # Create test reports
    reports = []
    for i, (from_node, to_node) in enumerate(edges):
        edge_data = graph_manager.get_edge_data(from_node, to_node)
        reports.append(TrafficReport(
            report_id=str(uuid.uuid4()),
            user_id=i,
            car_id=i,
            timestamp=time.time(),
            edge_id=edge_data['edge_id'],
            from_node=from_node,
            to_node=to_node,
            position_on_edge=random.random(),
            speed=random.uniform(20, 80)  # Random speed 20-80 km/h
        ))
    
    # =================================================================
    # TEST 1: Sequential processing
    # =================================================================
    print("\n--- Test 1: Sequential Processing ---")
    start_time = time.time()
    sequential_results = []
    for report in reports:
        result = traffic_service.process_report(report)
        sequential_results.append(result)
    sequential_time = time.time() - start_time
    print(f"Sequential: {len(reports)} reports in {sequential_time:.3f}s")
    
    # Reset graph for fair comparison
    graph_manager = GraphManager()
    traffic_service = TrafficService(graph_manager, num_workers=4)
    
    # Recreate reports with new edge data
    reports = []
    for i, (from_node, to_node) in enumerate(edges):
        edge_data = graph_manager.get_edge_data(from_node, to_node)
        reports.append(TrafficReport(
            report_id=str(uuid.uuid4()),
            user_id=i,
            car_id=i,
            timestamp=time.time(),
            edge_id=edge_data['edge_id'],
            from_node=from_node,
            to_node=to_node,
            position_on_edge=random.random(),
            speed=random.uniform(20, 80)
        ))
    
    # =================================================================
    # TEST 2: Parallel processing
    # =================================================================
    print("\n--- Test 2: Parallel Processing ---")
    start_time = time.time()
    parallel_results = traffic_service.process_reports_parallel(reports)
    parallel_time = time.time() - start_time
    print(f"Parallel: {len(reports)} reports in {parallel_time:.3f}s")
    print(f"Speedup: {sequential_time / parallel_time:.2f}x")
    
    # Print some results
    print("\nSample results:")
    for result in parallel_results[:3]:
        if result.success:
            print(f"  Edge {result.from_node}->{result.to_node}: "
                  f"{result.old_travel_time:.1f}s -> {result.new_travel_time:.1f}s")
        else:
            print(f"  Edge: FAILED - {result.error_message}")
    
    # Print stats
    print(f"\nService stats: {traffic_service.get_stats()}")
    
    # Cleanup
    traffic_service.shutdown()
