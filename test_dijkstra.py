#!/usr/bin/env python3
"""Quick test of Adaptive Concurrent Dijkstra."""

import sys
sys.path.insert(0, '.')

from graph.random_graph import generate_random_graph
from graph.graph_manager import GraphManager
from server.adaptive_dijkstra import AdaptiveDijkstra, demonstrate_adaptive_dijkstra, THRESHOLD

# Create a test graph with high connectivity to force longer paths
# More nodes + high connectivity = many neighbors per node (triggers parallel processing)
print("Creating test graph with 1000 nodes...")
G = generate_random_graph(num_nodes=1000, connectivity=80, seed=42)
graph_manager = GraphManager(G)

print(f"\n✓ Graph created: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")
print(f"Adaptive Dijkstra threshold: {THRESHOLD} neighbors")

# Run the demonstration
print("\n" + "="*70)
demonstrate_adaptive_dijkstra(graph_manager)
print("="*70)
