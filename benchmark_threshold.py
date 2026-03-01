"""
Benchmark different THRESHOLD values to find the optimal one.
"""

import time
import threading
import heapq
from concurrent.futures import ThreadPoolExecutor, as_completed
import networkx as nx
import statistics
import sys
import io

# Fix Windows encoding
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

def create_test_graph(num_nodes: int, avg_degree: int) -> nx.DiGraph:
    """Create a graph with controlled average degree."""
    G = nx.DiGraph()
    for i in range(num_nodes):
        G.add_node(i)
    
    import random
    random.seed(42)
    
    for node in range(num_nodes):
        # Create edges to random nodes
        num_edges = random.randint(avg_degree // 2, avg_degree * 2)
        targets = random.sample(range(num_nodes), min(num_edges, num_nodes - 1))
        for target in targets:
            if target != node:
                G.add_edge(node, target, current_travel_time=random.uniform(1, 100))
    
    return G


def dijkstra_with_threshold(graph, source, target, threshold):
    """Run Dijkstra with a specific threshold value."""
    distances = {node: float('inf') for node in graph.nodes()}
    distances[source] = 0
    predecessors = {node: None for node in graph.nodes()}
    distance_locks = {node: threading.Lock() for node in graph.nodes()}
    pq = [(0, source)]
    visited = set()
    
    sequential_count = 0
    concurrent_count = 0
    
    while pq:
        current_dist, current_node = heapq.heappop(pq)
        
        if current_node in visited:
            continue
        visited.add(current_node)
        
        if current_node == target:
            break
        
        neighbors = list(graph.successors(current_node))
        neighbor_count = len(neighbors)
        
        if neighbor_count < threshold:
            sequential_count += 1
            # Sequential processing
            for neighbor in neighbors:
                if neighbor in visited:
                    continue
                edge_weight = graph[current_node][neighbor].get('current_travel_time', 1.0)
                new_distance = current_dist + edge_weight
                with distance_locks[neighbor]:
                    if new_distance < distances[neighbor]:
                        distances[neighbor] = new_distance
                        predecessors[neighbor] = current_node
                        heapq.heappush(pq, (new_distance, neighbor))
        else:
            concurrent_count += 1
            # Concurrent processing
            def relax_edge(n):
                if n in visited:
                    return n, distances[n], False
                edge_weight = graph[current_node][n].get('current_travel_time', 1.0)
                new_dist = current_dist + edge_weight
                with distance_locks[n]:
                    if new_dist < distances[n]:
                        distances[n] = new_dist
                        predecessors[n] = current_node
                        return n, new_dist, True
                return n, distances[n], False
            
            with ThreadPoolExecutor(max_workers=4) as executor:
                futures = {executor.submit(relax_edge, n): n for n in neighbors}
                for future in as_completed(futures):
                    neighbor, new_distance, updated = future.result()
                    if updated:
                        heapq.heappush(pq, (new_distance, neighbor))
    
    return distances[target], sequential_count, concurrent_count


def benchmark():
    """Benchmark different threshold values."""
    print("\n" + "=" * 70)
    print("  THRESHOLD BENCHMARK - Finding the Optimal Value")
    print("=" * 70)
    
    thresholds_to_test = [10, 20, 30, 40, 50, 60, 80, 100, 150, 200]
    
    # Test configurations
    configs = [
        (100, 10, "Small graph, sparse"),
        (500, 20, "Medium graph, medium density"),
        (1000, 30, "Large graph, dense"),
        (500, 50, "Medium graph, very dense"),
    ]
    
    results = {t: [] for t in thresholds_to_test}
    
    for num_nodes, avg_degree, description in configs:
        print(f"\n{'─' * 70}")
        print(f"  Testing: {description}")
        print(f"  Nodes: {num_nodes}, Avg Degree: {avg_degree}")
        print(f"{'─' * 70}")
        
        # Create graph once for fair comparison
        graph = create_test_graph(num_nodes, avg_degree)
        source, target = 0, num_nodes - 1
        
        print(f"\n  {'Threshold':<12} {'Time (ms)':<12} {'Sequential':<12} {'Concurrent':<12}")
        print(f"  {'-' * 48}")
        
        for threshold in thresholds_to_test:
            times = []
            
            # Run multiple times for accuracy
            for _ in range(5):
                start = time.perf_counter()
                dist, seq, conc = dijkstra_with_threshold(graph, source, target, threshold)
                elapsed = (time.perf_counter() - start) * 1000
                times.append(elapsed)
            
            avg_time = statistics.mean(times)
            results[threshold].append(avg_time)
            
            print(f"  {threshold:<12} {avg_time:<12.3f} {seq:<12} {conc:<12}")
    
    # Summary
    print("\n" + "=" * 70)
    print("  SUMMARY - Average Time Across All Configurations")
    print("=" * 70)
    
    summary = []
    for threshold in thresholds_to_test:
        avg = statistics.mean(results[threshold])
        summary.append((threshold, avg))
    
    summary.sort(key=lambda x: x[1])
    
    print(f"\n  {'Rank':<6} {'Threshold':<12} {'Avg Time (ms)':<15}")
    print(f"  {'-' * 33}")
    
    for i, (threshold, avg_time) in enumerate(summary):
        marker = " <-- BEST" if i == 0 else ""
        print(f"  {i+1:<6} {threshold:<12} {avg_time:<15.3f}{marker}")
    
    best_threshold = summary[0][0]
    print(f"\n  RECOMMENDATION: Use THRESHOLD = {best_threshold}")
    print("=" * 70)
    
    return best_threshold


if __name__ == "__main__":
    best = benchmark()
    print(f"\nOptimal threshold found: {best}")
