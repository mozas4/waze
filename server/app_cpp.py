"""
Flask Server - Using C++ Backend

This Flask app uses the C++ backend via pybind11 for high-performance
graph operations and routing algorithms.

FEATURES:
- C++ GraphManager with per-edge locks for thread-safe access
- C++ AdaptiveDijkstra with hybrid sequential/parallel processing
- C++ JsonStorage for thread-safe data persistence
- Flask for REST API (thin Python wrapper)

FALLBACK:
If the C++ module is not compiled, falls back to Python implementation.
"""

import os
import sys
import time
import threading
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import SERVER_HOST, SERVER_PORT, DEBUG_MODE

# Try to import C++ backend, fallback to Python if not available
USE_CPP_BACKEND = False
try:
    import waze_cpp
    from waze_cpp import graph, server, storage, config as cpp_config
    USE_CPP_BACKEND = True
    print("[INFO] Using C++ backend (waze_cpp)")
except ImportError as e:
    print(f"[WARNING] C++ backend not available: {e}")
    print("[INFO] Falling back to Python implementation")
    from graph.graph_manager import GraphManager as PyGraphManager

# Import simulation components
from simulation.car_simulator import CarSimulator
from server.adaptive_dijkstra import AdaptiveDijkstra as PyAdaptiveDijkstra
from server.traffic_service import TrafficService
if USE_CPP_BACKEND:
    pass  # Already imported PyGraphManager not needed
else:
    pass  # PyGraphManager already imported above

# Global services
app = Flask(__name__, 
            static_folder='../frontend',
            static_url_path='/static')

CORS(app)

graph_manager = None
dijkstra = None
json_storage = None
car_simulator = None

# =============================================================================
# CONCURRENCY: Single-writer lock for storage.json
# Flask runs threaded – concurrent /save or /regenerate requests must
# not interleave writes to the same file.
# =============================================================================
storage_lock = threading.Lock()
py_graph_manager = None  # Python graph manager for simulation
py_dijkstra = None  # Python Dijkstra for simulation
server_start_time = time.time()
cpp_node_to_osm = {}  # Maps C++ node IDs to OSM/node IDs used by simulator
osm_node_to_cpp = {}  # Maps OSM/node IDs to C++ node IDs

# Import Ramat Gan graph loader
try:
    from graph.ramat_gan_graph import load_ramat_gan_graph
    HAS_RAMAT_GAN = True
except ImportError:
    HAS_RAMAT_GAN = False
    print("[WARNING] Could not import ramat_gan_graph module")


def load_ramat_gan_to_cpp(graph_manager):
    """Load Ramat Gan OSM graph into C++ GraphManager."""
    print("  📍 Loading Ramat Gan road network...")
    
    try:
        # Load the NetworkX graph from OSM
        nx_graph = load_ramat_gan_graph(use_cache=True)
        
        # Map OSM node IDs to sequential integers for C++
        node_mapping = {}
        reverse_mapping = {}
        
        # Add nodes to C++ graph
        for idx, (osm_node_id, data) in enumerate(nx_graph.nodes(data=True)):
            node_mapping[osm_node_id] = idx
            reverse_mapping[idx] = osm_node_id
            
            lat = data.get('y', data.get('lat', 0))
            lon = data.get('x', data.get('lon', 0))
            name = data.get('name', f"Node {osm_node_id}")
            
            # Create NodeData object for C++
            node_data = graph.NodeData()
            node_data.x = lon  # longitude
            node_data.y = lat  # latitude
            node_data.name = str(name)
            
            # Add node with NodeData
            graph_manager.add_node(idx, node_data)
        
        # Add edges to C++ graph
        edges_added = 0
        for osm_u, osm_v, data in nx_graph.edges(data=True):
            u = node_mapping.get(osm_u)
            v = node_mapping.get(osm_v)
            
            if u is not None and v is not None:
                length = data.get('length', data.get('base_length', 100))
                travel_time = data.get('current_travel_time', length / 10)  # meters / (km/h * 0.1)
                road_name = data.get('name', '')
                if isinstance(road_name, list):
                    road_name = road_name[0] if road_name else ''
                
                # Create EdgeData object for C++
                edge_data = graph.EdgeData()
                edge_data.base_time = travel_time
                edge_data.current_time = travel_time
                edge_data.length = length
                edge_data.road_name = str(road_name)
                
                # Add edge with EdgeData
                graph_manager.add_edge(u, v, edge_data)
                edges_added += 1
        
        print(f"  ✓ Loaded Ramat Gan: {graph_manager.node_count()} nodes, "
              f"{graph_manager.edge_count()} edges")
        
        return node_mapping, reverse_mapping
        
    except Exception as e:
        print(f"  ❌ Error loading Ramat Gan graph: {e}")
        import traceback
        traceback.print_exc()
        return None, None


def initialize_services():
    """Initialize services using C++ backend or Python fallback."""
    global graph_manager, dijkstra, json_storage
    
    print("\n" + "=" * 50)
    if USE_CPP_BACKEND:
        print("  Initializing C++ Backend Services")
    else:
        print("  Initializing Python Backend Services")
    print("=" * 50)
    
    if USE_CPP_BACKEND:
        # Initialize C++ components
        
        # 1. JSON Storage
        storage_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 
                                    "data", "storage.json")
        json_storage = storage.JsonStorage(storage_path, 30)
        print(f"  ✓ JsonStorage: {storage_path}")
        
        # 2. Graph Manager
        graph_manager = graph.GraphManager()
        
        # Try to load Ramat Gan graph first
        if HAS_RAMAT_GAN:
            node_mapping, reverse_mapping = load_ramat_gan_to_cpp(graph_manager)
            if node_mapping is None:
                print("  ! Failed to load Ramat Gan, falling back to random graph")
                graph.RandomGraph.generate_watts_strogatz(graph_manager, 100, 4, 0.3, 42)
            else:
                global osm_node_to_cpp, cpp_node_to_osm
                osm_node_to_cpp = node_mapping
                cpp_node_to_osm = reverse_mapping
        else:
            # Generate random graph as fallback
            graph.RandomGraph.generate_watts_strogatz(graph_manager, 100, 4, 0.3, 42)
            print(f"  ✓ Generated random graph: {graph_manager.node_count()} nodes, "
                  f"{graph_manager.edge_count()} edges")
        
        # 3. Adaptive Dijkstra
        dijkstra = server.AdaptiveDijkstra(graph_manager, cpp_config.DIJKSTRA_THREAD_POOL_SIZE)
        print(f"  ✓ AdaptiveDijkstra: {cpp_config.DIJKSTRA_THREAD_POOL_SIZE} threads")
        print(f"    Parallel threshold: {cpp_config.PARALLEL_THRESHOLD} neighbors")
        
    else:
        # Python fallback
        graph_manager = PyGraphManager()
        stats = graph_manager.get_stats()
        print(f"  ✓ Python GraphManager: {stats['num_nodes']} nodes, "
              f"{stats['num_edges']} edges")
    
    # Initialize car simulator (uses Python graph for simulation)
    _init_car_simulator()
    
    print("\n  ✓ Services initialized!")
    print("=" * 50 + "\n")


traffic_service = None  # module-level so it can be accessed if needed

def _init_car_simulator():
    """Initialize car simulator with a Python-side graph for simulation."""
    global car_simulator, py_graph_manager, py_dijkstra, traffic_service
    
    try:
        if HAS_RAMAT_GAN:
            nx_graph = load_ramat_gan_graph(use_cache=True)
        else:
            nx_graph = None
        
        from graph.graph_manager import GraphManager as _PyGM
        py_graph_manager = _PyGM(graph=nx_graph)
        py_dijkstra = PyAdaptiveDijkstra(py_graph_manager.graph)
        
        # Create and start traffic service (background consumer thread)
        traffic_service = TrafficService(graph_manager=py_graph_manager)
        traffic_service.start()
        print("  ✓ Traffic service started (background consumer)")
        
        car_simulator = CarSimulator(graph_manager=py_graph_manager, dijkstra=py_dijkstra,
                                     traffic_service=traffic_service)
        
        # Set nodes for position calculations
        nodes_dict = {}
        for node_id in py_graph_manager.graph.nodes():
            node_data = py_graph_manager.graph.nodes[node_id]
            nodes_dict[str(node_id)] = {
                'lat': node_data.get('lat', node_data.get('y', 0)),
                'lon': node_data.get('lon', node_data.get('x', 0))
            }
        car_simulator.set_nodes(nodes_dict)
        print("  ✓ Car simulator ready")
    except Exception as e:
        print(f"  ⚠ Car simulator init failed: {e}")
        import traceback
        traceback.print_exc()
        car_simulator = None


def _convert_cpp_id_to_sim(node_id: int) -> int:
    """Translate C++ node ID to simulator/node ID space."""
    if node_id is None:
        return None
    if not cpp_node_to_osm:
        return node_id
    return cpp_node_to_osm.get(node_id, node_id)


# =============================================================================
# API ENDPOINTS
# =============================================================================

# Get the correct path to the frontend folder
FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'frontend')

@app.route('/')
def index():
    """Serve main page."""
    response = send_from_directory(FRONTEND_DIR, 'index.html')
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@app.route('/api/health')
def health():
    """Health check endpoint."""
    return jsonify({
        'status': 'ok',
        'backend': 'cpp' if USE_CPP_BACKEND else 'python',
        'server_uptime_seconds': time.time() - server_start_time,
        'cpp_version': waze_cpp.__version__ if USE_CPP_BACKEND else None,
        'components': ['GraphManager', 'AdaptiveDijkstra', 'JsonStorage'] if USE_CPP_BACKEND 
                      else ['Python GraphManager']
    })


@app.route('/api/graph/nodes')
def get_nodes():
    """Get all graph nodes."""
    try:
        if USE_CPP_BACKEND:
            nodes_data = {}
            for node_id in graph_manager.get_nodes():
                node = graph_manager.get_node(node_id)
                if node:
                    nodes_data[str(node_id)] = {
                        'id': node_id,
                        'lat': node.y,  # y = latitude
                        'lon': node.x,  # x = longitude
                        'x': node.x,
                        'y': node.y,
                        'name': node.name
                    }
            return jsonify({'nodes': nodes_data, 'count': len(nodes_data)})
        else:
            # Python fallback
            nodes_data = {}
            for node_id in graph_manager.graph.nodes():
                node_data = graph_manager.graph.nodes[node_id]
                nodes_data[str(node_id)] = {
                    'id': node_id,
                    'lat': node_data.get('lat', node_data.get('y', 0)),
                    'lon': node_data.get('lon', node_data.get('x', 0))
                }
            return jsonify({'nodes': nodes_data, 'count': len(nodes_data)})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/graph/edges')
def get_edges():
    """Get all graph edges."""
    try:
        if USE_CPP_BACKEND:
            edges_data = []
            seen_edges = set()
            for node_id in graph_manager.get_nodes():
                neighbors = graph_manager.get_neighbors(node_id)
                for neighbor_id, edge in neighbors:
                    # Deduplicate: for display we show each physical road once
                    edge_pair = (min(node_id, neighbor_id), max(node_id, neighbor_id))
                    if edge_pair in seen_edges:
                        continue
                    seen_edges.add(edge_pair)
                    edges_data.append({
                        'source': str(node_id),
                        'target': str(neighbor_id),
                            'base_time': edge.base_time,
                            'current_time': edge.current_time,
                            'traffic_multiplier': edge.traffic_multiplier,
                            'length': edge.length,
                            'distance': edge.length,  # Alias for frontend
                            'travel_time': edge.current_time,  # Alias for frontend
                            'road_name': edge.road_name
                        })
            return jsonify({'edges': edges_data, 'count': len(edges_data)})
        else:
            # Python fallback
            edges_data = []
            for n1, n2, data in graph_manager.graph.edges(data=True):
                edges_data.append({
                    'source': str(n1),
                    'target': str(n2),
                    'distance': data.get('length', data.get('distance', 0)),
                    'travel_time': data.get('current_travel_time', data.get('travel_time', 0))
                })
            return jsonify({'edges': edges_data, 'count': len(edges_data)})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/graph/stats')
def get_stats():
    """Get graph statistics."""
    try:
        if USE_CPP_BACKEND:
            return jsonify({
                'backend': 'cpp',
                'node_count': graph_manager.node_count(),
                'edge_count': graph_manager.edge_count(),
                'cpp_version': waze_cpp.__version__,
                'features': [
                    'C++ Boost.Graph-like adjacency list',
                    'Per-edge fine-grained locks',
                    'std::shared_mutex for read/write',
                    'Adaptive Dijkstra with thread pool',
                    'JSON storage with atomic writes'
                ]
            })
        else:
            stats = graph_manager.get_stats()
            return jsonify({
                'backend': 'python',
                'stats': stats,
                'features': ['Python NetworkX graph']
            })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/route', methods=['POST'])
def get_route():
    """Find route between two nodes."""
    if not USE_CPP_BACKEND:
        return jsonify({
            'error': 'Routing requires C++ backend',
            'message': 'Please compile the C++ backend with: cmake .. && make'
        }), 501
    
    try:
        data = request.get_json()
        source = int(data.get('source', 0))
        destination = int(data.get('destination', 0))
        
        result = dijkstra.find_path(source, destination)
        
        if result.found:
            # Convert path node IDs to strings for frontend compatibility
            path_strs = [str(node_id) for node_id in result.path]
            return jsonify({
                'found': True,
                'path': path_strs,
                'total_time': result.total_time,
                'path_length': len(result.path),
                'nodes_visited': result.nodes_visited,
                'computation_time_ms': result.computation_time_ms
            })
        else:
            return jsonify({
                'found': False,
                'message': f'No path found from {source} to {destination}'
            })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/api/route/multi', methods=['POST'])
def get_multi_routes():
    """Find routes from one source to multiple destinations."""
    if not USE_CPP_BACKEND:
        return jsonify({
            'error': 'Routing requires C++ backend'
        }), 501
    
    try:
        data = request.get_json()
        source = int(data.get('source', 0))
        destinations = [int(d) for d in data.get('destinations', [])]
        
        results = dijkstra.find_paths(source, destinations)
        
        routes = []
        for i, result in enumerate(results):
            routes.append({
                'destination': destinations[i],
                'found': result.found,
                'path': result.path if result.found else [],
                'total_time': result.total_time if result.found else None,
                'path_length': len(result.path) if result.found else 0
            })
        
        return jsonify({
            'source': source,
            'routes': routes,
            'computation_time_ms': results[0].computation_time_ms if results else 0
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/traffic/update', methods=['POST'])
def update_traffic():
    """Update traffic on an edge."""
    if not USE_CPP_BACKEND:
        return jsonify({'error': 'Traffic update requires C++ backend'}), 501
    
    try:
        data = request.get_json()
        from_node = int(data.get('from'))
        to_node = int(data.get('to'))
        observed_time = float(data.get('observed_time'))
        
        success = graph_manager.update_traffic(from_node, to_node, observed_time)
        
        if success:
            edge = graph_manager.get_edge(from_node, to_node)
            return jsonify({
                'success': True,
                'edge': {
                    'from': from_node,
                    'to': to_node,
                    'current_time': edge.current_time,
                    'traffic_multiplier': edge.traffic_multiplier
                }
            })
        else:
            return jsonify({'success': False, 'message': 'Edge not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/traffic/batch', methods=['POST'])
def batch_update_traffic():
    """Update traffic on multiple edges."""
    if not USE_CPP_BACKEND:
        return jsonify({'error': 'Traffic update requires C++ backend'}), 501
    
    try:
        data = request.get_json()
        updates = [(u['from'], u['to'], u['observed_time']) for u in data.get('updates', [])]
        
        graph_manager.batch_update_traffic(updates)
        
        return jsonify({
            'success': True,
            'updated_count': len(updates)
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/traffic/reset', methods=['POST'])
def reset_traffic():
    """Reset all edges to base traffic."""
    if not USE_CPP_BACKEND:
        return jsonify({'error': 'Traffic reset requires C++ backend'}), 501
    
    try:
        graph_manager.reset_traffic()
        return jsonify({'success': True, 'message': 'Traffic reset to base values'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/graph/regenerate', methods=['POST'])
def regenerate_graph():
    """Regenerate the graph with new parameters."""
    if not USE_CPP_BACKEND:
        return jsonify({'error': 'Graph regeneration requires C++ backend'}), 501
    
    try:
        data = request.get_json() or {}
        num_nodes = int(data.get('num_nodes', 100))
        k = int(data.get('k', 4))
        beta = float(data.get('beta', 0.3))
        seed = int(data.get('seed', 0))
        graph_type = data.get('type', 'watts_strogatz')
        
        global dijkstra
        
        if graph_type == 'grid':
            width = int(data.get('width', 10))
            height = int(data.get('height', 10))
            diagonal = data.get('diagonal', False)
            graph.RandomGraph.generate_grid(graph_manager, width, height, diagonal, seed)
        else:
            graph.RandomGraph.generate_watts_strogatz(graph_manager, num_nodes, k, beta, seed)
        
        # Recreate Dijkstra with new graph
        dijkstra = server.AdaptiveDijkstra(graph_manager, cpp_config.DIJKSTRA_THREAD_POOL_SIZE)
        
        # Save to storage (single-writer lock)
        with storage_lock:
            json_storage.set_string("graph/data", graph_manager.to_json())
            json_storage.flush()
        
        return jsonify({
            'success': True,
            'node_count': graph_manager.node_count(),
            'edge_count': graph_manager.edge_count(),
            'type': graph_type
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/graph/save', methods=['POST'])
def save_graph():
    """Save current graph to storage."""
    if not USE_CPP_BACKEND:
        return jsonify({'error': 'Graph save requires C++ backend'}), 501
    
    try:
        with storage_lock:
            json_storage.set_string("graph/data", graph_manager.to_json())
            json_storage.flush()
        return jsonify({'success': True, 'message': 'Graph saved'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/storage/get/<path:key>')
def storage_get(key):
    """Get a value from storage."""
    if not USE_CPP_BACKEND:
        return jsonify({'error': 'Storage requires C++ backend'}), 501
    
    try:
        value = json_storage.get_string(key, "")
        return jsonify({'key': key, 'value': value, 'exists': json_storage.exists(key)})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/storage/set', methods=['POST'])
def storage_set():
    """Set a value in storage."""
    if not USE_CPP_BACKEND:
        return jsonify({'error': 'Storage requires C++ backend'}), 501
    
    try:
        data = request.get_json()
        key = data.get('key')
        value = data.get('value')
        
        with storage_lock:
            json_storage.set_string(key, str(value))
        return jsonify({'success': True, 'key': key})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# =============================================================================
# SIMULATION ENDPOINTS
# =============================================================================

@app.route('/api/simulation/start', methods=['POST'])
def start_simulation():
    """Start car simulation."""
    if not car_simulator:
        return jsonify({'error': 'Car simulator not available'}), 501
    try:
        data = request.get_json() or {}
        car_count = data.get('car_count', 20)
        
        car_simulator.clear_all()
        cars = car_simulator.spawn_multiple_cars(car_count)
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
    if not car_simulator:
        return jsonify({'error': 'Car simulator not available'}), 501
    try:
        data = request.get_json() or {}
        source = data.get('source')
        destination = data.get('destination')
        frontend_path = data.get('path')  # Pre-computed path from /api/route (C++ IDs)
        
        if not source or not destination:
            return jsonify({'error': 'Missing source or destination'}), 400
        
        source_cpp = int(source)
        destination_cpp = int(destination)
        source_osm = _convert_cpp_id_to_sim(source_cpp)
        destination_osm = _convert_cpp_id_to_sim(destination_cpp)
        
        # If frontend sent the pre-computed path, convert it to OSM IDs
        # so the car follows the exact same route the user saw
        osm_path = None
        if frontend_path and cpp_node_to_osm:
            osm_path = []
            for cpp_id_str in frontend_path:
                cpp_id = int(cpp_id_str)
                osm_id = cpp_node_to_osm.get(cpp_id)
                if osm_id is not None:
                    osm_path.append(osm_id)
                else:
                    osm_path = None  # Invalid path, fall back to recalc
                    break
        
        car = car_simulator.spawn_car(
            source=source_osm,
            destination=destination_osm,
            path=osm_path
        )
        
        if car:
            if not car_simulator.running:
                car_simulator.start()
            
            return jsonify({
                'success': True,
                'car_id': car.id,
                'path_length': len(car.path),
                'message': f'Car {car.id} spawned from {source_cpp} to {destination_cpp}'
            })
        else:
            return jsonify({'error': 'Could not spawn car - no path found'}), 400
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/simulation/stop', methods=['POST'])
def stop_simulation():
    """Stop car simulation."""
    if not car_simulator:
        return jsonify({'error': 'Car simulator not available'}), 501
    try:
        car_simulator.stop()
        car_simulator.clear_all()
        return jsonify({'success': True, 'message': 'Simulation stopped'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/simulation/pause', methods=['POST'])
def pause_simulation():
    """Pause/resume simulation."""
    if not car_simulator:
        return jsonify({'error': 'Car simulator not available'}), 501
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
    if not car_simulator:
        return jsonify({'cars': [], 'traffic': {}, 'stats': {}})
    try:
        cars = car_simulator.get_cars()
        traffic = car_simulator.get_traffic()
        stats = car_simulator.get_stats()
        
        # Convert traffic keys from OSM node IDs to C++ node IDs
        # so the frontend can match them with edge keys (which use C++ IDs)
        if osm_node_to_cpp and traffic:
            converted_traffic = {}
            for key, value in traffic.items():
                parts = key.split('-')
                if len(parts) == 2:
                    try:
                        osm_from = int(parts[0])
                        osm_to = int(parts[1])
                        cpp_from = osm_node_to_cpp.get(osm_from)
                        cpp_to = osm_node_to_cpp.get(osm_to)
                        if cpp_from is not None and cpp_to is not None:
                            converted_traffic[f"{cpp_from}-{cpp_to}"] = value
                    except (ValueError, KeyError):
                        pass
            traffic = converted_traffic
        
        return jsonify({
            'cars': cars,
            'traffic': traffic,
            'stats': stats
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/simulation/stats')
def get_simulation_stats():
    """Get simulation statistics."""
    if not car_simulator:
        return jsonify({})
    try:
        return jsonify(car_simulator.get_stats())
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/simulation/speed', methods=['POST'])
def set_simulation_speed():
    """Set simulation speed multiplier."""
    if not car_simulator:
        return jsonify({'error': 'Car simulator not available'}), 501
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
    return jsonify({'error': 'Endpoint not found'}), 404


@app.errorhandler(500)
def server_error(error):
    return jsonify({'error': 'Internal server error'}), 500


if __name__ == '__main__':
    initialize_services()
    
    print(f"\n🚗 WAZE PROTOTYPE SERVER")
    print(f"   Backend: {'C++' if USE_CPP_BACKEND else 'Python (fallback)'}")
    print(f"   Host: {SERVER_HOST}:{SERVER_PORT}")
    print(f"   Debug: {DEBUG_MODE}\n")
    
    app.run(host=SERVER_HOST, port=SERVER_PORT, debug=DEBUG_MODE, threaded=True)
