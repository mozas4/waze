"""
Simple Test Graph Generator for Traffic Algorithm Testing

Creates a linear graph with alternative routes to test congestion handling.
"""

import networkx as nx
import random


def create_simple_test_graph() -> nx.MultiDiGraph:
    """
    Create a simple LINEAR test graph with VISIBLE bypass route.
    
    Structure:
    1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9 → 10 (main straight line)
                4 → 11 → 12 → 8              (bypass above the line)
    
    The bypass goes ABOVE the main line so you can see cars taking it!
    """
    
    G = nx.MultiDiGraph()
    
    # Main route nodes (horizontal line)
    nodes = {}
    for i in range(1, 11):  # nodes 1-10
        nodes[i] = {
            'lat': 32.08,  # Same latitude (horizontal line)
            'lon': 34.80 + (i-1) * 0.01,  # Increasing longitude
            'x': 34.80 + (i-1) * 0.01,
            'y': 32.08,
            'node_id': i
        }
    
    # Bypass nodes ABOVE the main line (visible curve)
    nodes[11] = {  # First bypass node (above node 5)
        'lat': 32.085,  # Higher latitude = above main line
        'lon': 34.84,
        'x': 34.84,
        'y': 32.085,
        'node_id': 11
    }
    nodes[12] = {  # Second bypass node (above node 6-7)
        'lat': 32.088,  # Even higher = peak of bypass curve
        'lon': 34.86,
        'x': 34.86,
        'y': 32.088,
        'node_id': 12
    }
    
    for node_id, attrs in nodes.items():
        G.add_node(node_id, **attrs)
    
    # Add main route edges (straight line)
    main_edges = [
        (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), 
        (6, 7), (7, 8), (8, 9), (9, 10)
    ]
    
    for u, v in main_edges:
        edge_data = {
            'length': 500,  # 500m per segment
            'base_speed_limit': 50,
            'base_length': 500,
            'maxspeed': 50,
            'highway': 'primary',
            'from_node': u,
            'to_node': v,
            'historical_stats': {
                'avg_speed': 50,
                'measurements': 0,
                'ema_travel_time': 36.0
            }
        }
        
        travel_time = (500 / 1000) / 50 * 3600  # 36 seconds
        edge_data['current_travel_time'] = travel_time
        
        G.add_edge(u, v, **edge_data)
    
    # Add BYPASS route: 4 → 11 → 12 → 8 (curved path above main line)
    bypass_edges = [
        (4, 11, 700, 60),   # 4 to bypass node 11
        (11, 12, 800, 60),  # bypass 11 to 12 (top of curve)
        (12, 8, 700, 60),   # bypass 12 back down to 8
    ]
    
    for u, v, length, speed in bypass_edges:
        bypass_data = {
            'length': length,
            'base_speed_limit': speed,
            'base_length': length,
            'maxspeed': speed,
            'highway': 'trunk',
            'from_node': u,
            'to_node': v,
            'historical_stats': {
                'avg_speed': speed,
                'measurements': 0,
                'ema_travel_time': (length / 1000) / speed * 3600
            }
        }
        bypass_data['current_travel_time'] = (length / 1000) / speed * 3600
        G.add_edge(u, v, **bypass_data)
    
    print(f"✓ Created LINEAR test graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")
    print("  Main route: 1→2→3→4→5→6→7→8→9→10")
    print("  Bypass: 4→11→12→8 (curved above main line)")
    return G


def get_test_scenarios():
    """Get pre-defined test scenarios for the simple graph."""
    return [
        {
            'name': 'Normal Flow',
            'description': 'Test normal routing from start to end',
            'source': 1,
            'destination': 10,
            'expected_path': [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
            'car_count': 5
        },
        {
            'name': 'Heavy Traffic Test',
            'description': 'Spawn many cars to create congestion',
            'source': 1,
            'destination': 10,
            'expected_alternatives': [[1, 11, 12, 13, 10], [1, 14, 15, 16, 10]],
            'car_count': 15
        },
        {
            'name': 'Alternative Route Test',
            'description': 'Force cars to use upper alternative',
            'source': 1,
            'destination': 10,
            'car_count': 8
        }
    ]


if __name__ == '__main__':
    # Test the graph creation
    G = create_simple_test_graph()
    
    print("\n📊 Graph Analysis:")
    print(f"Nodes: {list(G.nodes())}")
    print(f"Edges: {list(G.edges())}")
    
    # Test pathfinding
    import sys
    import os
    sys.path.append(os.path.dirname(os.path.dirname(__file__)))
    
    from server.adaptive_dijkstra import AdaptiveDijkstra
    dijkstra = AdaptiveDijkstra(G)
    
    print("\n🛣️ Test Routes:")
    scenarios = get_test_scenarios()
    for scenario in scenarios:
        result = dijkstra.find_shortest_path(scenario['source'], scenario['destination'])
        if result[0]:
            path, time, compute = result
            print(f"  {scenario['name']}: {path} ({time:.1f}s)")