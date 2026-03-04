"""
Car Simulator - Full Implementation

FEATURES:
- Simulates multiple cars moving on the road network
- Cars follow paths calculated by Dijkstra algorithm
- Updates traffic density as cars traverse edges
- Supports rerouting when congestion is detected
"""

import threading
import time
import random
import concurrent.futures
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import heapq


class CarStatus(Enum):
    """Car status enum."""
    IDLE = "idle"
    MOVING = "moving"
    ARRIVED = "arrived"
    REROUTING = "rerouting"


@dataclass
class Car:
    """Represents a single car in the simulation."""
    id: int
    current_node: int
    destination_node: int
    path: List[int] = field(default_factory=list)
    path_index: int = 0
    status: CarStatus = CarStatus.IDLE
    speed: float = 40.0  # km/h
    progress: float = 0.0  # Progress on current edge (0-1)
    color: str = "#3498db"
    
    def get_position(self, nodes: Dict) -> Tuple[float, float]:
        """Get current interpolated position."""
        if not self.path or self.path_index >= len(self.path) - 1:
            # At destination or no path
            node = nodes.get(str(self.current_node), {})
            return (node.get('lat', 0), node.get('lon', 0))
        
        current = nodes.get(str(self.path[self.path_index]), {})
        next_node = nodes.get(str(self.path[self.path_index + 1]), {})
        
        # Interpolate position
        lat = current.get('lat', 0) + (next_node.get('lat', 0) - current.get('lat', 0)) * self.progress
        lon = current.get('lon', 0) + (next_node.get('lon', 0) - current.get('lon', 0)) * self.progress
        
        return (lat, lon)
    
    def to_dict(self, nodes: Dict) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        lat, lon = self.get_position(nodes)
        return {
            'id': self.id,
            'lat': lat,
            'lon': lon,
            'current_node': self.current_node,
            'destination': self.destination_node,
            'status': self.status.value,
            'progress': self.progress,
            'path_remaining': len(self.path) - self.path_index if self.path else 0,
            'color': self.color
        }


class TrafficManager:
    """Manages traffic density on edges."""
    
    def __init__(self):
        self.edge_traffic: Dict[Tuple[int, int], int] = {}  # Edge -> car count
        self.lock = threading.Lock()
    
    def add_car_to_edge(self, from_node: int, to_node: int):
        """Add a car to an edge."""
        with self.lock:
            key = (from_node, to_node)
            self.edge_traffic[key] = self.edge_traffic.get(key, 0) + 1
    
    def remove_car_from_edge(self, from_node: int, to_node: int):
        """Remove a car from an edge."""
        with self.lock:
            key = (from_node, to_node)
            if key in self.edge_traffic:
                self.edge_traffic[key] = max(0, self.edge_traffic[key] - 1)
                # Clean up zero entries to prevent stale data
                if self.edge_traffic[key] == 0:
                    del self.edge_traffic[key]
    
    def get_edge_traffic(self, from_node: int, to_node: int) -> int:
        """Get number of cars on an edge."""
        with self.lock:
            return self.edge_traffic.get((from_node, to_node), 0)
    
    def get_traffic_multiplier(self, from_node: int, to_node: int) -> float:
        """Get traffic multiplier for edge weight (more cars = slower)."""
        cars = self.get_edge_traffic(from_node, to_node)
        if cars <= 1:
            return 1.0
        elif cars <= 3:
            return 1.3
        elif cars <= 5:
            return 1.7
        else:
            return 2.0  # Heavy traffic - but not too slow
    
    def get_all_traffic(self) -> Dict[str, int]:
        """Get all edge traffic as string keys."""
        with self.lock:
            return {f"{k[0]}-{k[1]}": v for k, v in self.edge_traffic.items() if v > 0}
    
    def is_congested(self, from_node: int, to_node: int, threshold: int = 3) -> bool:
        """Check if an edge is congested."""
        return self.get_edge_traffic(from_node, to_node) >= threshold
    
    def rebuild_from_cars(self, cars: Dict):
        """
        Rebuild edge_traffic from actual car positions.
        This guarantees no stale traffic counts by recomputing from ground truth.
        """
        with self.lock:
            self.edge_traffic.clear()
            for car in cars.values():
                if car.status == CarStatus.MOVING and car.path and car.path_index < len(car.path) - 1:
                    key = (car.path[car.path_index], car.path[car.path_index + 1])
                    self.edge_traffic[key] = self.edge_traffic.get(key, 0) + 1


class CarSimulator:
    """
    Main car simulation controller.
    
    FEATURES:
    - Spawn multiple cars with random routes
    - Move cars along their paths
    - Track traffic density
    - Support dynamic rerouting
    """
    
    def __init__(self, graph_manager=None, dijkstra=None, traffic_service=None):
        """
        Initialize the car simulator.
        
        Args:
            graph_manager: GraphManager instance for graph access
            dijkstra: AdaptiveDijkstra instance for pathfinding
            traffic_service: Optional TrafficService for queue-based updates;
                             if None, updates go straight to GraphManager
        """
        self.graph_manager = graph_manager
        self.dijkstra = dijkstra
        self.traffic_service = traffic_service
        self.cars: Dict[int, Car] = {}
        self.traffic_manager = TrafficManager()
        self.running = False
        self.paused = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._car_id_counter = 0
        self.update_interval = 0.1  # seconds
        self.nodes: Dict = {}  # Node data cache
        
        # Simulation speed (higher = faster movement on map)
        # 12.5x gives slow, easy to follow movement
        self.speed_multiplier = 12.5
        
        # Callbacks
        self.on_update = None
        
        # Colors for cars
        self.car_colors = [
            '#3498db',  # Blue
            '#e74c3c',  # Red
            '#2ecc71',  # Green
            '#f39c12',  # Orange
            '#9b59b6',  # Purple
            '#1abc9c',  # Teal
            '#e91e63',  # Pink
            '#00bcd4',  # Cyan
        ]
    
    def set_nodes(self, nodes: Dict):
        """Set node data for position calculations."""
        self.nodes = nodes
    
    def spawn_car(self, source: int = None, destination: int = None, path: List[int] = None) -> Optional[Car]:
        """
        Spawn a new car.
        
        Args:
            source: Starting node (random if None)
            destination: Destination node (random if None)
            path: Pre-computed path to follow (if None, computes a new one)
            
        Returns:
            The spawned Car object or None if failed
        """
        if not self.graph_manager:
            return None
        
        nodes = list(self.graph_manager.graph.nodes())
        if len(nodes) < 2:
            return None
        
        # Pick random source and destination if not specified
        if source is None:
            source = random.choice(nodes)
        if destination is None:
            # Pick a different destination
            destination = random.choice([n for n in nodes if n != source])
        
        # Use provided path or find one
        if path and len(path) >= 2:
            total_time = 0
        else:
            path, total_time = self._find_path(source, destination)
        
        if not path or len(path) < 2:
            return None
        
        with self._lock:
            self._car_id_counter += 1
            car_id = self._car_id_counter
            
            car = Car(
                id=car_id,
                current_node=source,
                destination_node=destination,
                path=path,
                path_index=0,
                status=CarStatus.MOVING,
                color=self.car_colors[car_id % len(self.car_colors)]
            )
            
            self.cars[car_id] = car
            
            # Add to first edge traffic
            if len(path) > 1:
                self.traffic_manager.add_car_to_edge(path[0], path[1])
        
        return car
    
    def spawn_multiple_cars(self, count: int) -> List[Car]:
        """
        Spawn multiple cars with random routes.

        CONCURRENCY: Path-finding for each car is the expensive part.
        We compute paths in parallel, then spawn cars sequentially
        (spawn_car mutates shared state under self._lock).
        """
        if not self.graph_manager:
            return []

        nodes = list(self.graph_manager.graph.nodes())
        if len(nodes) < 2:
            return []

        # Pick random (source, dest) pairs
        pairs = []
        for _ in range(count):
            src = random.choice(nodes)
            dst = random.choice([n for n in nodes if n != src])
            pairs.append((src, dst))

        # Parallel path-finding
        def _find(pair):
            return pair, self._find_path(pair[0], pair[1])

        paths = {}
        with concurrent.futures.ThreadPoolExecutor(
                max_workers=min(8, count)) as pool:
            for (src, dst), (path, cost) in pool.map(_find, pairs):
                if path and len(path) >= 2:
                    paths[(src, dst)] = path

        # Sequential spawn (needs self._lock inside spawn_car)
        cars = []
        for (src, dst), path in paths.items():
            car = self.spawn_car(source=src, destination=dst, path=path)
            if car:
                cars.append(car)
        return cars
    
    def _find_path(self, source: int, destination: int) -> Tuple[Optional[List[int]], Optional[float]]:
        """Find path using Dijkstra algorithm with traffic awareness."""
        if self.dijkstra:
            result = self.dijkstra.find_shortest_path(source, destination)
            if result and len(result) >= 2:
                return result[0], result[1]
        
        # Fallback: Use NetworkX if no dijkstra instance
        if self.graph_manager:
            try:
                import networkx as nx
                path = nx.shortest_path(
                    self.graph_manager.graph, 
                    source, 
                    destination, 
                    weight='current_travel_time'
                )
                return path, 0
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                return None, None
        
        return None, None
    
    def _find_path_avoiding_congestion(self, source: int, destination: int, avoid_edges: List[Tuple[int, int]]) -> Tuple[Optional[List[int]], Optional[float]]:
        """Find path avoiding congested edges."""
        if not self.graph_manager:
            return None, None
        
        import networkx as nx
        
        # Create a copy of the graph with adjusted weights
        G = self.graph_manager.graph.copy()
        
        # Ensure all edges have travel time and increase weight of congested edges
        for u, v, key, data in G.edges(keys=True, data=True):
            # Set default travel time if missing
            if 'current_travel_time' not in data or data['current_travel_time'] is None:
                data['current_travel_time'] = 10.0  # Default 10 seconds
        
        # Increase weight of congested edges (for MultiDiGraph)
        for u, v in avoid_edges:
            if G.has_edge(u, v):
                # MultiDiGraph: G[u][v] returns dict of {key: edge_data}
                edge_dict = G[u][v]
                for key in edge_dict:
                    current_time = edge_dict[key].get('current_travel_time', 10.0)
                    edge_dict[key]['current_travel_time'] = current_time * 10  # Make expensive
        
        try:
            path = nx.shortest_path(G, source, destination, weight='current_travel_time')
            return path, 0
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return None, None
    
    def update_cars(self):
        """
        Update all car positions.
        
        CONCURRENCY: Fan out per-car updates in a thread pool.
        Each car is independent; shared state (traffic_manager) is
        already guarded by its own lock.  Only the final cleanup
        (removing arrived cars) serialises back under self._lock.
        """
        # 1. Snapshot active cars under lock (fast)
        with self._lock:
            moving_cars = [(cid, car) for cid, car in self.cars.items()
                           if car.status == CarStatus.MOVING]

        if not moving_cars:
            # No moving cars - ensure traffic counts are zeroed out
            self.traffic_manager.rebuild_from_cars({})
            return

        # 2. Parallel per-car step (I/O-light, GIL-friendly)
        def _step(item):
            car_id, car = item
            try:
                self._update_car(car)
            except Exception as e:
                print(f"Error updating car {car_id}: {e}")

        with concurrent.futures.ThreadPoolExecutor(
                max_workers=min(8, len(moving_cars))) as pool:
            list(pool.map(_step, moving_cars))

        # 3. Remove arrived cars under lock (serialised)
        with self._lock:
            arrived_cars = [cid for cid, c in self.cars.items()
                            if c.status == CarStatus.ARRIVED]
            for car_id in arrived_cars:
                self._remove_car(car_id)

        # 4. Reconcile traffic counts with actual car positions
        # This guarantees no stale entries by rebuilding from ground truth
        with self._lock:
            self.traffic_manager.rebuild_from_cars(self.cars)

        # 5. Push car-count-based speed reports to GraphManager
        #    so edges with more cars get higher travel times.
        #    For each edge with cars we derive:
        #        effective_speed = base_speed_limit / traffic_multiplier
        #    and send that as a measured speed observation.
        self._push_traffic_to_graph()
    
    def _push_traffic_to_graph(self):
        """
        Translate car counts per edge into speed observations and
        push them into GraphManager.batch_update_edge_travel_times().

        LOGIC:
          - Each edge has a base_speed_limit (km/h) stored in graph data.
          - TrafficManager.get_traffic_multiplier() returns a multiplier
            based on how many cars are currently on the edge
            (1× for 0-1 cars, up to 2× for 6+ cars).
          - effective_speed = base_speed_limit / multiplier
          - That lower speed is sent as a traffic report, which raises
            the edge's current_travel_time via an EMA update inside
            GraphManager.update_edge_travel_time().

        This runs once per simulation tick (after rebuild_from_cars),
        so the graph always reflects the latest congestion.
        """
        if not self.graph_manager:
            return

        # Collect edges that currently have cars on them
        with self.traffic_manager.lock:
            occupied_edges = dict(self.traffic_manager.edge_traffic)

        if not occupied_edges:
            return

        updates = []  # list of (from_node, to_node, effective_speed)

        for (u, v), car_count in occupied_edges.items():
            if car_count <= 0:
                continue

            # Read base speed limit from the edge data
            try:
                edge_dict = self.graph_manager.graph.get_edge_data(u, v)
                if edge_dict is None:
                    continue
                # MultiDiGraph: edge_dict is {key: {data}}
                first_key = next(iter(edge_dict))
                base_speed = edge_dict[first_key].get('base_speed_limit', 50.0)
            except (StopIteration, KeyError):
                base_speed = 50.0  # sensible default km/h

            multiplier = self.traffic_manager.get_traffic_multiplier(u, v)
            effective_speed = base_speed / multiplier
            updates.append((u, v, effective_speed))

        if not updates:
            return

        try:
            if self.traffic_service:
                # Use queue-based path (non-blocking for producers)
                self.traffic_service.report_traffic_batch(updates)
            else:
                # Direct update path
                self.graph_manager.batch_update_edge_travel_times(updates)
        except Exception as e:
            print(f"[CarSimulator] traffic→graph update error: {e}")

    def _update_car(self, car: Car):
        """Update a single car's position."""
        if not car.path or car.path_index >= len(car.path) - 1:
            car.status = CarStatus.ARRIVED
            return
        
        # Safety check: path_index must be within valid range
        if car.path_index < 0:
            car.path_index = 0
        if car.path_index >= len(car.path):
            car.status = CarStatus.ARRIVED
            return
        
        # Ensure car is in MOVING status
        if car.status not in [CarStatus.MOVING, CarStatus.REROUTING]:
            car.status = CarStatus.MOVING
        
        # Get current and next node
        current_node = car.path[car.path_index]
        
        # Safety check: make sure we have a next node
        if car.path_index + 1 >= len(car.path):
            car.status = CarStatus.ARRIVED
            return
            
        next_node = car.path[car.path_index + 1]
        
        # Check if edge exists in graph
        if not self.graph_manager.graph.has_edge(current_node, next_node):
            # Edge doesn't exist - remove car from traffic count and skip
            self.traffic_manager.remove_car_from_edge(current_node, next_node)
            car.path_index += 1
            car.progress = 0.0
            car.current_node = next_node
            # Add to next edge if available
            if car.path_index < len(car.path) - 1:
                new_next = car.path[car.path_index + 1]
                self.traffic_manager.add_car_to_edge(car.current_node, new_next)
            else:
                car.status = CarStatus.ARRIVED
            return
        
        # Get edge data for travel time
        # For MultiDiGraph, get_edge_data returns dict of edges {key: {data}}
        edge_dict = self.graph_manager.graph.get_edge_data(current_node, next_node)
        if edge_dict:
            first_key = next(iter(edge_dict))
            base_time = edge_dict[first_key].get('current_travel_time', 10.0)
        else:
            base_time = 10.0  # Default 10 seconds if no edge data
        
        # Apply traffic multiplier
        traffic_mult = self.traffic_manager.get_traffic_multiplier(current_node, next_node)
        travel_time = base_time * traffic_mult
        
        # Calculate progress increment (based on update interval and speed multiplier)
        if travel_time > 0:
            progress_per_second = 1.0 / travel_time * self.speed_multiplier
            car.progress += progress_per_second * self.update_interval
        
        # Check if reached next node
        if car.progress >= 1.0:
            # Remove from current edge
            self.traffic_manager.remove_car_from_edge(current_node, next_node)
            
            # Move to next node
            car.path_index += 1
            car.current_node = next_node
            car.progress = 0.0
            
            # Check if arrived at destination
            if car.path_index >= len(car.path) - 1:
                car.status = CarStatus.ARRIVED
                # Mark for removal instead of immediate removal
                return
            else:
                # Add to new edge
                new_next = car.path[car.path_index + 1]
                self.traffic_manager.add_car_to_edge(car.current_node, new_next)
                
                # Check for congestion AHEAD (not on current edge, but on FUTURE edges)
                # Only reroute if there's congestion on edges we haven't entered yet
                self._try_reroute_ahead(car)
    
    def _remove_car(self, car_id: int):
        """Remove a car from the simulation when it reaches destination."""
        if car_id in self.cars:
            car = self.cars[car_id]
            
            # Remove car from current edge traffic if it's on an edge
            if car.path and car.path_index < len(car.path) - 1:
                current_node = car.path[car.path_index]
                next_node = car.path[car.path_index + 1]
                self.traffic_manager.remove_car_from_edge(current_node, next_node)
            
            # Remove from cars dict
            del self.cars[car_id]
    
    def _schedule_respawn(self, car: Car):
        """Schedule car respawn after arrival."""
        def respawn():
            time.sleep(1)  # Wait 1 second
            if self.running and car.id in self.cars:
                # Pick new random destination
                nodes = list(self.graph_manager.graph.nodes())
                new_dest = random.choice([n for n in nodes if n != car.current_node])
                path, _ = self._find_path(car.current_node, new_dest)
                
                if path and len(path) >= 2:
                    with self._lock:
                        car.path = path
                        car.path_index = 0
                        car.destination_node = new_dest
                        car.status = CarStatus.MOVING
                        car.progress = 0.0
                        self.traffic_manager.add_car_to_edge(path[0], path[1])
        
        threading.Thread(target=respawn, daemon=True).start()
    
    def _try_reroute(self, car: Car):
        """Legacy reroute function - redirects to new implementation."""
        self._try_reroute_ahead(car)
    
    def _try_reroute_ahead(self, car: Car):
        """
        Try to reroute car to avoid congestion AHEAD.
        
        Key difference: Only checks edges the car hasn't entered yet.
        Cars already on a busy road keep moving through it (just slower).
        Only cars approaching a busy road get rerouted around it.
        """
        if car.status != CarStatus.MOVING:
            return
        
        # Only check edges AHEAD of current position (starting from path_index + 1)
        # The car is already ON path[path_index] -> path[path_index + 1]
        # So we check from path_index + 1 onwards
        congested_edges_ahead = []
        for i in range(car.path_index + 1, len(car.path) - 1):
            u, v = car.path[i], car.path[i + 1]
            if self.traffic_manager.is_congested(u, v, threshold=3):
                congested_edges_ahead.append((u, v))
        
        if not congested_edges_ahead:
            return  # No congestion ahead, continue on current path
        
        # Find alternative path from CURRENT node (where we just arrived)
        # NOT from next_node, because we need a complete path from current position
        current_node = car.path[car.path_index]
        
        # Remember the old next node so we can fix traffic counts
        old_next_node = car.path[car.path_index + 1] if car.path_index + 1 < len(car.path) else None
        
        car.status = CarStatus.REROUTING
        new_path, _ = self._find_path_avoiding_congestion(
            current_node, 
            car.destination_node, 
            congested_edges_ahead
        )
        
        if new_path and len(new_path) >= 2:
            # new_path starts from current_node and goes to destination
            # Verify the path starts from our current position
            if new_path[0] == current_node:
                new_next_node = new_path[1]
                
                # Fix traffic counts: remove from old edge, add to new edge
                # (only if the next node actually changed)
                if old_next_node is not None and old_next_node != new_next_node:
                    self.traffic_manager.remove_car_from_edge(current_node, old_next_node)
                    self.traffic_manager.add_car_to_edge(current_node, new_next_node)
                
                # Replace the entire remaining path with new path
                old_path_before = car.path[:car.path_index]
                car.path = old_path_before + new_path
                # path_index stays the same - we're at the same node
                # progress stays 0 - we just arrived at this node
                
        car.status = CarStatus.MOVING
    
    def start(self):
        """Start the simulation loop."""
        if self.running:
            return
        
        self.running = True
        self._thread = threading.Thread(target=self._simulation_loop, daemon=True)
        self._thread.start()
    
    def stop(self):
        """Stop the simulation."""
        self.running = False
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None
    
    def pause(self):
        """Pause the simulation."""
        self.paused = True
    
    def resume(self):
        """Resume the simulation."""
        self.paused = False
    
    def _simulation_loop(self):
        """Main simulation loop."""
        while self.running:
            if not self.paused:
                self.update_cars()
                
                if self.on_update:
                    self.on_update(self.get_cars())
            
            time.sleep(self.update_interval)
    
    def get_cars(self) -> List[Dict]:
        """Get all cars as list of dictionaries."""
        with self._lock:
            return [car.to_dict(self.nodes) for car in self.cars.values()]
    
    def get_traffic(self) -> Dict:
        """Get current traffic state."""
        return self.traffic_manager.get_all_traffic()
    
    def get_stats(self) -> Dict:
        """Get simulation statistics."""
        with self._lock:
            moving = sum(1 for c in self.cars.values() if c.status == CarStatus.MOVING)
            arrived = sum(1 for c in self.cars.values() if c.status == CarStatus.ARRIVED)
            rerouting = sum(1 for c in self.cars.values() if c.status == CarStatus.REROUTING)
        
        return {
            'total_cars': len(self.cars),
            'moving': moving,
            'arrived': arrived,
            'rerouting': rerouting,
            'running': self.running,
            'paused': self.paused,
            'speed_multiplier': self.speed_multiplier,
            'congested_edges': len([k for k, v in self.traffic_manager.edge_traffic.items() if v >= 3])
        }
    
    def clear_all(self):
        """Remove all cars."""
        with self._lock:
            self.cars.clear()
            self.traffic_manager.edge_traffic.clear()
            self._car_id_counter = 0
