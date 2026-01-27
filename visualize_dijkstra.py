"""
🎬 ADAPTIVE DIJKSTRA - STEP-BY-STEP VISUALIZER 🎬

This module provides an interactive, educational visualization of the
Adaptive Concurrent Dijkstra algorithm. Perfect for presentations!

Features:
- Step-by-step execution with ASCII art visualization
- Color-coded terminal output
- Priority queue state display
- Decision point highlighting (Sequential vs Concurrent)
- Path animation at the end

Run: python visualize_dijkstra.py
"""

import heapq
import time
import os
import sys
from typing import Dict, List, Tuple, Optional
import networkx as nx

# =============================================================================
# CONFIGURATION
# =============================================================================

THRESHOLD = 50  # Same as in adaptive_dijkstra.py
STEP_DELAY = 0.5  # Seconds between steps (adjust for presentation speed)
COLORS_ENABLED = True  # Set to False if colors don't work in your terminal

# =============================================================================
# TERMINAL COLORS (ANSI escape codes)
# =============================================================================

class Colors:
    """ANSI color codes for terminal output."""
    if COLORS_ENABLED and sys.platform != 'win32':
        RESET = '\033[0m'
        BOLD = '\033[1m'
        RED = '\033[91m'
        GREEN = '\033[92m'
        YELLOW = '\033[93m'
        BLUE = '\033[94m'
        MAGENTA = '\033[95m'
        CYAN = '\033[96m'
        WHITE = '\033[97m'
        BG_BLUE = '\033[44m'
        BG_GREEN = '\033[42m'
        BG_YELLOW = '\033[43m'
    else:
        # Windows cmd or colors disabled
        RESET = ''
        BOLD = ''
        RED = ''
        GREEN = ''
        YELLOW = ''
        BLUE = ''
        MAGENTA = ''
        CYAN = ''
        WHITE = ''
        BG_BLUE = ''
        BG_GREEN = ''
        BG_YELLOW = ''


def clear_screen():
    """Clear terminal screen."""
    os.system('cls' if os.name == 'nt' else 'clear')


def create_demo_graph(num_nodes: int = 10) -> nx.DiGraph:
    """Create a small demo graph for visualization."""
    G = nx.DiGraph()
    
    # Add nodes
    for i in range(num_nodes):
        G.add_node(i)
    
    # Add edges with weights (creating an interesting graph)
    edges = [
        (0, 1, 4), (0, 2, 2),
        (1, 2, 1), (1, 3, 5),
        (2, 1, 1), (2, 3, 8), (2, 4, 10),
        (3, 4, 2), (3, 5, 6),
        (4, 5, 3),
        (5, 6, 1),
        (6, 7, 2),
        (7, 8, 1),
        (8, 9, 3),
        (0, 6, 15),  # Longer direct path
        (3, 7, 4),   # Shortcut
    ]
    
    for u, v, w in edges:
        if u < num_nodes and v < num_nodes:
            G.add_edge(u, v, current_travel_time=w)
    
    return G


def print_header(step: int, title: str):
    """Print a formatted step header."""
    print(f"\n{'='*70}")
    print(f"  {Colors.BOLD}{Colors.CYAN}STEP {step}: {title}{Colors.RESET}")
    print(f"{'='*70}")


def print_graph_state(
    graph: nx.DiGraph,
    distances: Dict[int, float],
    visited: set,
    current_node: Optional[int] = None,
    neighbors: List[int] = None,
    path: List[int] = None
):
    """Print an ASCII representation of the graph state."""
    print(f"\n{Colors.BOLD}📊 GRAPH STATE:{Colors.RESET}")
    print("─" * 50)
    
    # Legend
    print(f"  {Colors.GREEN}●{Colors.RESET} = Visited (finalized)")
    print(f"  {Colors.YELLOW}◉{Colors.RESET} = Current node")
    print(f"  {Colors.BLUE}○{Colors.RESET} = In queue (discovered)")
    print(f"  {Colors.WHITE}○{Colors.RESET} = Undiscovered (∞)")
    if path:
        print(f"  {Colors.MAGENTA}★{Colors.RESET} = On final path")
    print()
    
    # Node status display
    for node in sorted(graph.nodes()):
        dist = distances.get(node, float('inf'))
        dist_str = f"{dist:.1f}" if dist != float('inf') else "∞"
        
        # Determine node status and color
        if path and node in path:
            symbol = f"{Colors.MAGENTA}★{Colors.RESET}"
            status = "PATH"
        elif node == current_node:
            symbol = f"{Colors.YELLOW}◉{Colors.RESET}"
            status = "CURRENT"
        elif node in visited:
            symbol = f"{Colors.GREEN}●{Colors.RESET}"
            status = "DONE"
        elif dist != float('inf'):
            symbol = f"{Colors.BLUE}○{Colors.RESET}"
            status = "QUEUED"
        else:
            symbol = f"{Colors.WHITE}○{Colors.RESET}"
            status = "---"
        
        # Highlight if neighbor being processed
        neighbor_mark = ""
        if neighbors and node in neighbors and node not in visited:
            neighbor_mark = f" {Colors.CYAN}← checking{Colors.RESET}"
        
        print(f"    {symbol} Node {node:2d}: dist = {dist_str:>6}  [{status:^8}]{neighbor_mark}")


def print_priority_queue(pq: List[Tuple[float, int]], highlight_pop: bool = False):
    """Print the current priority queue state."""
    print(f"\n{Colors.BOLD}📋 PRIORITY QUEUE (min-heap):{Colors.RESET}")
    print("─" * 50)
    
    if not pq:
        print("    (empty)")
        return
    
    # Sort for display (heap is not fully sorted)
    sorted_pq = sorted(pq)
    
    for i, (dist, node) in enumerate(sorted_pq[:8]):  # Show top 8
        if i == 0 and highlight_pop:
            print(f"    {Colors.YELLOW}► (dist={dist:.1f}, node={node}){Colors.RESET}  ← POPPING THIS")
        else:
            print(f"      (dist={dist:.1f}, node={node})")
    
    if len(sorted_pq) > 8:
        print(f"      ... and {len(sorted_pq) - 8} more entries")


def print_decision_point(neighbor_count: int, threshold: int = THRESHOLD):
    """Print the adaptive decision (sequential vs concurrent)."""
    print(f"\n{Colors.BOLD}🔀 ADAPTIVE DECISION POINT:{Colors.RESET}")
    print("─" * 50)
    print(f"    Neighbors to process: {neighbor_count}")
    print(f"    Threshold: {threshold}")
    print()
    
    if neighbor_count < threshold:
        print(f"    {Colors.GREEN}✓ {neighbor_count} < {threshold}{Colors.RESET}")
        print(f"    {Colors.GREEN}→ Using SEQUENTIAL processing (for loop){Colors.RESET}")
        print(f"    {Colors.WHITE}   Reason: Thread overhead > parallelism benefit{Colors.RESET}")
    else:
        print(f"    {Colors.YELLOW}✓ {neighbor_count} >= {threshold}{Colors.RESET}")
        print(f"    {Colors.YELLOW}→ Using CONCURRENT processing (ThreadPool){Colors.RESET}")
        print(f"    {Colors.WHITE}   Reason: Parallelism benefit > thread overhead{Colors.RESET}")


def print_edge_relaxation(current: int, neighbor: int, old_dist: float, new_dist: float, edge_weight: float, updated: bool):
    """Print edge relaxation details."""
    old_str = f"{old_dist:.1f}" if old_dist != float('inf') else "∞"
    
    if updated:
        print(f"    {Colors.GREEN}✓{Colors.RESET} Edge {current}→{neighbor}: "
              f"dist[{current}]({new_dist - edge_weight:.1f}) + weight({edge_weight:.1f}) = {new_dist:.1f} "
              f"< old({old_str}) → {Colors.GREEN}UPDATED{Colors.RESET}")
    else:
        print(f"    {Colors.RED}✗{Colors.RESET} Edge {current}→{neighbor}: "
              f"dist[{current}]({new_dist - edge_weight:.1f}) + weight({edge_weight:.1f}) = {new_dist:.1f} "
              f">= old({old_str}) → {Colors.RED}SKIPPED{Colors.RESET}")


def print_path_animation(path: List[int], distances: Dict[int, float]):
    """Animate the final path."""
    print(f"\n{Colors.BOLD}🎯 FINAL PATH FOUND!{Colors.RESET}")
    print("─" * 50)
    
    print(f"\n    {Colors.MAGENTA}Path: ", end="")
    for i, node in enumerate(path):
        if i > 0:
            print(f" → ", end="")
        print(f"{node}", end="")
        sys.stdout.flush()
        time.sleep(0.2)
    print(f"{Colors.RESET}")
    
    print(f"\n    Total distance: {Colors.CYAN}{distances[path[-1]]:.1f}{Colors.RESET}")
    print(f"    Path length: {len(path)} nodes")


def visualize_dijkstra_step_by_step(
    graph: nx.DiGraph,
    source: int,
    target: int,
    auto_advance: bool = False,
    delay: float = STEP_DELAY
):
    """
    Run Dijkstra's algorithm with step-by-step visualization.
    
    Args:
        graph: The graph to search
        source: Starting node
        target: Destination node
        auto_advance: If True, automatically advance steps
        delay: Delay between auto-advanced steps
    """
    clear_screen()
    
    print(f"""
{Colors.BOLD}{Colors.CYAN}
╔══════════════════════════════════════════════════════════════════════╗
║                                                                      ║
║      🚗  ADAPTIVE CONCURRENT DIJKSTRA - STEP BY STEP  🚗            ║
║                                                                      ║
╚══════════════════════════════════════════════════════════════════════╝
{Colors.RESET}
    This visualization shows EXACTLY what happens at each step of
    the Adaptive Concurrent Dijkstra algorithm.
    
    Key concept: The algorithm ADAPTS based on workload:
    - Few neighbors (< {THRESHOLD}) → Sequential (simple for loop)
    - Many neighbors (>= {THRESHOLD}) → Concurrent (thread pool)
    
    Source: {Colors.GREEN}Node {source}{Colors.RESET}
    Target: {Colors.RED}Node {target}{Colors.RESET}
""")
    
    if not auto_advance:
        input(f"\n{Colors.YELLOW}Press ENTER to begin...{Colors.RESET}")
    else:
        time.sleep(delay)
    
    # ==========================================================================
    # STEP 0: INITIALIZATION
    # ==========================================================================
    step = 0
    clear_screen()
    print_header(step, "INITIALIZATION")
    
    print(f"""
{Colors.BOLD}What happens:{Colors.RESET}
    1. Create distance dictionary: all nodes = ∞, source = 0
    2. Create predecessor dictionary: all nodes = None
    3. Create priority queue with (0, source)
    4. Create per-node locks for thread safety
""")
    
    # Initialize
    distances = {node: float('inf') for node in graph.nodes()}
    distances[source] = 0
    predecessors = {node: None for node in graph.nodes()}
    pq = [(0, source)]
    visited = set()
    
    sequential_count = 0
    concurrent_count = 0
    
    print_graph_state(graph, distances, visited)
    print_priority_queue(pq)
    
    if not auto_advance:
        input(f"\n{Colors.YELLOW}Press ENTER for next step...{Colors.RESET}")
    else:
        time.sleep(delay)
    
    # ==========================================================================
    # MAIN LOOP
    # ==========================================================================
    while pq:
        step += 1
        clear_screen()
        
        # Show state BEFORE popping
        print_header(step, "POP MINIMUM FROM QUEUE")
        print_priority_queue(pq, highlight_pop=True)
        
        current_dist, current_node = heapq.heappop(pq)
        
        # Skip if visited
        if current_node in visited:
            print(f"\n{Colors.RED}⚠️  Node {current_node} already visited - SKIPPING{Colors.RESET}")
            if not auto_advance:
                input(f"\n{Colors.YELLOW}Press ENTER...{Colors.RESET}")
            else:
                time.sleep(delay * 0.5)
            continue
        
        visited.add(current_node)
        
        print(f"\n{Colors.BOLD}Action:{Colors.RESET}")
        print(f"    Popped: (dist={current_dist:.1f}, node={current_node})")
        print(f"    Added node {current_node} to visited set")
        
        print_graph_state(graph, distances, visited, current_node)
        
        # Check if goal reached
        if current_node == target:
            print(f"\n{Colors.GREEN}🎉 TARGET REACHED! Node {target} found!{Colors.RESET}")
            path = []
            node = target
            while node is not None:
                path.append(node)
                node = predecessors[node]
            path.reverse()
            
            print_path_animation(path, distances)
            
            print(f"\n{Colors.BOLD}📊 ALGORITHM STATISTICS:{Colors.RESET}")
            print(f"    Total steps: {step}")
            print(f"    Nodes processed: {len(visited)}")
            print(f"    Sequential decisions: {sequential_count}")
            print(f"    Concurrent decisions: {concurrent_count}")
            return path, distances[target]
        
        if not auto_advance:
            input(f"\n{Colors.YELLOW}Press ENTER to process neighbors...{Colors.RESET}")
        else:
            time.sleep(delay)
        
        # ==================================================================
        # NEIGHBOR PROCESSING
        # ==================================================================
        step += 1
        clear_screen()
        print_header(step, f"PROCESS NEIGHBORS OF NODE {current_node}")
        
        neighbors = list(graph.successors(current_node))
        neighbor_count = len(neighbors)
        
        print(f"\n{Colors.BOLD}Finding neighbors of node {current_node}:{Colors.RESET}")
        print(f"    Neighbors: {neighbors}")
        print(f"    Count: {neighbor_count}")
        
        # THE KEY DECISION POINT
        print_decision_point(neighbor_count)
        
        if neighbor_count < THRESHOLD:
            sequential_count += 1
        else:
            concurrent_count += 1
        
        if not auto_advance:
            input(f"\n{Colors.YELLOW}Press ENTER to see edge relaxations...{Colors.RESET}")
        else:
            time.sleep(delay)
        
        # ==================================================================
        # EDGE RELAXATION
        # ==================================================================
        step += 1
        clear_screen()
        print_header(step, "EDGE RELAXATION (Checking each neighbor)")
        
        print(f"""
{Colors.BOLD}Edge Relaxation Formula:{Colors.RESET}
    if dist[current] + weight(current→neighbor) < dist[neighbor]:
        dist[neighbor] = dist[current] + weight(current→neighbor)
        predecessor[neighbor] = current
        add (new_dist, neighbor) to priority queue
""")
        
        print(f"{Colors.BOLD}Processing each neighbor:{Colors.RESET}")
        
        for neighbor in neighbors:
            if neighbor in visited:
                print(f"    {Colors.RED}✗{Colors.RESET} Node {neighbor}: already visited → SKIPPED")
                continue
            
            edge_weight = graph[current_node][neighbor].get('current_travel_time', 1.0)
            new_distance = current_dist + edge_weight
            old_distance = distances[neighbor]
            
            if new_distance < old_distance:
                distances[neighbor] = new_distance
                predecessors[neighbor] = current_node
                heapq.heappush(pq, (new_distance, neighbor))
                print_edge_relaxation(current_node, neighbor, old_distance, new_distance, edge_weight, True)
            else:
                print_edge_relaxation(current_node, neighbor, old_distance, new_distance, edge_weight, False)
        
        print_graph_state(graph, distances, visited, current_node, neighbors)
        print_priority_queue(pq)
        
        if not auto_advance:
            input(f"\n{Colors.YELLOW}Press ENTER for next iteration...{Colors.RESET}")
        else:
            time.sleep(delay)
    
    print(f"\n{Colors.RED}No path found from {source} to {target}{Colors.RESET}")
    return None, None


def run_interactive_demo():
    """Run an interactive demonstration."""
    clear_screen()
    
    print(f"""
{Colors.BOLD}{Colors.CYAN}
╔══════════════════════════════════════════════════════════════════════╗
║                                                                      ║
║        🎓  ADAPTIVE DIJKSTRA VISUALIZER - LEARN MODE  🎓            ║
║                                                                      ║
╚══════════════════════════════════════════════════════════════════════╝
{Colors.RESET}
    This tool will help you understand EXACTLY how the algorithm works.
    Perfect for presentations and learning!
    
{Colors.BOLD}OPTIONS:{Colors.RESET}
    1. Step-by-step mode (press ENTER to advance)
    2. Auto-play mode (watch it run automatically)
    3. Custom graph (enter your own nodes/edges)
    4. Exit
""")
    
    choice = input(f"\n{Colors.YELLOW}Enter choice (1-4): {Colors.RESET}").strip()
    
    if choice == '1':
        print("\nCreating demo graph...")
        graph = create_demo_graph(10)
        visualize_dijkstra_step_by_step(graph, 0, 9, auto_advance=False)
    
    elif choice == '2':
        print("\nCreating demo graph...")
        graph = create_demo_graph(10)
        speed = input(f"{Colors.YELLOW}Enter delay between steps (0.5-3.0 seconds): {Colors.RESET}").strip()
        try:
            delay = float(speed)
        except:
            delay = 1.0
        visualize_dijkstra_step_by_step(graph, 0, 9, auto_advance=True, delay=delay)
    
    elif choice == '3':
        custom_graph_demo()
    
    else:
        print("Goodbye!")
        return


def custom_graph_demo():
    """Let user create a custom graph."""
    clear_screen()
    print(f"\n{Colors.BOLD}Custom Graph Builder{Colors.RESET}")
    print("─" * 50)
    
    try:
        num_nodes = int(input("Number of nodes: "))
        G = nx.DiGraph()
        for i in range(num_nodes):
            G.add_node(i)
        
        print(f"\nEnter edges as 'from to weight' (e.g., '0 1 5')")
        print("Enter 'done' when finished:\n")
        
        while True:
            edge = input("Edge: ").strip()
            if edge.lower() == 'done':
                break
            parts = edge.split()
            if len(parts) == 3:
                u, v, w = int(parts[0]), int(parts[1]), float(parts[2])
                G.add_edge(u, v, current_travel_time=w)
                print(f"  Added: {u} → {v} (weight: {w})")
        
        source = int(input("\nSource node: "))
        target = int(input("Target node: "))
        
        visualize_dijkstra_step_by_step(G, source, target, auto_advance=False)
        
    except Exception as e:
        print(f"Error: {e}")


def explain_algorithm():
    """Print a complete explanation of the algorithm."""
    clear_screen()
    print(f"""
{Colors.BOLD}{Colors.CYAN}
╔══════════════════════════════════════════════════════════════════════╗
║                                                                      ║
║     📚  ADAPTIVE CONCURRENT DIJKSTRA - COMPLETE EXPLANATION  📚     ║
║                                                                      ║
╚══════════════════════════════════════════════════════════════════════╝
{Colors.RESET}

{Colors.BOLD}1. WHAT IS DIJKSTRA'S ALGORITHM?{Colors.RESET}
───────────────────────────────────────────────────────────────────────
Dijkstra's algorithm finds the shortest path between nodes in a graph.
It works by:
  • Starting from the source with distance 0
  • Always picking the unvisited node with smallest known distance
  • Updating distances to all its neighbors
  • Repeating until the target is reached

{Colors.BOLD}2. WHAT MAKES THIS "ADAPTIVE"?{Colors.RESET}
───────────────────────────────────────────────────────────────────────
Traditional Dijkstra processes neighbors one by one (sequentially).
Our ADAPTIVE version checks the workload before deciding:

  ┌─────────────────────────────────────────────────────────────┐
  │   neighbors = get_neighbors(current_node)                   │
  │                                                             │
  │   if len(neighbors) < 50:         # Small workload          │
  │       process_sequential()         # Use for loop           │
  │   else:                           # Large workload          │
  │       process_concurrent()         # Use thread pool        │
  └─────────────────────────────────────────────────────────────┘

{Colors.BOLD}3. WHY THRESHOLD = 50?{Colors.RESET}
───────────────────────────────────────────────────────────────────────
Thread creation has overhead (~100-500 microseconds).
Edge relaxation is fast (~100 nanoseconds).

  • 10 edges × 100ns = 1μs of work
  • Thread overhead = 100-500μs
  • 10 edges: Sequential is 100x faster!

  • 100 edges × 100ns = 10μs of work
  • With 4 threads: ~2.5μs of work each
  • 100 edges: Parallel starts to help!

Threshold of 50 is the approximate break-even point.

{Colors.BOLD}4. THREAD SAFETY (CAS PATTERN){Colors.RESET}
───────────────────────────────────────────────────────────────────────
When multiple threads update the same node's distance, we need safety:

  ┌─────────────────────────────────────────────────────────────┐
  │   with distance_locks[neighbor]:    # Acquire lock          │
  │       if new_dist < distances[neighbor]:  # COMPARE         │
  │           distances[neighbor] = new_dist  # SWAP            │
  └─────────────────────────────────────────────────────────────┘

This is called CAS: Compare-And-Swap.
Only one thread can update a node's distance at a time.

{Colors.BOLD}5. ALGORITHM FLOW{Colors.RESET}
───────────────────────────────────────────────────────────────────────

     START
       │
       ▼
  ┌─────────────────┐
  │  Initialize:    │
  │  dist[src] = 0  │
  │  dist[*] = ∞    │
  │  PQ = [(0,src)] │
  └────────┬────────┘
           │
           ▼
  ┌─────────────────┐
  │ PQ empty?       │──Yes──► DONE (no path)
  └────────┬────────┘
           │ No
           ▼
  ┌─────────────────┐
  │ Pop minimum     │
  │ (dist, node)    │
  └────────┬────────┘
           │
           ▼
  ┌─────────────────┐
  │ node == target? │──Yes──► DONE (path found!)
  └────────┬────────┘
           │ No
           ▼
  ┌─────────────────┐
  │ Count neighbors │
  └────────┬────────┘
           │
           ▼
      ╔═════════════╗
      ║ < THRESHOLD ║
      ╚══════╤══════╝
        Yes  │  No
             │
     ┌───────┴───────┐
     ▼               ▼
 SEQUENTIAL      CONCURRENT
 (for loop)    (ThreadPool)
     │               │
     └───────┬───────┘
             │
             ▼
  ┌─────────────────┐
  │ Relax edges     │
  │ Update PQ       │
  └────────┬────────┘
           │
           └──────► (back to "PQ empty?")

{Colors.BOLD}6. KEY DATA STRUCTURES{Colors.RESET}
───────────────────────────────────────────────────────────────────────

distances = {{node: distance}}    # Best known distance to each node
predecessors = {{node: prev}}     # For path reconstruction
priority_queue = [(dist, node)]  # Min-heap, always gives smallest
visited = set()                  # Nodes we've finalized
distance_locks = {{node: Lock}}   # For thread-safe updates

Press ENTER to return to menu...
""")
    input()


if __name__ == "__main__":
    print(f"""
{Colors.BOLD}ADAPTIVE DIJKSTRA VISUALIZER{Colors.RESET}
────────────────────────────────────────

Choose an option:
  1. Interactive step-by-step demo
  2. Read algorithm explanation
  3. Exit
""")
    
    choice = input("Choice: ").strip()
    
    if choice == '1':
        run_interactive_demo()
    elif choice == '2':
        explain_algorithm()
    else:
        print("Goodbye!")
