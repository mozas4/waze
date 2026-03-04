"""
Flask Server - Full Implementation with Routing and Simulation

FEATURES:
- Graph management with Ramat Gan real roads
- Adaptive Dijkstra routing
- Car simulation with traffic
- Real-time traffic updates
"""

import os
import sys
import time
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import SERVER_HOST, SERVER_PORT, DEBUG_MODE
from graph.graph_manager import GraphManager
from server.adaptive_dijkstra import AdaptiveDijkstra
from server.traffic_service import TrafficService
from simulation.car_simulator import CarSimulator

# Global services
app = Flask(__name__, 
            static_folder='../frontend',
            static_url_path='/static')

CORS(app)

graph_manager = None
dijkstra = None
car_simulator = None
traffic_service = None
server_start_time = time.time()


def initialize_services():
    """Initialize all services including routing and simulation."""
    global graph_manager, dijkstra, car_simulator, traffic_service
    
    print("\n[WAZE] Initializing services...")
    
    # Try to load Ramat Gan graph
    try:
        from graph.ramat_gan_graph import load_ramat_gan_graph
        nx_graph = load_ramat_gan_graph()
        print(f"  ✓ Loaded Ramat Gan graph: {nx_graph.number_of_nodes()} nodes, {nx_graph.number_of_edges()} edges")
    except Exception as e:
        print(f"  ⚠ Could not load Ramat Gan graph: {e}")
        print("  → Using random graph instead")
        nx_graph = None
    
    # Create graph manager
    graph_manager = GraphManager(graph=nx_graph)
    stats = graph_manager.get_stats()
    print(f"  ✓ Graph Manager: {stats['num_nodes']} nodes, {stats['num_edges']} edges")
    
    # Create Dijkstra solver
    dijkstra = AdaptiveDijkstra(graph_manager.graph)
    print("  ✓ Adaptive Dijkstra solver ready")
    
    # Create traffic service (background consumer thread)
    traffic_service = TrafficService(graph_manager=graph_manager)
    traffic_service.start()
    print("  ✓ Traffic service started (background consumer)")

    # Create car simulator (wired to traffic service)
    car_simulator = CarSimulator(graph_manager=graph_manager, dijkstra=dijkstra,
                                 traffic_service=traffic_service)
    
    # Set nodes for position calculations
    nodes_dict = {}
    for node_id in graph_manager.graph.nodes():
        node_data = graph_manager.graph.nodes[node_id]
        nodes_dict[str(node_id)] = {
            'lat': node_data.get('lat', node_data.get('y', 0)),
            'lon': node_data.get('lon', node_data.get('x', 0))
        }
    car_simulator.set_nodes(nodes_dict)
    print("  ✓ Car simulator ready")
    
    print("\n[WAZE] All services initialized!\n")


# =============================================================================
# API ENDPOINTS - Week 1
# =============================================================================

@app.route('/')
def index():
    """Serve main page."""
    frontend_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'frontend')
    response = send_from_directory(frontend_dir, 'index.html')
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@app.route('/api/health')
def health():
    """Health check endpoint."""
    return jsonify({
        'status': 'ok',
        'server_uptime_seconds': time.time() - server_start_time,
        'week': 1,
        'components': ['Graph Manager', 'Thread-Safe Locks']
    })


@app.route('/api/graph/nodes')
def get_nodes():
    """Get all graph nodes."""
    try:
        nodes_data = {}
        for node_id in graph_manager.graph.nodes():
            node_data = graph_manager.graph.nodes[node_id]
            nodes_data[node_id] = {
                'id': node_id,
                'lat': node_data.get('lat', 0),
                'lon': node_data.get('lon', 0)
            }
        return jsonify({'nodes': nodes_data})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/graph/edges')
def get_edges():
    """Get all graph edges."""
    try:
        edges_data = []
        for n1, n2, data in graph_manager.graph.edges(data=True):
            edges_data.append({
                'source': n1,
                'target': n2,
                'distance': data.get('distance', 0),
                'travel_time': data.get('travel_time', 0)
            })
        return jsonify({'edges': edges_data})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/traffic/status')
def get_traffic_status():
    """Get traffic summary (Week 1 demonstration of thread-safe reads)."""
    try:
        summary = graph_manager.get_traffic_summary()
        return jsonify(summary)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/graph/stats')
def get_stats():
    """Get graph statistics."""
    try:
        stats = graph_manager.get_stats()
        return jsonify({
            'node_count': stats['num_nodes'],
            'edge_count': stats['num_edges'],
            'backend': 'python',
            'stats': stats,
            'features': [
                'Ramat Gan real road network',
                'Adaptive Dijkstra routing',
                'Car simulation',
                'Dynamic traffic updates'
            ]
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# Placeholder endpoints (to be implemented in Week 2+)
@app.route('/api/route', methods=['POST'])
def get_route():
    """Find shortest route between two nodes."""
    try:
        data = request.get_json()
        source = data.get('source')
        destination = data.get('destination')
        
        if not source or not destination:
            return jsonify({'error': 'Missing source or destination'}), 400
        
        # Convert to int (node IDs)
        try:
            source = int(source)
            destination = int(destination)
        except ValueError:
            return jsonify({'error': 'Invalid node IDs'}), 400
        
        # Check nodes exist
        if source not in graph_manager.graph.nodes():
            return jsonify({'error': f'Source node {source} not found'}), 404
        if destination not in graph_manager.graph.nodes():
            return jsonify({'error': f'Destination node {destination} not found'}), 404
        
        # Find path using Dijkstra
        start_time = time.time()
        result = dijkstra.find_shortest_path(source, destination)
        
        if result[0] is None:
            return jsonify({
                'found': False,
                'message': 'No path found between the selected nodes'
            })
        
        path, total_time, compute_time = result
        
        return jsonify({
            'found': True,
            'path': path,
            'path_length': len(path),
            'total_time': total_time,
            'computation_time_ms': compute_time * 1000,
            'nodes_visited': dijkstra.total_nodes_processed,
            'source': source,
            'destination': destination
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/traffic/report', methods=['POST'])
def report_traffic():
    """Report traffic update for an edge."""
    try:
        data = request.get_json()
        from_node = int(data.get('from_node'))
        to_node = int(data.get('to_node'))
        speed = float(data.get('speed', 30))
        
        new_time = graph_manager.update_edge_travel_time(from_node, to_node, speed)
        
        return jsonify({
            'success': True,
            'edge': f'{from_node} -> {to_node}',
            'new_travel_time': new_time
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# =============================================================================
# SIMULATION ENDPOINTS
# =============================================================================

@app.route('/api/simulation/start', methods=['POST'])
def start_simulation():
    """Start car simulation."""
    try:
        data = request.get_json() or {}
        car_count = data.get('car_count', 20)
        
        # Clear existing cars
        car_simulator.clear_all()
        
        # Spawn cars
        cars = car_simulator.spawn_multiple_cars(car_count)
        
        # Start simulation loop
        car_simulator.start()
        
        return jsonify({
            'success': True,
            'cars_spawned': len(cars),
            'message': f'Started simulation with {len(cars)} cars'
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/simulation/spawn_car', methods=['POST'])
def spawn_single_car():
    """Spawn a single car with specific source and destination."""
    try:
        data = request.get_json() or {}
        source = data.get('source')
        destination = data.get('destination')
        
        if not source or not destination:
            return jsonify({'error': 'Missing source or destination'}), 400
        
        source = int(source)
        destination = int(destination)
        
        # Spawn the car
        car = car_simulator.spawn_car(source=source, destination=destination)
        
        if car:
            # Make sure simulation is running
            if not car_simulator.running:
                car_simulator.start()
            
            return jsonify({
                'success': True,
                'car_id': car.id,
                'path_length': len(car.path),
                'message': f'Car {car.id} spawned from {source} to {destination}'
            })
        else:
            return jsonify({'error': 'Could not spawn car - no path found'}), 400
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/simulation/stop', methods=['POST'])
def stop_simulation():
    """Stop car simulation."""
    try:
        car_simulator.stop()
        car_simulator.clear_all()
        return jsonify({'success': True, 'message': 'Simulation stopped'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/simulation/pause', methods=['POST'])
def pause_simulation():
    """Pause/resume simulation."""
    try:
        data = request.get_json() or {}
        pause = data.get('pause', True)
        
        if pause:
            car_simulator.pause()
        else:
            car_simulator.resume()
        
        return jsonify({'success': True, 'paused': pause})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/simulation/cars')
def get_simulation_cars():
    """Get current car positions."""
    try:
        cars = car_simulator.get_cars()
        traffic = car_simulator.get_traffic()
        stats = car_simulator.get_stats()
        
        return jsonify({
            'cars': cars,
            'traffic': traffic,
            'stats': stats
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# =============================================================================
# TEST GRAPH ENDPOINTS
# =============================================================================

@app.route('/test')
def test_page():
    """Serve test graph page."""
    frontend_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'frontend')
    return send_from_directory(frontend_dir, 'test.html')


@app.route('/api/test/graph')
def get_test_graph():
    """Get test graph nodes and edges."""
    try:
        from graph.test_graph import create_simple_test_graph
        test_graph = create_simple_test_graph()
        
        # Convert to JSON format
        nodes_dict = {}
        for node_id in test_graph.nodes():
            node_data = test_graph.nodes[node_id]
            nodes_dict[str(node_id)] = {
                'lat': node_data.get('lat', node_data.get('y', 0)),
                'lon': node_data.get('lon', node_data.get('x', 0))
            }
        
        return jsonify({
            'nodes': nodes_dict,
            'edge_count': test_graph.number_of_edges()
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/test/start', methods=['POST'])
def start_test_simulation():
    """Start simulation with test graph."""
    try:
        global graph_manager, dijkstra, car_simulator
        
        from graph.test_graph import create_simple_test_graph
        test_graph = create_simple_test_graph()
        
        # Replace current graph with test graph
        from graph.graph_manager import GraphManager
        from server.adaptive_dijkstra import AdaptiveDijkstra
        
        graph_manager = GraphManager(graph=test_graph)
        dijkstra = AdaptiveDijkstra(test_graph)
        
        # Create new car simulator
        from simulation.car_simulator import CarSimulator
        car_simulator = CarSimulator(graph_manager=graph_manager, dijkstra=dijkstra)
        
        # Set nodes for position calculations
        nodes_dict = {}
        for node_id in test_graph.nodes():
            node_data = test_graph.nodes[node_id]
            nodes_dict[str(node_id)] = {
                'lat': node_data.get('lat', node_data.get('y', 0)),
                'lon': node_data.get('lon', node_data.get('x', 0))
            }
        car_simulator.set_nodes(nodes_dict)
        
        # Get scenario parameters
        data = request.get_json() or {}
        car_count = data.get('car_count', 5)
        
        # Clear and start
        car_simulator.clear_all()
        cars = car_simulator.spawn_multiple_cars(car_count)
        car_simulator.start()
        
        return jsonify({
            'success': True,
            'graph_type': 'test',
            'cars_spawned': len(cars),
            'message': f'Started test simulation with {len(cars)} cars'
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/simulation/stats')
def get_simulation_stats():
    """Get simulation statistics."""
    try:
        return jsonify(car_simulator.get_stats())
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/simulation/speed', methods=['POST'])
def set_simulation_speed():
    """Set simulation speed multiplier."""
    try:
        data = request.get_json()
        speed = float(data.get('speed', 10))
        car_simulator.speed_multiplier = max(0.1, min(50, speed))
        return jsonify({
            'success': True, 
            'speed_multiplier': car_simulator.speed_multiplier
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# Error handlers
@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found', 'week': 1}), 404


@app.errorhandler(500)
def server_error(error):
    return jsonify({'error': 'Internal server error'}), 500


if __name__ == '__main__':
    initialize_services()
    print(f"\n🚗 WAZE PROTOTYPE - Ramat Gan")
    print(f"Starting Flask server on http://{SERVER_HOST}:{SERVER_PORT}")
    print(f"Debug mode: {DEBUG_MODE}\n")
    
    app.run(host=SERVER_HOST, port=SERVER_PORT, debug=DEBUG_MODE, threaded=True)
