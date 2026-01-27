"""
SIMPLE DIJKSTRA DEMO FOR PROFESSOR
=====================================

This script walks through a SMALL graph step by step,
printing exactly what happens at each iteration.

Run: python demo_for_professor.py
"""

import heapq
import sys
import io

# Fix encoding for Windows
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

def demo():
    """
    Demonstrate Dijkstra step-by-step on a tiny graph.
    
    Graph structure:
    
         (4)      (5)
      0 ───► 1 ───► 3
      │      │      ▲
      │(2)   │(1)   │(2)
      ▼      ▼      │
      2 ────────────┘
          (8)
    
    Finding shortest path from 0 to 3.
    """
    
    print("""
╔══════════════════════════════════════════════════════════════════════╗
║                                                                      ║
║      🎓  ADAPTIVE CONCURRENT DIJKSTRA - PROFESSOR DEMO  🎓          ║
║                                                                      ║
╚══════════════════════════════════════════════════════════════════════╝

GRAPH STRUCTURE:
                                     
         (4)      (5)                 
      0 ───► 1 ───► 3    ← TARGET    
      │      │      ▲                 
      │(2)   │(1)   │(2)             
      ▼      ▼      │                 
      2 ────────────┘                 
          (8)                         
                                     
    Edge weights shown in parentheses
    
    Question: What is the shortest path from 0 to 3?
    
    Let's trace through the algorithm step by step...
""")
    input("Press ENTER to begin...\n")
    
    # Define the graph as adjacency list with weights
    graph = {
        0: [(1, 4), (2, 2)],      # Node 0 connects to 1 (weight 4), 2 (weight 2)
        1: [(2, 1), (3, 5)],      # Node 1 connects to 2 (weight 1), 3 (weight 5)
        2: [(3, 2)],              # Node 2 connects to 3 (weight 2)
        3: []                      # Node 3 is the target (no outgoing edges)
    }
    
    THRESHOLD = 50  # Our adaptive threshold
    source, target = 0, 3
    
    # =========================================================================
    # STEP 0: INITIALIZATION
    # =========================================================================
    print("=" * 70)
    print("STEP 0: INITIALIZATION")
    print("=" * 70)
    print("""
What we set up:
  • distances = {0: 0, 1: ∞, 2: ∞, 3: ∞}   ← Source is 0, all others infinite
  • predecessors = {0: None, 1: None, 2: None, 3: None}
  • priority_queue = [(0, 0)]              ← (distance=0, node=0)
  • visited = {}                           ← Empty set
  
In the CONCURRENT version, we also create:
  • distance_locks = {0: Lock(), 1: Lock(), 2: Lock(), 3: Lock()}
    ↑ These allow ATOMIC updates when multiple threads compete
""")
    
    # Initialize
    distances = {0: 0, 1: float('inf'), 2: float('inf'), 3: float('inf')}
    predecessors = {0: None, 1: None, 2: None, 3: None}
    pq = [(0, 0)]  # (distance, node)
    visited = set()
    
    # Statistics
    sequential_count = 0
    concurrent_count = 0
    
    print(f"Initial distances: {distances}")
    print(f"Priority queue: {pq}")
    input("\nPress ENTER for next step...\n")
    
    iteration = 0
    while pq:
        iteration += 1
        
        # =====================================================================
        # POP MINIMUM
        # =====================================================================
        print("=" * 70)
        print(f"ITERATION {iteration}: POP MINIMUM FROM PRIORITY QUEUE")
        print("=" * 70)
        
        print(f"\nPriority queue before pop: {pq}")
        current_dist, current_node = heapq.heappop(pq)
        print(f"Popped: (distance={current_dist}, node={current_node})")
        
        # Skip if visited
        if current_node in visited:
            print(f"  → Node {current_node} already visited, SKIPPING")
            input("\nPress ENTER...\n")
            continue
        
        visited.add(current_node)
        print(f"Added node {current_node} to visited set")
        print(f"Visited: {visited}")
        
        # Check if target reached
        if current_node == target:
            print(f"\n🎉 TARGET REACHED! Node {target} found!")
            break
        
        input("\nPress ENTER to process neighbors...\n")
        
        # =====================================================================
        # THE ADAPTIVE DECISION
        # =====================================================================
        neighbors = graph[current_node]
        neighbor_count = len(neighbors)
        
        print("-" * 70)
        print("🔀 ADAPTIVE DECISION POINT (This is the KEY innovation!)")
        print("-" * 70)
        print(f"""
Node {current_node} has {neighbor_count} neighbors.
THRESHOLD = {THRESHOLD}

Question: Is {neighbor_count} < {THRESHOLD}?
""")
        
        if neighbor_count < THRESHOLD:
            sequential_count += 1
            print(f"""  ✅ YES! {neighbor_count} < {THRESHOLD}
  
  DECISION: Use SEQUENTIAL processing (simple for loop)
  
  WHY? Thread creation costs ~100-500 microseconds.
       Processing {neighbor_count} edges takes only ~{neighbor_count * 100} nanoseconds.
       Thread overhead would be 1000x the actual work!
       
  Code path taken:
  ┌─────────────────────────────────────────────────────────────┐
  │   for neighbor, weight in neighbors:                        │
  │       new_dist = current_dist + weight                      │
  │       if new_dist < distances[neighbor]:                    │
  │           distances[neighbor] = new_dist                    │
  │           heappush(pq, (new_dist, neighbor))               │
  └─────────────────────────────────────────────────────────────┘
""")
        else:
            concurrent_count += 1
            print(f"""  ⚡ NO! {neighbor_count} >= {THRESHOLD}
  
  DECISION: Use CONCURRENT processing (ThreadPoolExecutor)
  
  WHY? With {neighbor_count} neighbors, parallelism helps!
       4 threads can process edges simultaneously.
       
  Code path taken:
  ┌─────────────────────────────────────────────────────────────┐
  │   with ThreadPoolExecutor(max_workers=4) as executor:       │
  │       futures = {{executor.submit(relax_edge, n): n          │
  │                  for n in neighbors}}                       │
  │       for future in as_completed(futures):                  │
  │           result = future.result()                          │
  │           # Update priority queue atomically                │
  └─────────────────────────────────────────────────────────────┘
""")
        
        input("Press ENTER to see edge relaxations...\n")
        
        # =====================================================================
        # EDGE RELAXATION
        # =====================================================================
        print("-" * 70)
        print("📐 EDGE RELAXATION (The core of Dijkstra)")
        print("-" * 70)
        print("""
For each neighbor, we check:
  Can we reach it faster through the current node?
  
Formula: new_distance = dist[current] + edge_weight
         If new_distance < dist[neighbor]: UPDATE!
""")
        
        for neighbor, weight in neighbors:
            print(f"\n  Checking edge {current_node} → {neighbor} (weight={weight}):")
            
            if neighbor in visited:
                print(f"    Node {neighbor} already visited - SKIP")
                continue
            
            new_dist = current_dist + weight
            old_dist = distances[neighbor]
            old_dist_str = "∞" if old_dist == float('inf') else old_dist
            
            print(f"    new_dist = dist[{current_node}] + weight = {current_dist} + {weight} = {new_dist}")
            print(f"    old_dist = dist[{neighbor}] = {old_dist_str}")
            
            if new_dist < old_dist:
                print(f"    {new_dist} < {old_dist_str}? ✅ YES - UPDATE!")
                print(f"""
    ATOMIC UPDATE (CAS Pattern):
    ┌─────────────────────────────────────────────────────────────┐
    │   with distance_locks[{neighbor}]:    # Acquire lock         │
    │       if {new_dist} < distances[{neighbor}]:  # COMPARE (still true)│
    │           distances[{neighbor}] = {new_dist}     # SWAP!           │
    │           predecessors[{neighbor}] = {current_node}                │
    └─────────────────────────────────────────────────────────────┘
""")
                distances[neighbor] = new_dist
                predecessors[neighbor] = current_node
                heapq.heappush(pq, (new_dist, neighbor))
                print(f"    → Updated distances[{neighbor}] = {new_dist}")
                print(f"    → Added ({new_dist}, {neighbor}) to priority queue")
            else:
                print(f"    {new_dist} < {old_dist}? ❌ NO - keep current value")
        
        print(f"\n  Current distances: {distances}")
        print(f"  Priority queue: {sorted(pq)}")
        input("\nPress ENTER for next iteration...\n")
    
    # =========================================================================
    # RECONSTRUCT PATH
    # =========================================================================
    print("=" * 70)
    print("PATH RECONSTRUCTION")
    print("=" * 70)
    
    print("""
Now we trace back using the predecessors dictionary:
""")
    
    path = []
    node = target
    while node is not None:
        path.append(node)
        print(f"  predecessors[{node}] = {predecessors[node]}")
        node = predecessors[node]
    path.reverse()
    
    print(f"\nPath (reversed): {path}")
    print(f"Total distance: {distances[target]}")
    
    # =========================================================================
    # FINAL ANSWER
    # =========================================================================
    print("\n" + "=" * 70)
    print("🎯 FINAL ANSWER")
    print("=" * 70)
    print(f"""
    Shortest path: {' → '.join(map(str, path))}
    Total distance: {distances[target]}
    
    Algorithm Statistics:
    • Iterations: {iteration}
    • Sequential decisions (< {THRESHOLD} neighbors): {sequential_count}
    • Concurrent decisions (>= {THRESHOLD} neighbors): {concurrent_count}
    
    KEY INSIGHT:
    ─────────────────────────────────────────────────────────────────────
    The ADAPTIVE approach checked workload at each step and chose
    the optimal processing strategy:
    
    • Sequential for small neighborhoods (avoids thread overhead)
    • Concurrent for large neighborhoods (exploits parallelism)
    
    This gives us the BEST of both worlds!
    ─────────────────────────────────────────────────────────────────────
""")
    
    print("""
VISUAL SUMMARY:
                                     
         (4)      (5)                 
      0 ───► 1 ───► 3                 
      │      │      ▲                 
      │(2)   │(1)   │(2)  ← WINNER!  
      ▼      ▼      │                 
      2 ────────────┘                 
                                     
    Path 0→1→3: 4 + 5 = 9
    Path 0→2→3: 2 + 2 = 4  ← SHORTEST!
    Path 0→1→2→3: 4 + 1 + 2 = 7
    
    Dijkstra found the optimal path: 0 → 2 → 3 = 4
""")


if __name__ == "__main__":
    demo()
