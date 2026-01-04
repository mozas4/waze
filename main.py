#!/usr/bin/env python3
"""
Waze Prototype - Week 1: Core Infrastructure & Graph System

WEEK 1 DELIVERABLES:
- Random road network generation
- Thread-safe graph manager with per-edge locks
- Basic concurrency patterns

USAGE:
    python main.py

This demonstrates the core graph infrastructure with concurrent access patterns.

CONCURRENCY FEATURES (Week 1):
- Graph manager uses per-edge locks for thread-safe updates
- Supports concurrent graph reads and writes
"""

import os
import sys

# Add project directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from graph.random_graph import generate_random_graph
from graph.graph_manager import GraphManager
from config import NUM_NODES
import threading
import time


def main():
    """Main entry point - Week 1 Graph System Demo."""
    print("""
    ╔═══════════════════════════════════════════════════════════╗
    ║                                                           ║
    ║           🚗 WAZE PROTOTYPE - WEEK 1                       ║
    ║              Core Infrastructure & Graph System            ║
    ║                                                           ║
    ║    Demonstrates graph generation and thread-safe          ║
    ║    concurrent access patterns                             ║
    ║                                                           ║
    ╚═══════════════════════════════════════════════════════════╝
    """)
    
    # Initialize graph system
    print("\n[WEEK 1] Initializing graph system...")
    
    # Generate random graph
    print(f"  → Generating random road network with {NUM_NODES} nodes...")
    G = generate_random_graph(num_nodes=NUM_NODES, seed=42)
    print(f"  ✓ Graph created with {G.number_of_nodes()} nodes and {G.number_of_edges()} edges")
    
    # Initialize graph manager with thread-safe access
    print("\n[WEEK 1] Creating thread-safe graph manager...")
    graph_manager = GraphManager(G)
    print(f"  ✓ Graph manager initialized with per-edge locks")
    
    # Demo: Concurrent graph access
    print("\n[WEEK 1] Testing concurrent graph access...")
    demo_concurrent_access(graph_manager)
    
    
    print(f"""
    ┌─────────────────────────────────────────────────────────────┐
    │ WEEK 1 SUMMARY                                              │
    ├─────────────────────────────────────────────────────────────┤
    │ ✓ Random graph generation (Watts-Strogatz model)           │
    │ ✓ Thread-safe graph manager with per-edge locks            │
    │ ✓ Concurrent graph updates and queries                     │
    └─────────────────────────────────────────────────────────────┘
    
    📚 Concurrency Concepts Demonstrated:
       - Fine-grained locking (per-edge locks)
       - Critical section protection
       - Thread-safe read/write operations
    
    ⏰ Next: Week 2 will add routing and traffic services
    """)
    
    print("✓ Week 1 Core Infrastructure Complete\n")


def demo_concurrent_access(graph_manager):
    """Demonstrate concurrent graph access with locks."""
    def update_edge(edge_id, node1, node2, duration=0.1):
        """Update edge travel time."""
        try:
            # Simulate traffic report: travel time increased by 20%
            current_time = graph_manager.graph[node1][node2]['current_travel_time']
            new_time = current_time * 1.2
            graph_manager.update_edge_travel_time(node1, node2, new_time)
            time.sleep(duration)
            print(f"    Thread {threading.current_thread().name}: Updated edge ({node1}, {node2})")
        except Exception as e:
            print(f"    Error: {e}")
    
    def read_graph(duration=0.1):
        """Read graph safely."""
        try:
            time.sleep(duration)
            stats = graph_manager.get_stats()
            print(f"    Thread {threading.current_thread().name}: Read graph - {stats['num_edges']} edges")
        except Exception as e:
            print(f"    Error: {e}")
    
    # Create threads
    edges = list(graph_manager.graph.edges())[:3]
    threads = []
    
    print("  → Starting 6 concurrent operations (3 updates + 3 reads)...")
    
    for i, (n1, n2) in enumerate(edges):
        t_update = threading.Thread(target=update_edge, args=(i, n1, n2))
        t_read = threading.Thread(target=read_graph)
        threads.extend([t_update, t_read])
    
    # Start all threads
    for t in threads:
        t.start()
    
    # Wait for completion
    for t in threads:
        t.join()
    
    print("  ✓ All concurrent operations completed safely")


if __name__ == '__main__':
    main()

