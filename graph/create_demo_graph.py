"""
Create a demo Ramat Gan graph for offline testing
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pickle
import networkx as nx
from graph.random_graph import generate_random_graph

# Create cache directory
CACHE_DIR = os.path.join(os.path.dirname(__file__), 'cache')
CACHE_FILE = os.path.join(CACHE_DIR, 'ramat_gan_graph.gpickle')

os.makedirs(CACHE_DIR, exist_ok=True)

print("🏗️  Creating demo Ramat Gan graph...")

# Create a larger random graph to simulate a city
G = generate_random_graph(num_nodes=50, connectivity=4, seed=42)

# Adjust coordinates to be around Ramat Gan's actual location
# Ramat Gan: approximately 32.07°N, 34.82°E
for node_id, data in G.nodes(data=True):
    # Scale and offset to Ramat Gan coordinates
    data['y'] = 32.050 + (data['y'] + 90) / 180 * 0.045  # lat between 32.05-32.095
    data['x'] = 34.800 + (data['x'] + 180) / 360 * 0.050  # lon between 34.80-34.85
    data['lat'] = data['y']
    data['lon'] = data['x']

print(f"  ✓ Created graph with {G.number_of_nodes()} nodes and {G.number_of_edges()} edges")

# Save to cache
print("💾 Saving to cache...")
with open(CACHE_FILE, 'wb') as f:
    pickle.dump(G, f, pickle.HIGHEST_PROTOCOL)

print(f"  ✓ Graph saved to {CACHE_FILE}")
print(f"  📊 Size: {os.path.getsize(CACHE_FILE) / 1024:.2f} KB")
print("\n✅ Demo graph created! You can now run main.py without internet connection.")
