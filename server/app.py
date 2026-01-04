"""
Flask Server - Week 1: Core Graph Infrastructure

WEEK 1 FOCUS:
This is a minimal Flask server that demonstrates the graph infrastructure.
Full routing and traffic services will be added in Week 2+.

CONCURRENCY FEATURES (Week 1):
- Flask with threaded=True for concurrent HTTP requests
- GraphManager with per-edge locks for thread-safe access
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

# Global services
app = Flask(__name__, 
            static_folder='../frontend',
            static_url_path='/static')

CORS(app)

graph_manager = None
server_start_time = time.time()


def initialize_services():
    """Initialize graph manager only (Week 1)."""
    global graph_manager
    
    print("\n[WEEK 1] Initializing services...")
    
    # Create graph manager with per-edge locks
    graph_manager = GraphManager()
    stats = graph_manager.get_stats()
    print(f"  ✓ Graph Manager: {stats['num_nodes']} nodes, "
          f"{stats['num_edges']} edges")
    print("  ✓ Per-edge locks enabled for thread-safe access")
    print("\n[WEEK 1] Services initialized!\n")


# =============================================================================
# API ENDPOINTS - Week 1
# =============================================================================

@app.route('/')
def index():
    """Serve main page."""
    return send_from_directory('frontend', 'index.html')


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
            'stats': stats,
            'week': 1,
            'features': [
                'Random graph generation (Watts-Strogatz)',
                'Per-edge fine-grained locks',
                'Thread-safe concurrent access'
            ]
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# Placeholder endpoints (to be implemented in Week 2+)
@app.route('/api/route', methods=['POST'])
def get_route():
    """Route endpoint - Coming in Week 2"""
    return jsonify({
        'error': 'Not available in Week 1',
        'message': 'Routing service will be implemented in Week 2',
        'status': 'coming_soon'
    }), 501


@app.route('/api/traffic/report', methods=['POST'])
def report_traffic():
    """Traffic report endpoint - Coming in Week 2"""
    return jsonify({
        'error': 'Not available in Week 1',
        'message': 'Traffic service will be implemented in Week 2',
        'status': 'coming_soon'
    }), 501


# Error handlers
@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found', 'week': 1}), 404


@app.errorhandler(500)
def server_error(error):
    return jsonify({'error': 'Internal server error'}), 500


if __name__ == '__main__':
    initialize_services()
    print(f"\n🚗 WAZE PROTOTYPE - WEEK 1")
    print(f"Starting Flask server on {SERVER_HOST}:{SERVER_PORT}")
    print(f"Debug mode: {DEBUG_MODE}\n")
    
    app.run(host=SERVER_HOST, port=SERVER_PORT, debug=DEBUG_MODE, threaded=True)
