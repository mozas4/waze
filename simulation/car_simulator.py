"""
Car Simulator - Parallel Vehicle Simulation

CONCURRENCY FEATURES:
1. ThreadPoolExecutor for parallel car simulation
2. Each car runs independently in its own thread
3. Concurrent traffic report generation
4. Thread-safe state management per car
5. Producer pattern: cars produce traffic reports

This module simulates multiple cars driving on the road network,
sending traffic reports that update edge weights.
"""

import threading
import time
import random
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum
import sys
import os

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import (
    NUM_CARS, NUM_USER_CARS, SIMULATION_DELTA_T, REPORT_INTERVAL,
    SIMULATION_WORKERS, CAR_SPEED_VARIANCE
)
from graph.graph_manager import GraphManager
from server.routing_service import RoutingService, RouteRequest
from server.traffic_service import TrafficService, TrafficReport


class CarState(Enum):
    """Possible states for a simulated car."""
    WAITING_FOR_ROUTE = "waiting_for_route"
    DRIVING = "driving"
    ARRIVED = "arrived"
    IDLE = "idle"


@dataclass
class Car:
    """
    Represents a simulated car/vehicle.
    
    Each car:
    - Requests routes from the routing service
    - Follows the route step by step
    - Sends traffic reports periodically
    - Updates its position based on speed
    """
    car_id: int
    user_id: int
    
    # Current position
    current_node: int = 0
    current_edge_index: int = 0
    position_on_edge: float = 0.0  # 0.0 to 1.0
    
    # Route
    route_nodes: List[int] = field(default_factory=list)
    route_edges: List[int] = field(default_factory=list)
    
    # Speed and state
    speed: float = 50.0  # km/h
    state: CarState = CarState.IDLE
    
    # Destination
    destination_node: int = 0
    
    # Statistics
    total_distance: float = 0.0
    total_time: float = 0.0
    reports_sent: int = 0
    
    # Thread safety - each car has its own lock
    _lock: threading.Lock = field(default_factory=threading.Lock)


class CarSimulator:
    """
    Simulates multiple cars driving on the road network.
    
    CONCURRENCY:
    - ThreadPoolExecutor for parallel car updates
    - Each car runs independently (embarrassingly parallel)
    - Cars produce traffic reports concurrently
    - Thread-safe car state with per-car locks
    """
    
    def __init__(
        self,
        graph_manager: GraphManager,
        routing_service: RoutingService,
        traffic_service: TrafficService,
        num_cars: int = NUM_CARS,
        num_workers: int = SIMULATION_WORKERS,
        delta_t: float = SIMULATION_DELTA_T,
        report_interval: int = REPORT_INTERVAL
    ):
        """
        Initialize the car simulator.
        
        Args:
            graph_manager: Thread-safe graph manager
            routing_service: Routing service for path computation
            traffic_service: Traffic service for sending reports
            num_cars: Number of cars to simulate
            num_workers: Number of worker threads
            delta_t: Simulation time step in seconds
            report_interval: Send report every N steps
        """
        self.graph_manager = graph_manager
        self.routing_service = routing_service
        self.traffic_service = traffic_service
        self.num_cars = num_cars
        self.num_workers = num_workers
        self.delta_t = delta_t
        self.report_interval = report_interval
        
        # =================================================================
        # CONCURRENCY: ThreadPoolExecutor for parallel car simulation
        # Each car update is submitted to the pool
        # =================================================================
        self._executor = ThreadPoolExecutor(
            max_workers=num_workers,
            thread_name_prefix="car_simulator"
        )
        
        # Cars
        self.cars: Dict[int, Car] = {}
        
        # Simulation state
        self._running = False
        self._simulation_thread: Optional[threading.Thread] = None
        self._simulation_time = 0.0
        self._step_count = 0
        
        # Statistics
        self._stats_lock = threading.Lock()
        self._total_routes_completed = 0
        self._total_reports_sent = 0
        
        # Node list for random destination selection
        self._nodes = graph_manager.get_all_nodes()
    
    def initialize_cars(self, num_cars: int = None, num_user_cars: int = None):
        """
        Create and initialize cars.
        
        User cars (0 to num_user_cars-1): Wait at first node for user to assign route
        AI cars (num_user_cars+): Start with random destinations for background traffic
        """
        if num_cars is None:
            num_cars = self.num_cars
        
        if num_user_cars is None:
            num_user_cars = NUM_USER_CARS
        
        self.num_user_cars = num_user_cars
        self.cars = {}
        
        for i in range(num_cars):
            # Random speed with variance
            base_speed = 40  # km/h
            speed = base_speed * (1 + random.uniform(-CAR_SPEED_VARIANCE, CAR_SPEED_VARIANCE))
            
            if i < num_user_cars:
                # USER CAR: Start at node 0, wait for user to assign route
                start_node = self._nodes[0] if self._nodes else 0
                car = Car(
                    car_id=i,
                    user_id=i,
                    current_node=start_node,
                    destination_node=start_node,  # No destination yet
                    speed=speed,
                    state=CarState.IDLE  # Wait for user to launch
                )
            else:
                # AI CAR: Random start and destination for background traffic
                start_node = random.choice(self._nodes)
                dest_node = random.choice(self._nodes)
                while dest_node == start_node:
                    dest_node = random.choice(self._nodes)
                    
                car = Car(
                    car_id=i,
                    user_id=i,
                    current_node=start_node,
                    destination_node=dest_node,
                    speed=speed,
                    state=CarState.WAITING_FOR_ROUTE
                )
            
            self.cars[i] = car
        
        print(f"Initialized {num_cars} cars ({num_user_cars} user cars, {num_cars - num_user_cars} AI cars)")
    
    # =========================================================================
    # CAR SIMULATION STEP (runs in thread pool)
    # =========================================================================
    
    def _simulate_car_step(self, car: Car) -> Dict[str, Any]:
        """
        Simulate one time step for a single car.
        
        CONCURRENCY: This method runs in a worker thread.
        Each car update is independent - perfect for parallelization.
        
        Thread safety: Uses car's lock for state updates.
        
        Returns:
            Dict with step results (for logging/debugging)
        """
        result = {
            'car_id': car.car_id,
            'state': None,
            'report_sent': False,
            'route_completed': False,
            'error': None
        }
        
        with car._lock:
            try:
                # Handle based on current state
                if car.state == CarState.WAITING_FOR_ROUTE:
                    self._request_route(car)
                    result['state'] = 'requested_route'
                    
                elif car.state == CarState.DRIVING:
                    # Move the car
                    self._move_car(car)
                    result['state'] = 'driving'
                    
                    # Send traffic report periodically
                    if self._step_count % self.report_interval == 0:
                        self._send_traffic_report(car)
                        result['report_sent'] = True
                    
                    # Check if arrived
                    if car.state == CarState.ARRIVED:
                        result['route_completed'] = True
                        self._on_route_completed(car)
                
                elif car.state == CarState.ARRIVED:
                    # Assign new destination
                    self._assign_new_destination(car)
                    result['state'] = 'new_destination'
                
                elif car.state == CarState.IDLE:
                    result['state'] = 'idle'
                    
            except Exception as e:
                result['error'] = str(e)
        
        return result
    
    def _request_route(self, car: Car):
        """Request a route from current position to destination."""
        request = RouteRequest(
            request_id=str(uuid.uuid4()),
            user_id=car.user_id,
            car_id=car.car_id,
            start_node=car.current_node,
            destination_node=car.destination_node,
            timestamp=time.time()
        )
        
        response = self.routing_service.compute_route(request)
        
        if response.success and len(response.route_nodes) > 1:
            car.route_nodes = response.route_nodes
            car.route_edges = response.route_edges
            car.current_edge_index = 0
            car.position_on_edge = 0.0
            car.state = CarState.DRIVING
        else:
            # No route found - try different destination
            self._assign_new_destination(car)
    
    def _move_car(self, car: Car):
        """
        Move car along its route based on speed and delta_t.
        
        Updates position_on_edge and transitions to next edge when needed.
        """
        if car.current_edge_index >= len(car.route_edges):
            car.state = CarState.ARRIVED
            return
        
        # Get current edge
        current_node_idx = car.current_edge_index
        from_node = car.route_nodes[current_node_idx]
        to_node = car.route_nodes[current_node_idx + 1]
        
        edge_data = self.graph_manager.get_edge_data(from_node, to_node)
        edge_length = edge_data['base_length']  # meters
        
        # Calculate distance traveled in this step
        # speed in km/h, delta_t in seconds -> distance in meters
        distance = (car.speed / 3.6) * self.delta_t
        
        # Update position on edge (0.0 to 1.0)
        position_delta = distance / edge_length if edge_length > 0 else 1.0
        car.position_on_edge += position_delta
        car.total_distance += distance
        car.total_time += self.delta_t
        
        # Check if we've completed the current edge
        while car.position_on_edge >= 1.0 and car.state == CarState.DRIVING:
            # Move to next edge
            car.position_on_edge -= 1.0
            car.current_edge_index += 1
            car.current_node = to_node
            
            # Check if arrived at destination
            if car.current_edge_index >= len(car.route_edges):
                car.state = CarState.ARRIVED
                car.position_on_edge = 0.0
                break
            
            # Get next edge for continued movement
            current_node_idx = car.current_edge_index
            from_node = car.route_nodes[current_node_idx]
            to_node = car.route_nodes[current_node_idx + 1]
    
    def _send_traffic_report(self, car: Car):
        """Send a traffic report to the traffic service."""
        if car.current_edge_index >= len(car.route_edges):
            return
        
        from_node = car.route_nodes[car.current_edge_index]
        to_node = car.route_nodes[car.current_edge_index + 1]
        edge_data = self.graph_manager.get_edge_data(from_node, to_node)
        
        # Add some noise to reported speed (simulating real-world variance)
        reported_speed = car.speed * (1 + random.uniform(-0.1, 0.1))
        
        report = TrafficReport(
            report_id=str(uuid.uuid4()),
            user_id=car.user_id,
            car_id=car.car_id,
            timestamp=time.time(),
            edge_id=edge_data['edge_id'],
            from_node=from_node,
            to_node=to_node,
            position_on_edge=car.position_on_edge,
            speed=reported_speed
        )
        
        # Submit report to traffic service (async)
        self.traffic_service.submit_report(report)
        car.reports_sent += 1
        
        with self._stats_lock:
            self._total_reports_sent += 1
    
    def _on_route_completed(self, car: Car):
        """Handle car arriving at destination."""
        with self._stats_lock:
            self._total_routes_completed += 1
    
    def _assign_new_destination(self, car: Car):
        """Assign a new random destination to the car (AI cars only)."""
        # User cars don't get new random destinations - they stay arrived
        if car.car_id < getattr(self, 'num_user_cars', 5):
            car.state = CarState.ARRIVED  # User car stays at destination
            return
            
        new_dest = random.choice(self._nodes)
        while new_dest == car.current_node:
            new_dest = random.choice(self._nodes)
        
        car.destination_node = new_dest
        car.route_nodes = []
        car.route_edges = []
        car.current_edge_index = 0
        car.position_on_edge = 0.0
        car.state = CarState.WAITING_FOR_ROUTE
    
    def assign_user_car_route(self, car_id: int, start_node: int, dest_node: int) -> Dict[str, Any]:
        """
        Assign a route to a user car and launch it.
        
        The car will be placed at the start node and begin driving to destination.
        """
        if car_id not in self.cars:
            return {'success': False, 'error': f'Car {car_id} not found'}
        
        if car_id >= getattr(self, 'num_user_cars', 5):
            return {'success': False, 'error': f'Car {car_id} is an AI car, not a user car'}
        
        if start_node not in self._nodes:
            return {'success': False, 'error': f'Start node {start_node} does not exist'}
        
        if dest_node not in self._nodes:
            return {'success': False, 'error': f'Destination node {dest_node} does not exist'}
        
        if start_node == dest_node:
            return {'success': False, 'error': 'Start and destination must be different'}
        
        car = self.cars[car_id]
        
        with car._lock:
            # Place car at start node
            car.current_node = start_node
            car.destination_node = dest_node
            car.route_nodes = []
            car.route_edges = []
            car.current_edge_index = 0
            car.position_on_edge = 0.0
            car.total_distance = 0.0
            car.total_time = 0.0
            car.state = CarState.WAITING_FOR_ROUTE
        
        return {
            'success': True,
            'car_id': car_id,
            'start_node': start_node,
            'destination_node': dest_node,
            'message': f'User car {car_id} launched from node {start_node} to node {dest_node}'
        }
    
    def reset_user_car(self, car_id: int) -> Dict[str, Any]:
        """
        Reset a user car to idle state at node 0.
        """
        if car_id not in self.cars:
            return {'success': False, 'error': f'Car {car_id} not found'}
        
        car = self.cars[car_id]
        
        with car._lock:
            start_node = self._nodes[0] if self._nodes else 0
            car.current_node = start_node
            car.destination_node = start_node
            car.route_nodes = []
            car.route_edges = []
            car.current_edge_index = 0
            car.position_on_edge = 0.0
            car.total_distance = 0.0
            car.total_time = 0.0
            car.state = CarState.IDLE
        
        return {'success': True, 'car_id': car_id, 'message': f'User car {car_id} reset'}
    
    def refresh_graph(self, new_graph_manager):
        """
        Update the graph manager and reinitialize cars.
        """
        self.graph_manager = new_graph_manager
        self._nodes = new_graph_manager.get_all_nodes()
        self.initialize_cars()
    
    # =========================================================================
    # SIMULATION CONTROL
    # =========================================================================
    
    def run_step(self) -> List[Dict[str, Any]]:
        """
        Run one simulation step for all cars.
        
        CONCURRENCY: All cars are updated in parallel using ThreadPoolExecutor.
        This is the core parallel operation - embarrassingly parallel workload.
        
        Returns:
            List of step results for each car
        """
        self._step_count += 1
        self._simulation_time += self.delta_t
        
        # =================================================================
        # CONCURRENCY: Submit all car updates to thread pool
        # =================================================================
        futures = {}
        for car_id, car in self.cars.items():
            future = self._executor.submit(self._simulate_car_step, car)
            futures[future] = car_id
        
        # Collect results
        results = []
        for future in as_completed(futures.keys()):
            try:
                result = future.result()
                results.append(result)
            except Exception as e:
                car_id = futures[future]
                results.append({
                    'car_id': car_id,
                    'error': str(e)
                })
        
        return results
    
    def run_simulation(
        self, 
        num_steps: int = 100,
        progress_callback: Callable[[int, int], None] = None
    ) -> Dict[str, Any]:
        """
        Run the simulation for a specified number of steps.
        
        CONCURRENCY: Each step updates all cars in parallel.
        
        Args:
            num_steps: Number of simulation steps to run
            progress_callback: Optional callback(current_step, total_steps)
            
        Returns:
            Simulation summary statistics
        """
        start_time = time.time()
        
        for step in range(num_steps):
            self.run_step()
            
            if progress_callback:
                progress_callback(step + 1, num_steps)
        
        elapsed = time.time() - start_time
        
        return {
            'total_steps': num_steps,
            'simulation_time': self._simulation_time,
            'real_time': elapsed,
            'speedup': self._simulation_time / elapsed if elapsed > 0 else 0,
            'routes_completed': self._total_routes_completed,
            'reports_sent': self._total_reports_sent,
            'cars_driving': sum(1 for c in self.cars.values() if c.state == CarState.DRIVING),
            'cars_arrived': sum(1 for c in self.cars.values() if c.state == CarState.ARRIVED),
            'cars_waiting': sum(1 for c in self.cars.values() if c.state == CarState.WAITING_FOR_ROUTE)
        }
    
    def start_continuous_simulation(self):
        """
        Start continuous simulation in a background thread.
        
        CONCURRENCY: Simulation runs in its own thread, car updates
        happen in the thread pool.
        """
        if self._running:
            return
        
        self._running = True
        self._simulation_thread = threading.Thread(
            target=self._continuous_simulation_loop,
            name="simulation_loop",
            daemon=True
        )
        self._simulation_thread.start()
        print("Started continuous simulation")
    
    def stop_continuous_simulation(self):
        """Stop the continuous simulation."""
        self._running = False
        if self._simulation_thread:
            self._simulation_thread.join(timeout=2)
        print("Stopped continuous simulation")
    
    def _continuous_simulation_loop(self):
        """Background thread loop for continuous simulation."""
        while self._running:
            self.run_step()
            time.sleep(self.delta_t * 0.1)  # Run faster than real-time
    
    # =========================================================================
    # STATISTICS
    # =========================================================================
    
    def get_stats(self) -> Dict[str, Any]:
        """Get simulation statistics."""
        with self._stats_lock:
            car_states = {}
            for state in CarState:
                car_states[state.value] = sum(
                    1 for c in self.cars.values() if c.state == state
                )
            
            return {
                'num_cars': len(self.cars),
                'simulation_time': self._simulation_time,
                'step_count': self._step_count,
                'routes_completed': self._total_routes_completed,
                'reports_sent': self._total_reports_sent,
                'car_states': car_states,
                'num_workers': self.num_workers,
                'is_running': self._running
            }
    
    def get_car_positions(self) -> List[Dict[str, Any]]:
        """Get current positions of all cars for visualization."""
        positions = []
        
        for car in self.cars.values():
            with car._lock:
                if car.state == CarState.DRIVING and car.current_edge_index < len(car.route_nodes) - 1:
                    from_node = car.route_nodes[car.current_edge_index]
                    to_node = car.route_nodes[car.current_edge_index + 1]
                    
                    # Interpolate position between nodes
                    from_coords = self.graph_manager.get_node_coordinates(from_node)
                    to_coords = self.graph_manager.get_node_coordinates(to_node)
                    
                    lat = from_coords[0] + (to_coords[0] - from_coords[0]) * car.position_on_edge
                    lon = from_coords[1] + (to_coords[1] - from_coords[1]) * car.position_on_edge
                else:
                    # Parked at current node
                    coords = self.graph_manager.get_node_coordinates(car.current_node)
                    lat, lon = coords
                
                positions.append({
                    'car_id': car.car_id,
                    'lat': lat,
                    'lon': lon,
                    'speed': car.speed,
                    'state': car.state.value
                })
        
        return positions
    
    def shutdown(self):
        """Shutdown the simulator."""
        self.stop_continuous_simulation()
        self._executor.shutdown(wait=True)


# =============================================================================
# TEST: Demonstrate parallel car simulation
# =============================================================================
if __name__ == "__main__":
    print("Testing Car Simulator...")
    
    # Create services
    graph_manager = GraphManager()
    routing_service = RoutingService(graph_manager, num_workers=4)
    traffic_service = TrafficService(graph_manager, num_workers=4)
    
    # Create simulator
    simulator = CarSimulator(
        graph_manager=graph_manager,
        routing_service=routing_service,
        traffic_service=traffic_service,
        num_cars=20,
        num_workers=4,
        delta_t=1.0,
        report_interval=5
    )
    
    # Initialize cars
    simulator.initialize_cars()
    
    # Run simulation
    print("\nRunning 50 simulation steps...")
    
    def progress(current, total):
        if current % 10 == 0:
            print(f"  Step {current}/{total}")
    
    results = simulator.run_simulation(num_steps=50, progress_callback=progress)
    
    print("\nSimulation Results:")
    for key, value in results.items():
        print(f"  {key}: {value}")
    
    print(f"\nSimulator stats: {simulator.get_stats()}")
    print(f"Graph stats: {graph_manager.get_stats()}")
    print(f"Routing stats: {routing_service.get_stats()}")
    print(f"Traffic stats: {traffic_service.get_stats()}")
    
    # Cleanup
    simulator.shutdown()
    routing_service.shutdown()
    traffic_service.shutdown()
