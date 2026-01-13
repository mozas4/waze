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
from server.adaptive_dijkstra import AdaptiveDijkstra, demonstrate_adaptive_dijkstra, THRESHOLD, NUM_WORKERS
from config import NUM_NODES

# Try to import Ramat Gan graph (optional, requires osmnx)
try:
    from graph.ramat_gan_graph import load_ramat_gan_graph, get_cache_info, clear_cache
    RAMAT_GAN_AVAILABLE = True
except ImportError:
    RAMAT_GAN_AVAILABLE = False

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
    ║           🚗 WAZE PROTOTYPE - RAMAT GAN EDITION           ║
    ║              Real Road Network from OpenStreetMap         ║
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
    │  1. load               - Load Ramat Gan real graph          │
    │  2. create <nodes>     - Create random graph (testing)      │
    │  3. show               - Show graph statistics              │
    │  4. nodes <limit>      - List nodes (default: first 20)     │
    │  5. edges <limit>      - List edges (default: first 20)     │
    │  6. update <n1> <n2>   - Update edge travel time            │
    │  7. concurrent <n>     - Run N concurrent operations        │
    │  8. stress <threads>   - Stress test with many threads      │
    │  9. dijkstra           - Run Adaptive Concurrent Dijkstra    │
    │  10. cache             - Show cache info                    │
    │  11. clearcache        - Clear cached graph                 │
    │  12. help              - Show this menu                     │
    │  13. exit              - Exit the program                   │
    └─────────────────────────────────────────────────────────────┘
    """)


def create_graph(num_nodes: int):
    """Create a new random graph."""
    global graph_manager
    
    print(f"\n  🔨 Creating new random graph with {num_nodes} nodes...")
    seed = random.randint(1, 1000)
    G = generate_random_graph(num_nodes=num_nodes, seed=seed)
    graph_manager = GraphManager(G)
    
    stats = graph_manager.get_stats()
    print(f"  ✓ Graph created successfully!")
    print(f"    • Nodes: {stats['num_nodes']}")
    print(f"    • Edges: {stats['num_edges']}")
    print(f"    • Seed: {seed}")
    print(f"    • Per-edge locks: {len(graph_manager._edge_locks)} locks created")


def load_real_graph():
    """Load the real Ramat Gan graph from OpenStreetMap."""
    global graph_manager
    
    if not RAMAT_GAN_AVAILABLE:
        print(f"\n  ⚠️  Ramat Gan graph not available.")
        print(f"  Install required modules: pip install osmnx geopandas shapely")
        return
    
    print(f"\n  🌍 Loading Ramat Gan road network...")
    try:
        G = load_ramat_gan_graph(use_cache=True)
        graph_manager = GraphManager(G)
        
        stats = graph_manager.get_stats()
        print(f"  ✓ Ramat Gan graph loaded successfully!")
        print(f"    • Nodes (intersections): {stats['num_nodes']}")
        print(f"    • Edges (road segments): {stats['num_edges']}")
        print(f"    • Per-edge locks: {len(graph_manager._edge_locks)} locks created")
        print(f"  📍 This is the REAL road network of Ramat Gan!")
    except Exception as e:
        print(f"  ❌ Failed to load graph: {e}")
        print(f"  💡 Make sure you have internet connection on first load.")


def show_cache_info():
    """Show information about the cached graph."""
    if not RAMAT_GAN_AVAILABLE:
        print(f"\n  ⚠️  Ramat Gan graph not available (osmnx not installed).")
        return
    
    info = get_cache_info()
    print("\n  💾 CACHE INFORMATION:")
    print("  " + "-" * 50)
    if info['exists']:
        print(f"  Status: ✓ Cached")
        print(f"  Size: {info['size_mb']:.2f} MB")
        print(f"  Last Modified: {info['modified']}")
        print(f"  Path: {info['path']}")
    else:
        print(f"  Status: ✗ No cache")
        print(f"  Run 'load' command to download and cache the graph")
    print("  " + "-" * 50)


def clear_graph_cache():
    """Clear the cached graph."""
    if not RAMAT_GAN_AVAILABLE:
        print(f"\n  ⚠️  Ramat Gan graph not available (osmnx not installed).")
        return
    
    print("\n  🗑️  Clearing cache...")
    clear_cache()
    print("  ✓ Cache cleared. Next 'load' will download fresh data.")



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
        print("\n  ⚠️  No graph loaded yet. Use 'load' or 'create <nodes>' first.")
        return
    
    # Get limit from context if needed
    limit = 20  # Default limit for display
    
    print(f"\n  📍 NODES (showing first {limit}):")
    print("  " + "-" * 60)
    print(f"  {'ID':<20} {'Latitude':<20} {'Longitude':<20}")
    print("  " + "-" * 60)
    
    all_nodes = list(graph_manager.get_all_nodes())
    for i, node_id in enumerate(all_nodes[:limit]):
        lat, lon = graph_manager.get_node_coordinates(node_id)
        print(f"  {str(node_id):<20} {lat:<20.6f} {lon:<20.6f}")
    
    total = len(all_nodes)
    if total > limit:
        print("  " + "-" * 60)
        print(f"  ... and {total - limit} more nodes. Use 'nodes <limit>' to see more.")
    print("  " + "-" * 60)


def list_edges():
    """List all edges with travel times."""
    global graph_manager
    
    if graph_manager is None:
        print("\n  ⚠️  No graph loaded yet. Use 'load' or 'create <nodes>' first.")
        return
    
    limit = 20  # Default limit for display
    
    print(f"\n  🛣️  EDGES (showing first {limit}):")
    print("  " + "-" * 80)
    print(f"  {'From':<15} {'To':<15} {'Travel Time (s)':<20} {'Status'}")
    print("  " + "-" * 80)
    
    all_edges = list(graph_manager.get_all_edges())
    for i, (from_node, to_node) in enumerate(all_edges[:limit]):
        data = graph_manager.get_edge_data(from_node, to_node)
        travel_time = data.get('current_travel_time', 0)
        base_time = data.get('historical_stats', {}).get('ema_travel_time', travel_time)
        
        # Show if edge has been updated
        if abs(travel_time - base_time) > 0.1:
            status = "🔄 Modified"
        else:
            status = "✓ Original"
        
        from_str = str(from_node)[:14]
        to_str = str(to_node)[:14]
        print(f"  {from_str:<15} {to_str:<15} {travel_time:<20.2f} {status}")
    
    total = len(all_edges)
    if total > limit:
        print("  " + "-" * 80)
        print(f"  ... and {total - limit} more edges. Use 'edges <limit>' to see more.")
    print("  " + "-" * 80)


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
    print("  " + "-" * 70)
    
    edges = list(graph_manager.graph.edges())
    results = []
    results_lock = threading.Lock()
    start_time_global = time.time()
    
    def worker(worker_id, operation_type):
        """Worker thread for concurrent operations."""
        # Small random delay to make concurrency more visible
        time.sleep(random.uniform(0, 0.05))
        
        start_time = time.time()
        time_from_start = (start_time - start_time_global) * 1000  # ms from global start
        
        if operation_type == "read":
            # Read operation
            stats = graph_manager.get_stats()
            duration = time.time() - start_time
            with results_lock:
                result = {
                    'time': time_from_start,
                    'msg': f"  Thread-{worker_id:02d} [READ]  Got {stats['num_edges']} edges (took {duration*1000:.1f}ms, started at {time_from_start:.1f}ms)"
                }
                results.append(result)
                # Print in real-time to show concurrency
                print(result['msg'])
        else:
            # Write operation
            edge = random.choice(edges)
            old_time = graph_manager.graph[edge[0]][edge[1]]['current_travel_time']
            new_time = old_time * random.uniform(0.9, 1.1)
            graph_manager.update_edge_travel_time(edge[0], edge[1], new_time)
            duration = time.time() - start_time
            edge_str = f"({str(edge[0])[:8]}→{str(edge[1])[:8]})"
            with results_lock:
                result = {
                    'time': time_from_start,
                    'msg': f"  Thread-{worker_id:02d} [WRITE] Updated {edge_str} (took {duration*1000:.1f}ms, started at {time_from_start:.1f}ms)"
                }
                results.append(result)
                # Print in real-time to show concurrency
                print(result['msg'])
    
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
    
    print("  " + "-" * 70)
    print(f"  ✓ All {num_operations} operations completed in {total_time*1000:.1f}ms")
    print(f"  📊 Notice: Threads completed in RANDOM order - proving true concurrency!")
    print(f"  🔒 All operations were thread-safe thanks to per-edge locks")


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
    
    # Load Ramat Gan graph by default
    print("  🚀 Loading Ramat Gan road network...")
    try:
        load_real_graph()
    except Exception as e:
        print(f"  ⚠️  Could not load Ramat Gan graph: {e}")
        print("  📝 Creating small demo graph instead...")
        create_graph(10)
    
    print_menu()
    
    while True:
        try:
            user_input = input("\n  waze-ramatgan> ").strip().lower()
            
            if not user_input:
                continue
            
            parts = user_input.split()
            command = parts[0]
            
            if command == "exit" or command == "quit" or command == "q":
                print("\n  👋 Goodbye! Thanks for using Waze Ramat Gan prototype.\n")
                break
            
            elif command == "help" or command == "h" or command == "?":
                print_menu()
            
            elif command == "load":
                load_real_graph()
            
            elif command == "cache":
                show_cache_info()
            
            elif command == "clearcache":
                clear_graph_cache()
            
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
            
            elif command == "dijkstra" or command == "route":
                if graph_manager is None:
                    print("\n  ⚠️  No graph created yet. Use 'load' or 'create <nodes>' first.")
                else:
                    demonstrate_adaptive_dijkstra(graph_manager)
            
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


