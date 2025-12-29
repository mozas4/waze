#!/usr/bin/env python3
"""
Waze Prototype - Main Entry Point

This is the main entry point for the application.
Run this file to start the server.

USAGE:
    python main.py

The server will start and be available at:
    http://localhost:5000

CONCURRENCY FEATURES:
- Flask server runs with threaded=True for concurrent HTTP handling
- Routing service uses ThreadPoolExecutor (4 workers)
- Traffic service uses ThreadPoolExecutor (4 workers)
- Car simulator uses ThreadPoolExecutor (10 workers)
- Graph manager uses per-edge locks for thread-safe updates
- MongoDB client uses async write queue with background writer
- ML predictor uses ThreadPoolExecutor for parallel predictions
"""

import os
import sys

# Add project directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from server.app import app, initialize_services
from config import SERVER_HOST, SERVER_PORT, DEBUG_MODE


def main():
    """Main entry point."""
    print("""
    ╔═══════════════════════════════════════════════════════════╗
    ║                                                           ║
    ║           🚗 WAZE PROTOTYPE - Concurrent Navigation       ║
    ║                                                           ║
    ║    A simplified Waze system demonstrating parallel        ║
    ║    and concurrent programming concepts                    ║
    ║                                                           ║
    ╚═══════════════════════════════════════════════════════════╝
    """)
    
    # Initialize all services
    initialize_services()
    
    print(f"""
    ┌─────────────────────────────────────────────────────────────┐
    │ Server Configuration                                        │
    ├─────────────────────────────────────────────────────────────┤
    │ Host: {SERVER_HOST:<51} │
    │ Port: {SERVER_PORT:<51} │
    │ Debug: {str(DEBUG_MODE):<50} │
    └─────────────────────────────────────────────────────────────┘
    
    📍 Open your browser at: http://{SERVER_HOST}:{SERVER_PORT}
    
    🔌 API Endpoints:
       GET  /api/health              Health check
       POST /api/route               Get single route
       POST /api/route/batch         Get multiple routes (parallel)
       POST /api/traffic/report      Submit traffic report
       POST /api/traffic/batch       Submit multiple reports (parallel)
       GET  /api/traffic/status      Get traffic status
       GET  /api/graph/nodes         Get all nodes
       GET  /api/graph/edges         Get all edges  
       POST /api/simulation/start    Start simulation
       POST /api/simulation/stop     Stop simulation
       GET  /api/simulation/cars     Get car positions
       GET  /api/simulation/stats    Get all statistics
    
    ⚡ CONCURRENCY FEATURES:
       - Flask threaded=True (concurrent HTTP)
       - RoutingService: 4 worker threads
       - TrafficService: 4 worker threads  
       - CarSimulator: 10 worker threads
       - GraphManager: Per-edge fine-grained locks
       - MongoDB: Async background writer
       - MLPredictor: Parallel batch prediction
    
    Press Ctrl+C to stop the server.
    """)
    
    # Run the Flask server with concurrent request handling
    app.run(
        host=SERVER_HOST,
        port=SERVER_PORT,
        debug=DEBUG_MODE,
        threaded=True  # CONCURRENCY: Multiple requests handled simultaneously
    )


if __name__ == '__main__':
    main()
