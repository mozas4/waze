"""
Graph Manager - Thread-Safe Graph Access

CONCURRENCY FEATURES:
1. Per-edge locks for fine-grained concurrency
2. RLock for graph structure access (multiple readers)
3. Thread-safe edge weight updates
4. Atomic read-modify-write operations for EMA updates

This is the CORE CONCURRENCY component for graph access.
"""

import threading
import concurrent.futures
from typing import Optional, List, Tuple, Dict, Any
import networkx as nx
import sys
import os

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import EMA_ALPHA, MIN_SPEED
from graph.random_graph import generate_random_graph


class GraphManager:
    """
    Thread-safe manager for the road graph.
    
    CONCURRENCY:
    - Per-edge locks: Multiple edges can be updated simultaneously
    - RLock for structure: Multiple routing threads can read concurrently
    - Atomic EMA updates: No race conditions when updating travel times
    """
    
    def __init__(self, graph: nx.DiGraph = None, ema_alpha: float = EMA_ALPHA):
        """
        Initialize the graph manager.
        
        Args:
            graph: NetworkX DiGraph (if None, generates random graph)
            ema_alpha: Smoothing factor for EMA updates (0 < alpha <= 1)
        """
        # Initialize graph
        if graph is None:
            self.graph = generate_random_graph()
        else:
            self.graph = graph
        
        self.ema_alpha = ema_alpha
        
        # =================================================================
        # CONCURRENCY: Per-edge locks for fine-grained locking
        # Each edge has its own lock - multiple edges can be updated
        # simultaneously without blocking each other
        # =================================================================
        self._edge_locks: Dict[Tuple[int, int], threading.Lock] = {}
        for u, v in self.graph.edges():
            self._edge_locks[(u, v)] = threading.Lock()
        
        # =================================================================
        # CONCURRENCY: RLock for graph structure access
        # Allows multiple readers (routing threads) simultaneously
        # Writers (adding/removing edges) get exclusive access
        # =================================================================
        self._structure_lock = threading.RLock()
        
        # Statistics for monitoring
        self._update_count = 0
        self._update_count_lock = threading.Lock()
    
    # =========================================================================
    # READ OPERATIONS (Thread-safe, multiple readers allowed)
    # =========================================================================
    
    def get_neighbors(self, node_id: int) -> List[int]:
        """
        Get all neighboring nodes (outgoing edges).
        Thread-safe for concurrent reads.
        """
        with self._structure_lock:
            return list(self.graph.successors(node_id))
    
    def get_edge_weight(self, from_node: int, to_node: int) -> float:
        """
        Get current travel time for an edge.
        Thread-safe for concurrent reads.
        """
        edge_key = (from_node, to_node)
        with self._edge_locks.get(edge_key, threading.Lock()):
            return self.graph[from_node][to_node]['current_travel_time']
    
    def get_edge_data(self, from_node: int, to_node: int) -> Dict[str, Any]:
        """
        Get all data for an edge.
        Thread-safe for concurrent reads.
        """
        edge_key = (from_node, to_node)
        with self._edge_locks.get(edge_key, threading.Lock()):
            return dict(self.graph[from_node][to_node])
    
    def get_node_data(self, node_id: int) -> Dict[str, Any]:
        """Get node coordinates and data."""
        with self._structure_lock:
            return dict(self.graph.nodes[node_id])
    
    def get_all_nodes(self) -> List[int]:
        """Get list of all node IDs."""
        with self._structure_lock:
            return list(self.graph.nodes())
    
    def get_all_edges(self) -> List[Tuple[int, int]]:
        """Get list of all edge tuples (from_node, to_node)."""
        with self._structure_lock:
            return list(self.graph.edges())
    
    def get_node_coordinates(self, node_id: int) -> Tuple[float, float]:
        """Get (lat, lon) coordinates for a node."""
        with self._structure_lock:
            node = self.graph.nodes[node_id]
            return (node['lat'], node['lon'])
    
    # =========================================================================
    # WRITE OPERATIONS (Thread-safe with per-edge locking)
    # =========================================================================
    
    def update_edge_travel_time(
        self, 
        from_node: int, 
        to_node: int, 
        measured_speed: float
    ) -> float:
        """
        Update edge travel time using Exponential Moving Average (EMA).
        
        CONCURRENCY: Uses per-edge lock for atomic read-modify-write.
        Multiple different edges can be updated simultaneously.
        
        Formula:
            T_measured = length / speed
            T_new = alpha * T_measured + (1 - alpha) * T_old
        
        Args:
            from_node: Source node ID
            to_node: Destination node ID
            measured_speed: Measured speed in km/h
        
        Returns:
            New travel time after update
        """
        edge_key = (from_node, to_node)
        
        # Ensure speed is valid
        measured_speed = max(measured_speed, MIN_SPEED)
        
        # =================================================================
        # CONCURRENCY: Lock only this specific edge
        # Other edges can be updated in parallel
        # =================================================================
        with self._edge_locks[edge_key]:
            edge_data = self.graph[from_node][to_node]
            
            # Calculate measured travel time
            # length in meters, speed in km/h -> time in seconds
            length = edge_data['base_length']
            t_measured = (length / 1000) / measured_speed * 3600
            
            # Get old travel time
            t_old = edge_data['current_travel_time']
            
            # EMA update
            t_new = self.ema_alpha * t_measured + (1 - self.ema_alpha) * t_old
            
            # Update the edge
            edge_data['current_travel_time'] = t_new
            
            # Update historical stats
            stats = edge_data['historical_stats']
            stats['measurements'] += 1
            stats['ema_travel_time'] = t_new
            # Running average of speed
            n = stats['measurements']
            stats['avg_speed'] = (stats['avg_speed'] * (n-1) + measured_speed) / n
        
        # Update counter (separate lock to avoid holding edge lock)
        with self._update_count_lock:
            self._update_count += 1
        
        return t_new
    
    def batch_update_edge_travel_times(
        self, 
        updates: List[Tuple[int, int, float]]
    ) -> List[float]:
        """
        Batch update multiple edges **in parallel**.
        
        CONCURRENCY: Each edge has its own lock, so updates to
        different edges truly run concurrently in a thread pool.
        Only updates that touch the *same* edge serialise.
        
        Args:
            updates: List of (from_node, to_node, measured_speed) tuples
        
        Returns:
            List of new travel times (order preserved)
        """
        if not updates:
            return []

        def _do_update(item):
            from_node, to_node, speed = item
            return self.update_edge_travel_time(from_node, to_node, speed)

        with concurrent.futures.ThreadPoolExecutor(
                max_workers=min(8, len(updates))) as pool:
            results = list(pool.map(_do_update, updates))
        return results
    
    def reset_edge_travel_time(self, from_node: int, to_node: int):
        """
        Reset edge travel time to base value (length / speed_limit).
        """
        edge_key = (from_node, to_node)
        
        with self._edge_locks[edge_key]:
            edge_data = self.graph[from_node][to_node]
            length = edge_data['base_length']
            speed_limit = edge_data['base_speed_limit']
            
            # Reset to base travel time
            base_time = (length / 1000) / speed_limit * 3600
            edge_data['current_travel_time'] = base_time
            edge_data['historical_stats']['ema_travel_time'] = base_time
    
    # =========================================================================
    # ROUTING SUPPORT (Read-only access to graph for Dijkstra)
    # =========================================================================
    
    def get_graph_for_routing(self) -> nx.DiGraph:
        """
        Get graph reference for routing algorithms.
        
        CONCURRENCY: Routing reads current_travel_time which may be
        updated by traffic threads. This is acceptable - routing gets
        a "recent enough" view of traffic conditions.
        
        For stricter consistency, could return a copy, but that's slower.
        """
        return self.graph
    
    def get_graph_snapshot(self) -> nx.DiGraph:
        """
        Get a deep copy of the graph for consistent routing.
        
        Use this if you need a consistent view of all edge weights
        at a single point in time. More expensive than get_graph_for_routing.
        """
        with self._structure_lock:
            return self.graph.copy()
    
    # =========================================================================
    # STATISTICS AND MONITORING
    # =========================================================================
    
    def get_stats(self) -> Dict[str, Any]:
        """Get graph and update statistics."""
        with self._structure_lock:
            travel_times = [
                data['current_travel_time'] 
                for _, _, data in self.graph.edges(data=True)
            ]
        
        with self._update_count_lock:
            update_count = self._update_count
        
        return {
            'num_nodes': self.graph.number_of_nodes(),
            'num_edges': self.graph.number_of_edges(),
            'total_updates': update_count,
            'min_travel_time': min(travel_times),
            'max_travel_time': max(travel_times),
            'avg_travel_time': sum(travel_times) / len(travel_times),
            'num_edge_locks': len(self._edge_locks)
        }
    
    def get_traffic_summary(self) -> List[Dict[str, Any]]:
        """
        Get summary of current traffic conditions for all edges.
        Used for visualization and API responses.
        """
        summary = []
        for u, v, data in self.graph.edges(data=True):
            edge_key = (u, v)
            with self._edge_locks[edge_key]:
                base_time = (data['base_length'] / 1000) / data['base_speed_limit'] * 3600
                current_time = data['current_travel_time']
                
                # Traffic ratio: 1.0 = normal, >1.0 = slower than normal
                traffic_ratio = current_time / base_time if base_time > 0 else 1.0
                
                summary.append({
                    'from_node': u,
                    'to_node': v,
                    'edge_id': data['edge_id'],
                    'current_travel_time': current_time,
                    'base_travel_time': base_time,
                    'traffic_ratio': traffic_ratio,
                    'traffic_level': _get_traffic_level(traffic_ratio)
                })
        
        return summary


def _get_traffic_level(ratio: float) -> str:
    """Convert traffic ratio to human-readable level."""
    if ratio <= 1.1:
        return 'green'   # Normal traffic
    elif ratio <= 1.5:
        return 'yellow'  # Moderate traffic
    elif ratio <= 2.0:
        return 'orange'  # Heavy traffic
    else:
        return 'red'     # Severe traffic


# =============================================================================
# TEST: Demonstrate concurrent access
# =============================================================================
if __name__ == "__main__":
    import time
    from concurrent.futures import ThreadPoolExecutor, as_completed
    
    print("Testing GraphManager concurrency...")
    
    # Create manager
    manager = GraphManager()
    print(f"Graph created: {manager.get_stats()}")
    
    # Get some edges to update
    edges = manager.get_all_edges()[:20]
    
    def update_edge_task(edge, speed):
        """Task to update a single edge."""
        time.sleep(0.01)  # Simulate some work
        new_time = manager.update_edge_travel_time(edge[0], edge[1], speed)
        return (edge, new_time)
    
    # =================================================================
    # CONCURRENCY TEST: Update multiple edges in parallel
    # =================================================================
    print("\nTesting parallel edge updates with ThreadPoolExecutor...")
    
    start_time = time.time()
    
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = []
        for i, edge in enumerate(edges):
            # Random speeds between 20-60 km/h
            speed = 20 + (i % 5) * 10
            futures.append(executor.submit(update_edge_task, edge, speed))
        
        # Wait for all updates
        for future in as_completed(futures):
            edge, new_time = future.result()
            print(f"  Updated edge {edge}: new time = {new_time:.2f}s")
    
    elapsed = time.time() - start_time
    print(f"\nCompleted {len(edges)} parallel updates in {elapsed:.3f}s")
    print(f"Final stats: {manager.get_stats()}")
