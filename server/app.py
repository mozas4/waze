"""
Flask Server - Threaded HTTP API

CONCURRENCY FEATURES:
1. Flask with threaded=True for concurrent HTTP request handling
2. Integration with ThreadPoolExecutor-based services
3. Thread-safe access to shared state
4. Concurrent routing and traffic endpoints

This is the main web server that exposes the API endpoints.
"""

import os
import sys
import time
import uuid
import json
import threading
from flask import Flask, request, jsonify, send_from_directory, Response
from flask_cors import CORS  # For cross-origin requests from frontend

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import SERVER_HOST, SERVER_PORT, DEBUG_MODE
from graph.graph_manager import GraphManager
from server.routing_service import RoutingService, RouteRequest
from server.traffic_service import TrafficService, TrafficReport
from simulation.car_simulator import CarSimulator


# =============================================================================
# FLASK APP INITIALIZATION
# =============================================================================

app = Flask(__name__, 
            static_folder='../frontend',
            static_url_path='/static')

# Enable CORS for all routes (allows frontend to make API calls)
CORS(app)

# Global services (initialized in main)
graph_manager: GraphManager = None
routing_service: RoutingService = None
traffic_service: TrafficService = None
car_simulator: CarSimulator = None

# Server start time
server_start_time = time.time()


def initialize_services():
    """
    Initialize all services.
    
    CONCURRENCY: Each service has its own ThreadPoolExecutor
    for parallel processing.
    """
    global graph_manager, routing_service, traffic_service, car_simulator
    
    print("Initializing services...")
    
    # Create graph manager (with per-edge locks)
    graph_manager = GraphManager()
    print(f"  Graph: {graph_manager.get_stats()['num_nodes']} nodes, "
          f"{graph_manager.get_stats()['num_edges']} edges")
    
    # Create routing service (with ThreadPoolExecutor)
    routing_service = RoutingService(graph_manager)
    print(f"  Routing service: {routing_service.num_workers} workers")
    
    # Create traffic service (with ThreadPoolExecutor)
    traffic_service = TrafficService(graph_manager)
    print(f"  Traffic service: {traffic_service.num_workers} workers")
    
    # Create car simulator (with ThreadPoolExecutor)
    # Import NUM_CARS from config
    from config import NUM_CARS, SIMULATION_WORKERS
    car_simulator = CarSimulator(
        graph_manager=graph_manager,
        routing_service=routing_service,
        traffic_service=traffic_service,
        num_cars=NUM_CARS,  # Use config value (default: 5)
        num_workers=SIMULATION_WORKERS
    )
    car_simulator.initialize_cars()
    print(f"  Car simulator: {car_simulator.num_cars} cars, "
          f"{car_simulator.num_workers} workers")
    
    print("Services initialized!")


# =============================================================================
# API ENDPOINTS
# =============================================================================

@app.route('/')
def index():
    """Serve the main frontend page."""
    return send_from_directory('../frontend', 'index.html')


@app.route('/api/health')
def health():
    """Health check endpoint."""
    return jsonify({
        'status': 'ok',
        'uptime_seconds': time.time() - server_start_time
    })


# =============================================================================
# ROUTING ENDPOINTS (Concurrent via ThreadPoolExecutor)
# =============================================================================

@app.route('/api/route', methods=['POST'])
def get_route():
    """
    Get a route from start to destination.
    
    CONCURRENCY: Request is processed by routing service's
    ThreadPoolExecutor - multiple routes computed in parallel.
    
    Request body:
    {
        "start_node": int,
        "destination_node": int,
        "user_id": int (optional),
        "car_id": int (optional)
    }
    
    Response:
    {
        "success": bool,
        "route_nodes": [int],
        "route_edges": [int],
        "eta": float (seconds),
        "total_distance": float (meters),
        "computation_time_ms": float
    }
    """
    try:
        data = request.get_json()
        
        # Validate required fields
        if 'start_node' not in data or 'destination_node' not in data:
            return jsonify({
                'success': False,
                'error': 'Missing start_node or destination_node'
            }), 400
        
        # Create route request
        route_request = RouteRequest(
            request_id=str(uuid.uuid4()),
            user_id=data.get('user_id', 0),
            car_id=data.get('car_id', 0),
            start_node=int(data['start_node']),
            destination_node=int(data['destination_node']),
            timestamp=time.time()
        )
        
        # Compute route (uses ThreadPoolExecutor internally)
        response = routing_service.compute_route(route_request)
        
        return jsonify({
            'success': response.success,
            'route_nodes': response.route_nodes,
            'route_edges': response.route_edges,
            'eta': response.eta,
            'eta_formatted': format_time(response.eta),
            'total_distance': response.total_distance,
            'total_distance_formatted': format_distance(response.total_distance),
            'computation_time_ms': response.computation_time * 1000,
            'error': response.error_message if not response.success else None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/route/batch', methods=['POST'])
def get_routes_batch():
    """
    Get multiple routes in parallel.
    
    CONCURRENCY: All routes computed simultaneously by
    the routing ThreadPoolExecutor.
    
    Request body:
    {
        "routes": [
            {"start_node": int, "destination_node": int},
            ...
        ]
    }
    """
    try:
        data = request.get_json()
        routes_data = data.get('routes', [])
        
        if not routes_data:
            return jsonify({
                'success': False,
                'error': 'No routes provided'
            }), 400
        
        # Create route requests
        requests = []
        for i, route_data in enumerate(routes_data):
            requests.append(RouteRequest(
                request_id=str(uuid.uuid4()),
                user_id=route_data.get('user_id', i),
                car_id=route_data.get('car_id', i),
                start_node=int(route_data['start_node']),
                destination_node=int(route_data['destination_node']),
                timestamp=time.time()
            ))
        
        # Compute all routes in parallel
        start_time = time.time()
        responses = routing_service.compute_routes_parallel(requests)
        total_time = time.time() - start_time
        
        results = []
        for resp in responses:
            results.append({
                'success': resp.success,
                'route_nodes': resp.route_nodes,
                'eta': resp.eta,
                'total_distance': resp.total_distance,
                'error': resp.error_message if not resp.success else None
            })
        
        return jsonify({
            'success': True,
            'routes': results,
            'total_routes': len(results),
            'successful_routes': sum(1 for r in results if r['success']),
            'total_computation_time_ms': total_time * 1000
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =============================================================================
# TRAFFIC ENDPOINTS (Concurrent via ThreadPoolExecutor)
# =============================================================================

@app.route('/api/traffic/report', methods=['POST'])
def submit_traffic_report():
    """
    Submit a traffic report.
    
    CONCURRENCY: Report is processed by traffic service's
    ThreadPoolExecutor - multiple reports processed in parallel.
    
    Request body:
    {
        "edge_id": int,
        "from_node": int,
        "to_node": int,
        "speed": float,
        "user_id": int (optional),
        "car_id": int (optional)
    }
    """
    try:
        data = request.get_json()
        
        # Validate required fields
        required = ['from_node', 'to_node', 'speed']
        for field in required:
            if field not in data:
                return jsonify({
                    'success': False,
                    'error': f'Missing required field: {field}'
                }), 400
        
        # Create traffic report
        report = TrafficReport(
            report_id=str(uuid.uuid4()),
            user_id=data.get('user_id', 0),
            car_id=data.get('car_id', 0),
            timestamp=time.time(),
            edge_id=data.get('edge_id', 0),
            from_node=int(data['from_node']),
            to_node=int(data['to_node']),
            position_on_edge=data.get('position_on_edge', 0.5),
            speed=float(data['speed'])
        )
        
        # Process report (uses per-edge locks for thread safety)
        result = traffic_service.process_report(report)
        
        return jsonify({
            'success': result.success,
            'old_travel_time': result.old_travel_time,
            'new_travel_time': result.new_travel_time,
            'processing_time_ms': result.processing_time * 1000,
            'error': result.error_message if not result.success else None
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/traffic/batch', methods=['POST'])
def submit_traffic_reports_batch():
    """
    Submit multiple traffic reports in parallel.
    
    CONCURRENCY: All reports processed simultaneously by
    the traffic ThreadPoolExecutor.
    """
    try:
        data = request.get_json()
        reports_data = data.get('reports', [])
        
        if not reports_data:
            return jsonify({
                'success': False,
                'error': 'No reports provided'
            }), 400
        
        # Create traffic reports
        reports = []
        for report_data in reports_data:
            reports.append(TrafficReport(
                report_id=str(uuid.uuid4()),
                user_id=report_data.get('user_id', 0),
                car_id=report_data.get('car_id', 0),
                timestamp=time.time(),
                edge_id=report_data.get('edge_id', 0),
                from_node=int(report_data['from_node']),
                to_node=int(report_data['to_node']),
                position_on_edge=report_data.get('position_on_edge', 0.5),
                speed=float(report_data['speed'])
            ))
        
        # Process all reports in parallel
        start_time = time.time()
        results = traffic_service.process_reports_parallel(reports)
        total_time = time.time() - start_time
        
        return jsonify({
            'success': True,
            'total_reports': len(results),
            'successful_reports': sum(1 for r in results if r.success),
            'total_processing_time_ms': total_time * 1000
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/traffic/status')
def get_traffic_status():
    """Get current traffic status for all edges."""
    try:
        traffic_summary = graph_manager.get_traffic_summary()
        
        return jsonify({
            'success': True,
            'edges': traffic_summary,
            'total_edges': len(traffic_summary)
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =============================================================================
# GRAPH ENDPOINTS
# =============================================================================

@app.route('/api/graph/nodes')
def get_nodes():
    """Get all nodes with coordinates."""
    try:
        nodes = []
        graph = graph_manager.get_graph_for_routing()
        
        for node_id, data in graph.nodes(data=True):
            nodes.append({
                'node_id': node_id,
                'lat': data['lat'],
                'lon': data['lon']
            })
        
        return jsonify({
            'success': True,
            'nodes': nodes,
            'total_nodes': len(nodes)
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/graph/edges')
def get_edges():
    """Get all edges with current travel times."""
    try:
        edges = []
        traffic_summary = graph_manager.get_traffic_summary()
        graph = graph_manager.get_graph_for_routing()
        
        for edge_info in traffic_summary:
            from_node = edge_info['from_node']
            to_node = edge_info['to_node']
            
            from_coords = graph.nodes[from_node]
            to_coords = graph.nodes[to_node]
            
            edges.append({
                'edge_id': edge_info['edge_id'],
                'from_node': from_node,
                'to_node': to_node,
                'from_lat': from_coords['lat'],
                'from_lon': from_coords['lon'],
                'to_lat': to_coords['lat'],
                'to_lon': to_coords['lon'],
                'current_travel_time': edge_info['current_travel_time'],
                'traffic_level': edge_info['traffic_level'],
                'traffic_ratio': edge_info['traffic_ratio']
            })
        
        return jsonify({
            'success': True,
            'edges': edges,
            'total_edges': len(edges)
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =============================================================================
# SIMULATION ENDPOINTS
# =============================================================================

@app.route('/api/simulation/start', methods=['POST'])
def start_simulation():
    """Start the continuous car simulation."""
    try:
        car_simulator.start_continuous_simulation()
        return jsonify({
            'success': True,
            'message': 'Simulation started'
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/simulation/stop', methods=['POST'])
def stop_simulation():
    """Stop the continuous car simulation."""
    try:
        car_simulator.stop_continuous_simulation()
        return jsonify({
            'success': True,
            'message': 'Simulation stopped'
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/simulation/step', methods=['POST'])
def simulation_step():
    """Run a single simulation step."""
    try:
        data = request.get_json() or {}
        num_steps = data.get('steps', 1)
        
        for _ in range(num_steps):
            car_simulator.run_step()
        
        return jsonify({
            'success': True,
            'steps_run': num_steps,
            'stats': car_simulator.get_stats()
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/simulation/cars')
def get_car_positions():
    """Get current positions of all cars."""
    try:
        positions = car_simulator.get_car_positions()
        return jsonify({
            'success': True,
            'cars': positions,
            'total_cars': len(positions)
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/simulation/stats')
def get_simulation_stats():
    """Get simulation statistics."""
    try:
        return jsonify({
            'success': True,
            'simulation': car_simulator.get_stats(),
            'routing': routing_service.get_stats(),
            'traffic': traffic_service.get_stats(),
            'graph': graph_manager.get_stats()
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/simulation/launch_car', methods=['POST'])
def launch_user_car():
    """
    Launch a user car with a specific route.
    
    The car will be placed at the start node and begin driving to destination.
    
    Request body:
    {
        "car_id": int (0-4 for user cars),
        "start_node": int,
        "destination_node": int
    }
    """
    try:
        data = request.get_json()
        
        car_id = int(data.get('car_id', 0))
        start_node = int(data.get('start_node'))
        dest_node = int(data.get('destination_node'))
        
        result = car_simulator.assign_user_car_route(car_id, start_node, dest_node)
        
        return jsonify(result)
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/simulation/reset_car', methods=['POST'])
def reset_user_car():
    """
    Reset a user car to idle state.
    
    Request body:
    {
        "car_id": int (0-4 for user cars)
    }
    """
    try:
        data = request.get_json()
        car_id = int(data.get('car_id', 0))
        
        result = car_simulator.reset_user_car(car_id)
        
        return jsonify(result)
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/graph/refresh', methods=['POST'])
def refresh_graph():
    """
    Regenerate the entire graph (new nodes, edges) and reset all cars.
    
    CONCURRENCY: This is a heavy operation that regenerates everything.
    """
    global graph_manager, routing_service, traffic_service, car_simulator
    
    try:
        # Stop simulation if running
        car_simulator.stop_continuous_simulation()
        
        # Create new graph
        from graph.random_graph import generate_random_graph
        new_graph = generate_random_graph()
        
        # Reinitialize graph manager with new graph
        graph_manager = GraphManager(graph=new_graph)
        
        # Update services with new graph manager
        routing_service.graph_manager = graph_manager
        traffic_service.graph_manager = graph_manager
        car_simulator.refresh_graph(graph_manager)
        
        stats = graph_manager.get_stats()
        
        return jsonify({
            'success': True,
            'message': 'Graph regenerated successfully',
            'nodes': stats['num_nodes'],
            'edges': stats['num_edges']
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def format_time(seconds: float) -> str:
    """Format seconds as human-readable time."""
    if seconds < 60:
        return f"{seconds:.0f} seconds"
    elif seconds < 3600:
        minutes = seconds / 60
        return f"{minutes:.1f} minutes"
    else:
        hours = seconds / 3600
        return f"{hours:.1f} hours"


def format_distance(meters: float) -> str:
    """Format meters as human-readable distance."""
    if meters < 1000:
        return f"{meters:.0f} m"
    else:
        km = meters / 1000
        return f"{km:.1f} km"


# =============================================================================
# MAIN
# =============================================================================

def create_app():
    """Create and configure the Flask app."""
    initialize_services()
    return app


if __name__ == '__main__':
    # Initialize services
    initialize_services()
    
    print(f"\n{'='*60}")
    print(f"Starting Waze Prototype Server")
    print(f"{'='*60}")
    print(f"Host: {SERVER_HOST}")
    print(f"Port: {SERVER_PORT}")
    print(f"Debug: {DEBUG_MODE}")
    print(f"{'='*60}")
    print(f"API Endpoints:")
    print(f"  GET  /api/health              - Health check")
    print(f"  POST /api/route               - Get single route")
    print(f"  POST /api/route/batch         - Get multiple routes (parallel)")
    print(f"  POST /api/traffic/report      - Submit traffic report")
    print(f"  POST /api/traffic/batch       - Submit multiple reports (parallel)")
    print(f"  GET  /api/traffic/status      - Get traffic status")
    print(f"  GET  /api/graph/nodes         - Get all nodes")
    print(f"  GET  /api/graph/edges         - Get all edges")
    print(f"  POST /api/simulation/start    - Start simulation")
    print(f"  POST /api/simulation/stop     - Stop simulation")
    print(f"  GET  /api/simulation/cars     - Get car positions")
    print(f"  GET  /api/simulation/stats    - Get all statistics")
    print(f"{'='*60}\n")
    
    # =================================================================
    # CONCURRENCY: Flask runs with threaded=True for concurrent
    # HTTP request handling. Each request runs in its own thread.
    # =================================================================
    app.run(
        host=SERVER_HOST,
        port=SERVER_PORT,
        debug=DEBUG_MODE,
        threaded=True  # IMPORTANT: Enable concurrent request handling
    )
