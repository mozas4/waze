"""
Random Graph Generator for Waze Prototype

Generates a random road network with:
- Nodes (intersections) with coordinates
- Edges (roads) with length, speed limit, and travel time
"""

import random
import math
import networkx as nx
import sys
import os

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import (
    NUM_NODES, CONNECTIVITY, MIN_EDGE_LENGTH, MAX_EDGE_LENGTH,
    DEFAULT_SPEED_LIMIT, MAP_CENTER_LAT, MAP_CENTER_LON, MAP_SCALE
)


def generate_random_graph(
    num_nodes: int = NUM_NODES,
    connectivity: int = CONNECTIVITY,
    seed: int = None
) -> nx.DiGraph:
    """
    Generate a random directed graph representing a road network.
    
    Args:
        num_nodes: Number of intersections (nodes)
        connectivity: Average number of roads per intersection
        seed: Random seed for reproducibility
    
    Returns:
        NetworkX DiGraph with node coordinates and edge weights
    """
    if seed is not None:
        random.seed(seed)
    
    # Create a connected undirected graph first, then convert to directed
    # Using Watts-Strogatz for small-world properties (like real road networks)
    G_undirected = nx.connected_watts_strogatz_graph(
        n=num_nodes,
        k=connectivity,
        p=0.3,  # Rewiring probability
        seed=seed
    )
    
    # Convert to directed graph (both directions for each road)
    G = nx.DiGraph()
    
    # Generate positions for nodes (for visualization)
    positions = _generate_node_positions(num_nodes, seed)
    
    # Add nodes with coordinates
    for node_id in range(num_nodes):
        lat, lon = positions[node_id]
        G.add_node(node_id, 
                   node_id=node_id,
                   lat=lat, 
                   lon=lon,
                   x=lon,  # For compatibility
                   y=lat)
    
    # Add edges (both directions) with properties
    edge_id = 0
    for u, v in G_undirected.edges():
        # Calculate distance based on coordinates
        distance = _calculate_distance(positions[u], positions[v])
        
        # Scale to reasonable road length
        length = max(MIN_EDGE_LENGTH, min(MAX_EDGE_LENGTH, distance * 50000))
        
        # Random speed limit (30-80 km/h)
        speed_limit = random.choice([30, 40, 50, 60, 70, 80])
        
        # Initial travel time = length / speed (converted to seconds)
        # length in meters, speed in km/h -> time in seconds
        travel_time = (length / 1000) / speed_limit * 3600
        
        # Add edge in both directions (bidirectional roads)
        for from_node, to_node in [(u, v), (v, u)]:
            G.add_edge(from_node, to_node,
                      edge_id=edge_id,
                      from_node=from_node,
                      to_node=to_node,
                      base_length=length,
                      base_speed_limit=speed_limit,
                      current_travel_time=travel_time,
                      historical_stats={
                          'avg_speed': speed_limit,
                          'measurements': 0,
                          'ema_travel_time': travel_time
                      })
            edge_id += 1
    
    return G


def _generate_node_positions(num_nodes: int, seed: int = None) -> dict:
    """
    Generate random positions for nodes on a map.
    Uses a grid-based approach with jitter for more realistic layout.
    
    Returns:
        dict mapping node_id to (lat, lon) tuple
    """
    if seed is not None:
        random.seed(seed)
    
    positions = {}
    
    # Calculate grid size
    grid_size = int(math.ceil(math.sqrt(num_nodes)))
    
    for node_id in range(num_nodes):
        # Base grid position
        row = node_id // grid_size
        col = node_id % grid_size
        
        # Add random jitter
        jitter_lat = (random.random() - 0.5) * 0.5
        jitter_lon = (random.random() - 0.5) * 0.5
        
        # Calculate final position
        lat = MAP_CENTER_LAT + (row - grid_size/2) * MAP_SCALE + jitter_lat * MAP_SCALE
        lon = MAP_CENTER_LON + (col - grid_size/2) * MAP_SCALE + jitter_lon * MAP_SCALE
        
        positions[node_id] = (lat, lon)
    
    return positions


def _calculate_distance(pos1: tuple, pos2: tuple) -> float:
    """
    Calculate Euclidean distance between two positions.
    For simplicity, using Euclidean. Could use Haversine for real geo coords.
    """
    lat1, lon1 = pos1
    lat2, lon2 = pos2
    return math.sqrt((lat2 - lat1) ** 2 + (lon2 - lon1) ** 2)


def graph_to_dict(G: nx.DiGraph) -> dict:
    """
    Convert graph to dictionary format for JSON serialization.
    Useful for API responses and MongoDB storage.
    """
    return {
        'nodes': [
            {
                'node_id': node,
                'lat': data['lat'],
                'lon': data['lon']
            }
            for node, data in G.nodes(data=True)
        ],
        'edges': [
            {
                'edge_id': data['edge_id'],
                'from_node': u,
                'to_node': v,
                'base_length': data['base_length'],
                'base_speed_limit': data['base_speed_limit'],
                'current_travel_time': data['current_travel_time']
            }
            for u, v, data in G.edges(data=True)
        ]
    }


def print_graph_stats(G: nx.DiGraph):
    """Print statistics about the generated graph."""
    print(f"Graph Statistics:")
    print(f"  Nodes: {G.number_of_nodes()}")
    print(f"  Edges: {G.number_of_edges()}")
    print(f"  Avg degree: {sum(dict(G.degree()).values()) / G.number_of_nodes():.2f}")
    print(f"  Is strongly connected: {nx.is_strongly_connected(G)}")
    
    # Edge weight statistics
    travel_times = [data['current_travel_time'] for _, _, data in G.edges(data=True)]
    print(f"  Min travel time: {min(travel_times):.2f} seconds")
    print(f"  Max travel time: {max(travel_times):.2f} seconds")
    print(f"  Avg travel time: {sum(travel_times)/len(travel_times):.2f} seconds")


# Test the graph generator
if __name__ == "__main__":
    print("Generating random road graph...")
    G = generate_random_graph(num_nodes=100, connectivity=4, seed=42)
    print_graph_stats(G)
    
    # Test shortest path
    print("\nTesting Dijkstra shortest path (0 -> 50):")
    try:
        path = nx.dijkstra_path(G, 0, 50, weight='current_travel_time')
        total_time = nx.dijkstra_path_length(G, 0, 50, weight='current_travel_time')
        print(f"  Path: {path}")
        print(f"  Total travel time: {total_time:.2f} seconds ({total_time/60:.2f} minutes)")
    except nx.NetworkXNoPath:
        print("  No path found!")
