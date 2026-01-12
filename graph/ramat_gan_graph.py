"""
Ramat Gan Real Graph Loader for Waze Prototype

Downloads and caches the real road network of Ramat Gan using OpenStreetMap data.
Uses osmnx library to fetch and process the data.
"""

import os
import pickle
import networkx as nx
import osmnx as ox


# Cache file path
CACHE_DIR = os.path.join(os.path.dirname(__file__), 'cache')
CACHE_FILE = os.path.join(CACHE_DIR, 'ramat_gan_graph.gpickle')


def load_ramat_gan_graph(use_cache: bool = True, network_type: str = 'drive') -> nx.MultiDiGraph:
    """
    Load the road network of Ramat Gan.
    
    Args:
        use_cache: If True, load from cache if available. Otherwise, download fresh.
        network_type: Type of network ('drive', 'walk', 'bike', 'all')
    
    Returns:
        NetworkX MultiDiGraph representing Ramat Gan's road network
    """
    # Create cache directory if it doesn't exist
    os.makedirs(CACHE_DIR, exist_ok=True)
    
    # Try to load from cache
    if use_cache and os.path.exists(CACHE_FILE):
        print("  📂 Loading Ramat Gan graph from cache...")
        try:
            with open(CACHE_FILE, 'rb') as f:
                G = pickle.load(f)
            print(f"  ✓ Loaded graph with {G.number_of_nodes()} nodes and {G.number_of_edges()} edges")
            return G
        except Exception as e:
            print(f"  ⚠️  Failed to load cache: {e}")
            print("  🌐 Downloading fresh data...")
    
    # Download from OpenStreetMap
    print("  🌐 Downloading Ramat Gan road network from OpenStreetMap...")
    print("  ⏳ This may take 1-2 minutes on first run...")
    
    try:
        # Try using bounding box coordinates (more reliable than place name)
        # Ramat Gan coordinates: approximately 32.07°N, 34.82°E
        # Using a smaller area for faster download
        north, south = 32.095, 32.050
        east, west = 34.850, 34.800
        
        print(f"  📍 Downloading area: {south:.3f}°S to {north:.3f}°N, {west:.3f}°W to {east:.3f}°E")
        
        G = ox.graph_from_bbox(
            north=north,
            south=south,
            east=east,
            west=west,
            network_type=network_type,
            simplify=True
        )
        
        print(f"  ✓ Downloaded graph with {G.number_of_nodes()} nodes and {G.number_of_edges()} edges")
        
        # Process the graph to add required attributes
        G = _process_graph(G)
        
        # Save to cache
        print("  💾 Saving to cache for future use...")
        with open(CACHE_FILE, 'wb') as f:
            pickle.dump(G, f, pickle.HIGHEST_PROTOCOL)
        print("  ✓ Graph cached successfully")
        
        return G
        
    except Exception as e:
        print(f"  ❌ Error downloading graph: {e}")
        print("  ℹ️  This could be due to:")
        print("      - No internet connection")
        print("      - OpenStreetMap server temporarily unavailable")
        print("      - SSL certificate issues")
        print(f"\n  Error details: {str(e)[:200]}")
        raise


def _process_graph(G: nx.MultiDiGraph) -> nx.MultiDiGraph:
    """
    Process the OSM graph to add required attributes for our application.
    
    Adds:
    - current_travel_time for each edge
    - historical_stats for each edge
    - Ensures all nodes have lat/lon coordinates
    """
    print("  🔧 Processing graph data...")
    
    # Process edges
    for u, v, key, data in G.edges(keys=True, data=True):
        # Get edge length (in meters)
        length = data.get('length', 100)
        
        # Get speed limit or estimate from road type
        maxspeed = data.get('maxspeed', None)
        if maxspeed:
            if isinstance(maxspeed, list):
                maxspeed = maxspeed[0]
            try:
                speed_limit = float(str(maxspeed).split()[0])  # Handle "50 km/h" format
            except:
                speed_limit = _estimate_speed_from_road_type(data.get('highway', 'residential'))
        else:
            speed_limit = _estimate_speed_from_road_type(data.get('highway', 'residential'))
        
        # Calculate travel time in seconds
        # length in meters, speed in km/h -> time in seconds
        travel_time = (length / 1000) / speed_limit * 3600
        
        # Add our custom attributes
        data['base_length'] = length
        data['base_speed_limit'] = speed_limit
        data['current_travel_time'] = travel_time
        data['historical_stats'] = {
            'avg_speed': speed_limit,
            'measurements': 0,
            'ema_travel_time': travel_time
        }
        data['from_node'] = u
        data['to_node'] = v
    
    # Ensure all nodes have required attributes
    for node_id, data in G.nodes(data=True):
        if 'y' not in data or 'x' not in data:
            # If missing coordinates, use the node_id as a fallback
            data['y'] = data.get('lat', 0)
            data['x'] = data.get('lon', 0)
        data['lat'] = data['y']
        data['lon'] = data['x']
        data['node_id'] = node_id
    
    print("  ✓ Graph processing complete")
    return G


def _estimate_speed_from_road_type(highway_type: str) -> float:
    """
    Estimate speed limit based on road type.
    
    Returns speed in km/h.
    """
    speed_map = {
        'motorway': 110,
        'motorway_link': 80,
        'trunk': 90,
        'trunk_link': 70,
        'primary': 70,
        'primary_link': 60,
        'secondary': 60,
        'secondary_link': 50,
        'tertiary': 50,
        'tertiary_link': 40,
        'residential': 40,
        'living_street': 30,
        'service': 20,
        'unclassified': 40,
    }
    
    if isinstance(highway_type, list):
        highway_type = highway_type[0]
    
    return speed_map.get(highway_type, 40)  # Default to 40 km/h


def clear_cache():
    """Delete the cached graph file."""
    if os.path.exists(CACHE_FILE):
        os.remove(CACHE_FILE)
        print("  🗑️  Cache cleared")
    else:
        print("  ℹ️  No cache file to clear")


def get_cache_info():
    """Get information about the cached graph."""
    if os.path.exists(CACHE_FILE):
        size = os.path.getsize(CACHE_FILE) / (1024 * 1024)  # Size in MB
        mtime = os.path.getmtime(CACHE_FILE)
        from datetime import datetime
        modified = datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M:%S')
        return {
            'exists': True,
            'size_mb': size,
            'modified': modified,
            'path': CACHE_FILE
        }
    else:
        return {'exists': False}


if __name__ == '__main__':
    # Test the loader
    print("\n🧪 Testing Ramat Gan Graph Loader\n")
    G = load_ramat_gan_graph(use_cache=True)
    
    print("\n📊 Graph Statistics:")
    print(f"  Nodes: {G.number_of_nodes()}")
    print(f"  Edges: {G.number_of_edges()}")
    
    # Show some sample nodes
    print("\n📍 Sample Nodes:")
    for i, (node_id, data) in enumerate(G.nodes(data=True)):
        if i >= 5:
            break
        print(f"  {node_id}: lat={data.get('lat', 0):.6f}, lon={data.get('lon', 0):.6f}")
