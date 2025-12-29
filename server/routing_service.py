"""
Routing Service - Parallel Route Computation with Dijkstra

CONCURRENCY FEATURES:
1. ThreadPoolExecutor for parallel route computation
2. Thread-safe request queue (Producer-Consumer pattern)
3. Multiple Dijkstra computations running simultaneously
4. Future/Promise pattern for async results

This service handles routing requests from multiple clients concurrently.
"""

import threading
import queue
import time
import networkx as nx
from concurrent.futures import ThreadPoolExecutor, Future, as_completed
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
from enum import Enum
import sys
import os

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import ROUTING_WORKERS, ROUTING_QUEUE_SIZE
from graph.graph_manager import GraphManager


@dataclass
class RouteRequest:
    """Route request from a client."""
    request_id: str
    user_id: int
    car_id: int
    start_node: int
    destination_node: int
    timestamp: float
    use_prediction: bool = False  # Whether to use ML-predicted traffic


@dataclass
class RouteResponse:
    """Route response to a client."""
    request_id: str
    user_id: int
    car_id: int
    route_edges: List[int]       # List of edge IDs
    route_nodes: List[int]       # List of node IDs in path
    eta: float                   # Estimated time of arrival in seconds
    total_distance: float        # Total distance in meters
    success: bool
    error_message: str = ""
    computation_time: float = 0  # Time taken to compute route


class RoutingService:
    """
    Thread-safe routing service with parallel route computation.
    
    CONCURRENCY:
    - ThreadPoolExecutor with N workers for parallel Dijkstra
    - Thread-safe request queue for producer-consumer pattern
    - Each routing computation is independent and thread-safe
    """
    
    def __init__(
        self, 
        graph_manager: GraphManager,
        num_workers: int = ROUTING_WORKERS,
        queue_size: int = ROUTING_QUEUE_SIZE
    ):
        """
        Initialize the routing service.
        
        Args:
            graph_manager: Thread-safe graph manager
            num_workers: Number of worker threads for routing
            queue_size: Maximum size of pending request queue
        """
        self.graph_manager = graph_manager
        self.num_workers = num_workers
        
        # =================================================================
        # CONCURRENCY: ThreadPoolExecutor for parallel routing
        # Multiple routes computed simultaneously
        # =================================================================
        self._executor = ThreadPoolExecutor(
            max_workers=num_workers,
            thread_name_prefix="routing_worker"
        )
        
        # =================================================================
        # CONCURRENCY: Thread-safe request queue
        # Producer-Consumer pattern: HTTP handlers produce, workers consume
        # =================================================================
        self._request_queue = queue.Queue(maxsize=queue_size)
        
        # Statistics
        self._stats_lock = threading.Lock()
        self._total_requests = 0
        self._successful_routes = 0
        self._failed_routes = 0
        self._total_computation_time = 0.0
        
        # Service state
        self._running = False
        self._worker_threads = []
    
    # =========================================================================
    # SYNCHRONOUS ROUTING (Direct computation)
    # =========================================================================
    
    def compute_route(self, request: RouteRequest) -> RouteResponse:
        """
        Compute a route synchronously using Dijkstra's algorithm.
        
        Thread-safe: Multiple threads can call this simultaneously.
        Each call works on its own data; graph reads are thread-safe.
        
        Args:
            request: RouteRequest with start and destination
            
        Returns:
            RouteResponse with route, ETA, and status
        """
        start_time = time.time()
        
        try:
            # Get graph for routing (thread-safe read)
            graph = self.graph_manager.get_graph_for_routing()
            
            # Validate nodes exist
            if request.start_node not in graph:
                return self._error_response(
                    request, f"Start node {request.start_node} not found"
                )
            if request.destination_node not in graph:
                return self._error_response(
                    request, f"Destination node {request.destination_node} not found"
                )
            
            # Check if path exists
            if not nx.has_path(graph, request.start_node, request.destination_node):
                return self._error_response(
                    request, "No path exists between start and destination"
                )
            
            # =============================================================
            # DIJKSTRA'S ALGORITHM
            # Using NetworkX built-in implementation with current_travel_time
            # =============================================================
            route_nodes = nx.dijkstra_path(
                graph,
                request.start_node,
                request.destination_node,
                weight='current_travel_time'
            )
            
            # Calculate total travel time (ETA)
            eta = nx.dijkstra_path_length(
                graph,
                request.start_node,
                request.destination_node,
                weight='current_travel_time'
            )
            
            # Build list of edge IDs and calculate total distance
            route_edges = []
            total_distance = 0.0
            
            for i in range(len(route_nodes) - 1):
                u, v = route_nodes[i], route_nodes[i + 1]
                edge_data = graph[u][v]
                route_edges.append(edge_data['edge_id'])
                total_distance += edge_data['base_length']
            
            computation_time = time.time() - start_time
            
            # Update statistics (thread-safe)
            with self._stats_lock:
                self._total_requests += 1
                self._successful_routes += 1
                self._total_computation_time += computation_time
            
            return RouteResponse(
                request_id=request.request_id,
                user_id=request.user_id,
                car_id=request.car_id,
                route_edges=route_edges,
                route_nodes=route_nodes,
                eta=eta,
                total_distance=total_distance,
                success=True,
                computation_time=computation_time
            )
            
        except Exception as e:
            computation_time = time.time() - start_time
            with self._stats_lock:
                self._total_requests += 1
                self._failed_routes += 1
            return self._error_response(request, str(e), computation_time)
    
    def _error_response(
        self, 
        request: RouteRequest, 
        error: str,
        computation_time: float = 0
    ) -> RouteResponse:
        """Create an error response."""
        return RouteResponse(
            request_id=request.request_id,
            user_id=request.user_id,
            car_id=request.car_id,
            route_edges=[],
            route_nodes=[],
            eta=0,
            total_distance=0,
            success=False,
            error_message=error,
            computation_time=computation_time
        )
    
    # =========================================================================
    # ASYNCHRONOUS ROUTING (Submit to thread pool)
    # =========================================================================
    
    def submit_route_request(self, request: RouteRequest) -> Future:
        """
        Submit a routing request for async processing.
        
        CONCURRENCY: Uses ThreadPoolExecutor to process request
        in a worker thread. Returns immediately with a Future.
        
        Args:
            request: RouteRequest to process
            
        Returns:
            Future that will contain RouteResponse when complete
        """
        return self._executor.submit(self.compute_route, request)
    
    def submit_batch_requests(
        self, 
        requests: List[RouteRequest]
    ) -> Dict[str, Future]:
        """
        Submit multiple routing requests for parallel processing.
        
        CONCURRENCY: All requests are processed in parallel by
        the thread pool. Good for batch route computation.
        
        Args:
            requests: List of RouteRequest objects
            
        Returns:
            Dict mapping request_id to Future
        """
        futures = {}
        for request in requests:
            future = self.submit_route_request(request)
            futures[request.request_id] = future
        return futures
    
    def compute_routes_parallel(
        self, 
        requests: List[RouteRequest]
    ) -> List[RouteResponse]:
        """
        Compute multiple routes in parallel and wait for all to complete.
        
        CONCURRENCY: Uses ThreadPoolExecutor to compute all routes
        simultaneously, then collects results.
        
        Args:
            requests: List of RouteRequest objects
            
        Returns:
            List of RouteResponse objects (in same order as requests)
        """
        # Submit all requests
        futures_to_request = {}
        for request in requests:
            future = self.submit_route_request(request)
            futures_to_request[future] = request.request_id
        
        # Collect results
        results = {}
        for future in as_completed(futures_to_request.keys()):
            request_id = futures_to_request[future]
            try:
                results[request_id] = future.result()
            except Exception as e:
                # Should not happen as compute_route handles exceptions
                results[request_id] = RouteResponse(
                    request_id=request_id,
                    user_id=0,
                    car_id=0,
                    route_edges=[],
                    route_nodes=[],
                    eta=0,
                    total_distance=0,
                    success=False,
                    error_message=str(e)
                )
        
        # Return in original order
        return [results[req.request_id] for req in requests]
    
    # =========================================================================
    # QUEUE-BASED ROUTING (Producer-Consumer pattern)
    # =========================================================================
    
    def start_queue_workers(self):
        """
        Start background worker threads that process the request queue.
        
        CONCURRENCY: Creates N worker threads that continuously
        pull requests from the queue and compute routes.
        """
        if self._running:
            return
        
        self._running = True
        
        for i in range(self.num_workers):
            thread = threading.Thread(
                target=self._queue_worker,
                name=f"routing_queue_worker_{i}",
                daemon=True
            )
            thread.start()
            self._worker_threads.append(thread)
        
        print(f"Started {self.num_workers} routing queue workers")
    
    def stop_queue_workers(self):
        """Stop the background worker threads."""
        self._running = False
        
        # Send poison pills to stop workers
        for _ in self._worker_threads:
            try:
                self._request_queue.put(None, timeout=1)
            except queue.Full:
                pass
        
        # Wait for workers to finish
        for thread in self._worker_threads:
            thread.join(timeout=2)
        
        self._worker_threads = []
        print("Stopped routing queue workers")
    
    def enqueue_request(
        self, 
        request: RouteRequest, 
        callback=None,
        timeout: float = None
    ) -> bool:
        """
        Add a request to the processing queue.
        
        CONCURRENCY: Thread-safe queue operation.
        Request will be processed by a worker thread.
        
        Args:
            request: RouteRequest to process
            callback: Optional function to call with response
            timeout: Optional timeout for queue put
            
        Returns:
            True if queued successfully, False if queue full
        """
        try:
            self._request_queue.put(
                (request, callback),
                timeout=timeout
            )
            return True
        except queue.Full:
            return False
    
    def _queue_worker(self):
        """
        Worker thread that processes requests from the queue.
        
        CONCURRENCY: Runs in its own thread, pulls requests
        from shared queue, computes routes independently.
        """
        while self._running:
            try:
                item = self._request_queue.get(timeout=1)
                
                if item is None:  # Poison pill
                    break
                
                request, callback = item
                
                # Compute the route
                response = self.compute_route(request)
                
                # Call callback if provided
                if callback:
                    try:
                        callback(response)
                    except Exception as e:
                        print(f"Callback error: {e}")
                
                self._request_queue.task_done()
                
            except queue.Empty:
                continue
            except Exception as e:
                print(f"Queue worker error: {e}")
    
    # =========================================================================
    # STATISTICS
    # =========================================================================
    
    def get_stats(self) -> Dict[str, Any]:
        """Get routing service statistics."""
        with self._stats_lock:
            avg_time = (
                self._total_computation_time / self._total_requests
                if self._total_requests > 0 else 0
            )
            return {
                'total_requests': self._total_requests,
                'successful_routes': self._successful_routes,
                'failed_routes': self._failed_routes,
                'success_rate': (
                    self._successful_routes / self._total_requests * 100
                    if self._total_requests > 0 else 0
                ),
                'avg_computation_time_ms': avg_time * 1000,
                'num_workers': self.num_workers,
                'queue_size': self._request_queue.qsize(),
                'queue_capacity': ROUTING_QUEUE_SIZE
            }
    
    def shutdown(self):
        """Shutdown the routing service."""
        self.stop_queue_workers()
        self._executor.shutdown(wait=True)


# =============================================================================
# TEST: Demonstrate parallel routing
# =============================================================================
if __name__ == "__main__":
    import uuid
    
    print("Testing Routing Service...")
    
    # Create graph manager and routing service
    graph_manager = GraphManager()
    routing_service = RoutingService(graph_manager, num_workers=4)
    
    # Create test requests
    nodes = graph_manager.get_all_nodes()
    requests = []
    for i in range(20):
        start = nodes[i % len(nodes)]
        end = nodes[(i + 50) % len(nodes)]
        requests.append(RouteRequest(
            request_id=str(uuid.uuid4()),
            user_id=i,
            car_id=i,
            start_node=start,
            destination_node=end,
            timestamp=time.time()
        ))
    
    # =================================================================
    # TEST 1: Sequential routing
    # =================================================================
    print("\n--- Test 1: Sequential Routing ---")
    start_time = time.time()
    sequential_results = []
    for req in requests:
        result = routing_service.compute_route(req)
        sequential_results.append(result)
    sequential_time = time.time() - start_time
    print(f"Sequential: {len(requests)} routes in {sequential_time:.3f}s")
    
    # =================================================================
    # TEST 2: Parallel routing with ThreadPoolExecutor
    # =================================================================
    print("\n--- Test 2: Parallel Routing ---")
    start_time = time.time()
    parallel_results = routing_service.compute_routes_parallel(requests)
    parallel_time = time.time() - start_time
    print(f"Parallel: {len(requests)} routes in {parallel_time:.3f}s")
    print(f"Speedup: {sequential_time / parallel_time:.2f}x")
    
    # Print some results
    print("\nSample results:")
    for i, result in enumerate(parallel_results[:3]):
        if result.success:
            print(f"  Route {i}: {result.route_nodes[:3]}...{result.route_nodes[-1]} "
                  f"ETA={result.eta:.1f}s, dist={result.total_distance:.0f}m")
        else:
            print(f"  Route {i}: FAILED - {result.error_message}")
    
    # Print stats
    print(f"\nService stats: {routing_service.get_stats()}")
    
    # Cleanup
    routing_service.shutdown()
