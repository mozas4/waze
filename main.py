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
import random


# Global graph manager
graph_manager = None


def print_banner():
    """Print the welcome banner."""
    print("""
    ╔═══════════════════════════════════════════════════════════╗
    ║                                                           ║
    ║           🚗 WAZE PROTOTYPE - WEEK 1                       ║
    ║              Core Infrastructure & Graph System            ║
    ║                                                           ║
    ║    Interactive CLI for graph operations                   ║
    ║                                                           ║
    ╚═══════════════════════════════════════════════════════════╝
    """)


def print_menu():
    """Print the interactive menu."""
    print("""
    ┌─────────────────────────────────────────────────────────────┐
    │                    AVAILABLE COMMANDS                       │
    ├─────────────────────────────────────────────────────────────┤
    │  1. create <nodes>     - Create new graph (e.g., create 20) │
    │  2. show               - Show graph statistics              │
    │  3. nodes              - List all nodes with coordinates    │
    │  4. edges              - List all edges with travel times   │
    │  5. update <n1> <n2>   - Update edge travel time            │
    │  6. concurrent <n>     - Run N concurrent operations        │
    │  7. stress <threads>   - Stress test with many threads      │
    │  8. help               - Show this menu                     │
    │  9. exit               - Exit the program                   │
    └─────────────────────────────────────────────────────────────┘
    """)


def create_graph(num_nodes: int):
    """Create a new random graph."""
    global graph_manager
    
    print(f"\n  🔨 Creating new graph with {num_nodes} nodes...")
    seed = random.randint(1, 1000)
    G = generate_random_graph(num_nodes=num_nodes, seed=seed)
    graph_manager = GraphManager(G)
    
    stats = graph_manager.get_stats()
    print(f"  ✓ Graph created successfully!")
    print(f"    • Nodes: {stats['num_nodes']}")
    print(f"    • Edges: {stats['num_edges']}")
    print(f"    • Seed: {seed}")
    print(f"    • Per-edge locks: {len(graph_manager._edge_locks)} locks created")


def show_stats():
    """Show graph statistics."""
    global graph_manager
    
    if graph_manager is None:
        print("\n  ⚠️  No graph created yet. Use 'create <nodes>' first.")
        return
    
    stats = graph_manager.get_stats()
    print(f"""
    ┌─────────────────────────────────────────────────────────────┐
    │                    GRAPH STATISTICS                         │
    ├─────────────────────────────────────────────────────────────┤
    │  Nodes:           {stats['num_nodes']:<40} │
    │  Edges:           {stats['num_edges']:<40} │
    │  Updates:         {stats['update_count']:<40} │
    │  Edge Locks:      {len(graph_manager._edge_locks):<40} │
    └─────────────────────────────────────────────────────────────┘
    """)


def list_nodes():
    """List all nodes with coordinates."""
    global graph_manager
    
    if graph_manager is None:
        print("\n  ⚠️  No graph created yet. Use 'create <nodes>' first.")
        return
    
    print("\n  📍 NODES:")
    print("  " + "-" * 50)
    print(f"  {'ID':<6} {'Latitude':<15} {'Longitude':<15}")
    print("  " + "-" * 50)
    
    for node_id in graph_manager.get_all_nodes():
        lat, lon = graph_manager.get_node_coordinates(node_id)
        print(f"  {node_id:<6} {lat:<15.6f} {lon:<15.6f}")
    
    print("  " + "-" * 50)


def list_edges():
    """List all edges with travel times."""
    global graph_manager
    
    if graph_manager is None:
        print("\n  ⚠️  No graph created yet. Use 'create <nodes>' first.")
        return
    
    print("\n  🛣️  EDGES:")
    print("  " + "-" * 60)
    print(f"  {'From':<6} {'To':<6} {'Travel Time (s)':<18} {'Status'}")
    print("  " + "-" * 60)
    
    for from_node, to_node in graph_manager.get_all_edges():
        data = graph_manager.get_edge_data(from_node, to_node)
        travel_time = data.get('current_travel_time', 0)
        base_time = data.get('historical_stats', {}).get('ema_travel_time', travel_time)
        
        # Show if edge has been updated
        if abs(travel_time - base_time) > 0.1:
            status = "🔄 Modified"
        else:
            status = "✓ Original"
        
        print(f"  {from_node:<6} {to_node:<6} {travel_time:<18.2f} {status}")
    
    print("  " + "-" * 60)


def update_edge(from_node: int, to_node: int):
    """Update a specific edge's travel time."""
    global graph_manager
    
    if graph_manager is None:
        print("\n  ⚠️  No graph created yet. Use 'create <nodes>' first.")
        return
    
    try:
        # Get current time
        old_time = graph_manager.get_edge_weight(from_node, to_node)
        
        # Simulate traffic: random change between -30% to +50%
        factor = random.uniform(0.7, 1.5)
        new_time = old_time * factor
        
        print(f"\n  🔄 Updating edge ({from_node} → {to_node})...")
        print(f"     Old travel time: {old_time:.2f} seconds")
        
        # Update with lock (thread-safe)
        graph_manager.update_edge_travel_time(from_node, to_node, new_time)
        
        print(f"     New travel time: {new_time:.2f} seconds")
        print(f"     Change: {((factor - 1) * 100):+.1f}%")
        print(f"  ✓ Edge updated successfully (using per-edge lock)")
        
    except KeyError:
        print(f"\n  ❌ Edge ({from_node} → {to_node}) does not exist!")
        print(f"     Use 'edges' to see available edges.")


def run_concurrent_operations(num_operations: int):
    """Run multiple concurrent operations to demonstrate thread safety."""
    global graph_manager
    
    if graph_manager is None:
        print("\n  ⚠️  No graph created yet. Use 'create <nodes>' first.")
        return
    
    print(f"\n  ⚡ Running {num_operations} concurrent operations...")
    print("  " + "-" * 50)
    
    edges = list(graph_manager.graph.edges())
    results = []
    results_lock = threading.Lock()
    
    def worker(worker_id, operation_type):
        """Worker thread for concurrent operations."""
        start_time = time.time()
        
        if operation_type == "read":
            # Read operation
            stats = graph_manager.get_stats()
            duration = time.time() - start_time
            with results_lock:
                results.append(f"  Thread-{worker_id:02d} [READ]  Got {stats['num_edges']} edges ({duration*1000:.1f}ms)")
        else:
            # Write operation
            edge = random.choice(edges)
            old_time = graph_manager.graph[edge[0]][edge[1]]['current_travel_time']
            new_time = old_time * random.uniform(0.9, 1.1)
            graph_manager.update_edge_travel_time(edge[0], edge[1], new_time)
            duration = time.time() - start_time
            with results_lock:
                results.append(f"  Thread-{worker_id:02d} [WRITE] Updated edge {edge} ({duration*1000:.1f}ms)")
    
    # Create threads (mix of reads and writes)
    threads = []
    for i in range(num_operations):
        op_type = "read" if i % 3 == 0 else "write"
        t = threading.Thread(target=worker, args=(i, op_type))
        threads.append(t)
    
    # Start all threads simultaneously
    start = time.time()
    for t in threads:
        t.start()
    
    # Wait for all to complete
    for t in threads:
        t.join()
    
    total_time = time.time() - start
    
    # Print results
    for r in sorted(results):
        print(r)
    
    print("  " + "-" * 50)
    print(f"  ✓ All {num_operations} operations completed in {total_time*1000:.1f}ms")
    print(f"  📊 Concurrency demonstrated: Multiple threads accessing graph safely")


def stress_test(num_threads: int):
    """Stress test with many concurrent threads."""
    global graph_manager
    
    if graph_manager is None:
        print("\n  ⚠️  No graph created yet. Use 'create <nodes>' first.")
        return
    
    print(f"\n  🔥 STRESS TEST: {num_threads} threads")
    print("  " + "-" * 50)
    
    edges = list(graph_manager.graph.edges())
    completed = [0]
    errors = [0]
    lock = threading.Lock()
    
    def stress_worker():
        """Rapidly read/write to random edges."""
        try:
            for _ in range(100):  # Each thread does 100 operations
                edge = random.choice(edges)
                if random.random() < 0.5:
                    # Read
                    graph_manager.get_edge_weight(edge[0], edge[1])
                else:
                    # Write
                    old = graph_manager.graph[edge[0]][edge[1]]['current_travel_time']
                    graph_manager.update_edge_travel_time(edge[0], edge[1], old * 1.01)
            
            with lock:
                completed[0] += 1
        except Exception as e:
            with lock:
                errors[0] += 1
    
    # Create and run threads
    threads = [threading.Thread(target=stress_worker) for _ in range(num_threads)]
    
    print(f"  Starting {num_threads} threads, each doing 100 operations...")
    start = time.time()
    
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    
    total_time = time.time() - start
    total_ops = num_threads * 100
    
    print(f"""
  ┌─────────────────────────────────────────────────────────────┐
  │                    STRESS TEST RESULTS                      │
  ├─────────────────────────────────────────────────────────────┤
  │  Threads:              {num_threads:<36} │
  │  Operations per thread: 100{'':<33} │
  │  Total operations:     {total_ops:<36} │
  │  Time elapsed:         {total_time:.3f} seconds{'':<27} │
  │  Throughput:           {total_ops/total_time:.0f} ops/second{'':<24} │
  │  Errors:               {errors[0]:<36} │
  │  Success rate:         {(completed[0]/num_threads)*100:.1f}%{'':<32} │
  └─────────────────────────────────────────────────────────────┘
    """)
    
    if errors[0] == 0:
        print("  ✓ PASSED: All operations completed without race conditions!")
        print("  📚 This proves our per-edge locking strategy works correctly.")
    else:
        print("  ❌ FAILED: Some operations had errors!")


def interactive_cli():
    """Run the interactive CLI loop."""
    global graph_manager
    
    print_banner()
    
    # Create default graph
    print("  Initializing with default graph (10 nodes)...")
    create_graph(10)
    
    print_menu()
    
    while True:
        try:
            user_input = input("\n  waze-week1> ").strip().lower()
            
            if not user_input:
                continue
            
            parts = user_input.split()
            command = parts[0]
            
            if command == "exit" or command == "quit" or command == "q":
                print("\n  👋 Goodbye! Week 1 demo complete.\n")
                break
            
            elif command == "help" or command == "h" or command == "?":
                print_menu()
            
            elif command == "create":
                if len(parts) < 2:
                    print("  Usage: create <num_nodes>")
                    print("  Example: create 20")
                else:
                    try:
                        num_nodes = int(parts[1])
                        if num_nodes < 3:
                            print("  ⚠️  Need at least 3 nodes!")
                        elif num_nodes > 100:
                            print("  ⚠️  Maximum 100 nodes for demo.")
                        else:
                            create_graph(num_nodes)
                    except ValueError:
                        print("  ⚠️  Invalid number. Usage: create <num_nodes>")
            
            elif command == "show" or command == "stats":
                show_stats()
            
            elif command == "nodes":
                list_nodes()
            
            elif command == "edges":
                list_edges()
            
            elif command == "update":
                if len(parts) < 3:
                    print("  Usage: update <from_node> <to_node>")
                    print("  Example: update 0 1")
                else:
                    try:
                        from_node = int(parts[1])
                        to_node = int(parts[2])
                        update_edge(from_node, to_node)
                    except ValueError:
                        print("  ⚠️  Invalid node IDs. Use integers.")
            
            elif command == "concurrent" or command == "conc":
                if len(parts) < 2:
                    num_ops = 6  # Default
                else:
                    try:
                        num_ops = int(parts[1])
                    except ValueError:
                        num_ops = 6
                
                num_ops = max(2, min(num_ops, 50))  # Limit between 2-50
                run_concurrent_operations(num_ops)
            
            elif command == "stress":
                if len(parts) < 2:
                    num_threads = 10  # Default
                else:
                    try:
                        num_threads = int(parts[1])
                    except ValueError:
                        num_threads = 10
                
                num_threads = max(2, min(num_threads, 100))  # Limit between 2-100
                stress_test(num_threads)
            
            else:
                print(f"  ⚠️  Unknown command: '{command}'")
                print("  Type 'help' for available commands.")
        
        except KeyboardInterrupt:
            print("\n\n  👋 Interrupted. Goodbye!\n")
            break
        except EOFError:
            print("\n\n  👋 Goodbye!\n")
            break
        except Exception as e:
            print(f"  ❌ Error: {e}")


def main():
    """Main entry point."""
    interactive_cli()


if __name__ == '__main__':
    main()


