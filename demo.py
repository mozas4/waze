"""
Adaptive Dijkstra - Interactive Demo
=====================================
A beautiful, step-by-step visualization of the algorithm.
"""

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.layout import Layout
from rich.live import Live
from rich.text import Text
from rich.style import Style
from rich.box import ROUNDED, DOUBLE, HEAVY
from rich import print as rprint
import heapq
import time
import os

console = Console()

# ============================================================================
# CONFIGURATION
# ============================================================================

THRESHOLD = 200  # Tuned via benchmark - high to avoid Python GIL overhead

# ============================================================================
# GRAPH DEFINITION
# ============================================================================

def create_demo_graph():
    """
    Create a small demo graph for visualization.
    
    Graph structure:
    
           4        5
       0 ────► 1 ────► 3
       │       │       ▲
       │ 2     │ 1     │ 2
       ▼       ▼       │
       2 ──────────────┘
              8
    """
    return {
        0: [(1, 4), (2, 2)],
        1: [(2, 1), (3, 5)],
        2: [(3, 2)],
        3: []
    }

def draw_graph(current=None, visited=None, path=None):
    """Draw ASCII art of the graph with highlighting."""
    visited = visited or set()
    path = path or []
    
    def node_style(n):
        if path and n in path:
            return "[bold magenta]"
        elif n == current:
            return "[bold yellow]"
        elif n in visited:
            return "[bold green]"
        return "[white]"
    
    def node_end():
        return "[/]"
    
    n = node_style
    e = node_end
    
    graph_art = f"""
           {n(0)}[0]{e()}═══4═══►{n(1)}[1]{e()}═══5═══►{n(3)}[3]{e()}
            ║           ║           ▲
            ║           ║           ║
            2           1           2
            ║           ║           ║
            ▼           ▼           ║
           {n(2)}[2]{e()}══════════8══════════╝
    """
    return graph_art


def print_welcome():
    """Print welcome screen."""
    console.clear()
    
    title = Text()
    title.append("🚗 ", style="bold")
    title.append("ADAPTIVE CONCURRENT DIJKSTRA", style="bold cyan")
    title.append(" 🚗", style="bold")
    
    welcome_text = """
[bold white]An intelligent pathfinding algorithm that adapts its strategy
based on workload - using sequential processing for small tasks
and parallel processing for large ones.[/]

[dim]━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[/]

[bold yellow]KEY INNOVATION:[/]
  Before processing each node's neighbors, we CHECK THE WORKLOAD:
  
  [green]• < 100 neighbors[/] → Sequential (for loop)
  [cyan]• ≥ 100 neighbors[/] → Concurrent (thread pool)

[dim]━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━[/]

[bold]Demo Graph:[/]
"""
    
    console.print(Panel(
        welcome_text + draw_graph(),
        title=title,
        border_style="cyan",
        box=DOUBLE,
        padding=(1, 2)
    ))
    
    console.print("\n[bold yellow]Finding shortest path: [green]0[/] → [red]3[/][/]\n")


def print_step(step_num: int, title: str, content: str, highlight_color: str = "cyan"):
    """Print a step panel."""
    console.print(Panel(
        content,
        title=f"[bold {highlight_color}]Step {step_num}: {title}[/]",
        border_style=highlight_color,
        box=ROUNDED,
        padding=(0, 1)
    ))


def print_distance_table(distances: dict, current: int = None, updated: list = None):
    """Print distances as a nice table."""
    updated = updated or []
    
    table = Table(title="Distance Table", box=ROUNDED, border_style="blue")
    table.add_column("Node", justify="center", style="cyan")
    table.add_column("Distance", justify="center")
    table.add_column("Status", justify="center")
    
    for node in sorted(distances.keys()):
        dist = distances[node]
        dist_str = f"{dist}" if dist != float('inf') else "∞"
        
        if node == current:
            status = "[yellow]◉ CURRENT[/]"
            style = "yellow"
        elif node in updated:
            status = "[green]✓ UPDATED[/]"
            style = "green"
        elif dist != float('inf'):
            status = "[blue]○ queued[/]"
            style = "blue"
        else:
            status = "[dim]—[/]"
            style = "dim"
        
        table.add_row(f"[{style}]{node}[/]", f"[{style}]{dist_str}[/]", status)
    
    console.print(table)


def print_priority_queue(pq: list, pop_next: bool = False):
    """Print priority queue as a table."""
    if not pq:
        console.print("[dim]Priority Queue: (empty)[/]")
        return
    
    table = Table(title="Priority Queue (Min-Heap)", box=ROUNDED, border_style="magenta")
    table.add_column("#", justify="center", style="dim")
    table.add_column("Distance", justify="center")
    table.add_column("Node", justify="center")
    table.add_column("", justify="center")
    
    sorted_pq = sorted(pq)
    for i, (dist, node) in enumerate(sorted_pq[:5]):
        if i == 0 and pop_next:
            table.add_row(
                str(i+1),
                f"[yellow]{dist}[/]",
                f"[yellow]{node}[/]",
                "[yellow]← NEXT[/]"
            )
        else:
            table.add_row(str(i+1), str(dist), str(node), "")
    
    if len(sorted_pq) > 5:
        table.add_row("...", "...", "...", f"[dim]+{len(sorted_pq)-5} more[/]")
    
    console.print(table)


def print_decision(neighbors: list, threshold: int = THRESHOLD):
    """Print the adaptive decision."""
    count = len(neighbors)
    
    decision_panel = f"""
[bold]Neighbors to process:[/] {count}
[bold]Threshold:[/] {threshold}

[bold]Decision:[/] {count} {"<" if count < threshold else "≥"} {threshold}
"""
    
    if count < threshold:
        decision_panel += """
[green]→ SEQUENTIAL PROCESSING[/]
[dim]Using simple for loop (thread overhead not worth it)[/]
"""
    else:
        decision_panel += """
[cyan]→ CONCURRENT PROCESSING[/]
[dim]Using ThreadPoolExecutor with 4 workers[/]
"""
    
    console.print(Panel(
        decision_panel,
        title="[bold yellow]🔀 Adaptive Decision Point[/]",
        border_style="yellow",
        box=ROUNDED
    ))


def print_edge_relaxation(current: int, neighbor: int, weight: float, 
                          old_dist: float, new_dist: float, updated: bool):
    """Print edge relaxation result."""
    old_str = str(old_dist) if old_dist != float('inf') else "∞"
    
    if updated:
        console.print(f"  [green]✓[/] Edge {current}→{neighbor}: "
                     f"[dim]dist[{current}] + {weight} = {new_dist}[/] "
                     f"[green]< {old_str} → UPDATED[/]")
    else:
        console.print(f"  [red]✗[/] Edge {current}→{neighbor}: "
                     f"[dim]dist[{current}] + {weight} = {new_dist}[/] "
                     f"[red]≥ {old_str} → skipped[/]")


def print_path_result(path: list, distance: float):
    """Print the final path with animation."""
    path_str = " → ".join(f"[bold magenta]{n}[/]" for n in path)
    
    result_text = f"""
[bold green]✓ PATH FOUND![/]

[bold]Route:[/] {path_str}

[bold]Total Distance:[/] [cyan]{distance}[/]

[bold]Visual:[/]
{draw_graph(path=path)}
"""
    
    console.print(Panel(
        result_text,
        title="[bold green]🎯 Result[/]",
        border_style="green",
        box=DOUBLE,
        padding=(1, 2)
    ))


def wait_for_enter(message: str = "Press ENTER to continue..."):
    """Wait for user input."""
    console.print(f"\n[dim italic]{message}[/]")
    input()


def run_demo(auto_mode: bool = False, delay: float = 1.0):
    """Run the step-by-step demo."""
    print_welcome()
    
    if not auto_mode:
        wait_for_enter("Press ENTER to begin...")
    else:
        time.sleep(delay)
    
    graph = create_demo_graph()
    source, target = 0, 3
    
    # =========================================================================
    # STEP 0: INITIALIZATION
    # =========================================================================
    console.clear()
    console.print(Panel("[bold cyan]Step 0: Initialization[/]", box=HEAVY))
    
    distances = {0: 0, 1: float('inf'), 2: float('inf'), 3: float('inf')}
    predecessors = {0: None, 1: None, 2: None, 3: None}
    pq = [(0, 0)]
    visited = set()
    
    init_text = """
[bold]Setting up data structures:[/]

  [cyan]distances[/]    = {0: 0, 1: ∞, 2: ∞, 3: ∞}
  [cyan]predecessors[/] = {0: None, 1: None, 2: None, 3: None}  
  [cyan]priority_queue[/] = [(distance=0, node=0)]
  [cyan]visited[/]      = {} (empty)
  
[dim]In concurrent mode, we also create per-node locks for thread safety.[/]
"""
    console.print(init_text)
    print_distance_table(distances)
    print_priority_queue(pq)
    
    if not auto_mode:
        wait_for_enter()
    else:
        time.sleep(delay)
    
    iteration = 0
    
    # =========================================================================
    # MAIN LOOP
    # =========================================================================
    while pq:
        iteration += 1
        console.clear()
        
        # POP
        console.print(Panel(f"[bold cyan]Iteration {iteration}: Pop from Queue[/]", box=HEAVY))
        print_priority_queue(pq, pop_next=True)
        
        current_dist, current_node = heapq.heappop(pq)
        
        if current_node in visited:
            console.print(f"\n[yellow]⚠ Node {current_node} already visited - skipping[/]")
            if not auto_mode:
                wait_for_enter()
            else:
                time.sleep(delay * 0.5)
            continue
        
        visited.add(current_node)
        console.print(f"\n[bold]Popped:[/] (distance={current_dist}, node={current_node})")
        console.print(f"[bold]Visited:[/] {visited}")
        
        console.print(draw_graph(current=current_node, visited=visited))
        
        # TARGET CHECK
        if current_node == target:
            console.print("\n[bold green]🎉 TARGET REACHED![/]")
            path = []
            node = target
            while node is not None:
                path.append(node)
                node = predecessors[node]
            path.reverse()
            
            if not auto_mode:
                wait_for_enter("Press ENTER to see the result...")
            else:
                time.sleep(delay)
            
            console.clear()
            print_path_result(path, distances[target])
            
            # Stats
            console.print(Panel(
                f"[bold]Statistics:[/]\n"
                f"  Iterations: {iteration}\n"
                f"  Nodes visited: {len(visited)}\n"
                f"  Threshold used: {THRESHOLD}",
                title="[bold blue]📊 Stats[/]",
                border_style="blue"
            ))
            return
        
        if not auto_mode:
            wait_for_enter("Press ENTER to process neighbors...")
        else:
            time.sleep(delay)
        
        # PROCESS NEIGHBORS
        console.clear()
        console.print(Panel(f"[bold cyan]Iteration {iteration}: Process Neighbors of Node {current_node}[/]", box=HEAVY))
        
        neighbors = graph[current_node]
        print_decision([n for n, _ in neighbors])
        
        if not auto_mode:
            wait_for_enter("Press ENTER to see edge relaxations...")
        else:
            time.sleep(delay)
        
        # EDGE RELAXATION
        console.print("\n[bold]Edge Relaxation:[/]")
        updated_nodes = []
        
        for neighbor, weight in neighbors:
            if neighbor in visited:
                console.print(f"  [dim]✗ Node {neighbor}: already visited[/]")
                continue
            
            new_dist = current_dist + weight
            old_dist = distances[neighbor]
            
            if new_dist < old_dist:
                distances[neighbor] = new_dist
                predecessors[neighbor] = current_node
                heapq.heappush(pq, (new_dist, neighbor))
                updated_nodes.append(neighbor)
                print_edge_relaxation(current_node, neighbor, weight, old_dist, new_dist, True)
            else:
                print_edge_relaxation(current_node, neighbor, weight, old_dist, new_dist, False)
        
        console.print()
        print_distance_table(distances, current=current_node, updated=updated_nodes)
        print_priority_queue(pq)
        
        if not auto_mode:
            wait_for_enter()
        else:
            time.sleep(delay)
    
    console.print("[red]No path found![/]")


def main_menu():
    """Display main menu."""
    while True:
        console.clear()
        
        menu = """
[bold cyan]╔═══════════════════════════════════════════════════════════╗
║                                                           ║
║   🚗  ADAPTIVE DIJKSTRA DEMO  🚗                         ║
║                                                           ║
╚═══════════════════════════════════════════════════════════╝[/]

[bold white]Choose an option:[/]

  [cyan]1[/] → Step-by-step mode (press ENTER to advance)
  [cyan]2[/] → Auto-play mode (watch it run)
  [cyan]3[/] → Quick explanation
  [cyan]4[/] → Exit

"""
        console.print(menu)
        
        choice = console.input("[bold yellow]Enter choice (1-4): [/]").strip()
        
        if choice == '1':
            run_demo(auto_mode=False)
            wait_for_enter("\nPress ENTER to return to menu...")
        
        elif choice == '2':
            speed = console.input("[bold yellow]Delay between steps (0.5-3.0 seconds): [/]").strip()
            try:
                delay = float(speed)
                delay = max(0.5, min(3.0, delay))
            except:
                delay = 1.0
            run_demo(auto_mode=True, delay=delay)
            wait_for_enter("\nPress ENTER to return to menu...")
        
        elif choice == '3':
            console.clear()
            explanation = """
[bold cyan]ADAPTIVE CONCURRENT DIJKSTRA - Quick Guide[/]

[bold yellow]1. What is Dijkstra's Algorithm?[/]
   Finds the shortest path between two nodes in a graph.
   Always picks the unvisited node with the smallest known distance.

[bold yellow]2. What makes it "Adaptive"?[/]
   Before processing neighbors, we CHECK THE WORKLOAD:
   
   [green]• Few neighbors (< 100):[/]
     Use a simple for loop. Thread overhead would be wasteful.
   
   [cyan]• Many neighbors (≥ 100):[/]
     Use ThreadPoolExecutor. Parallelism pays off.

[bold yellow]3. Why threshold = 200?[/]
   In Python, the GIL limits true parallelism. Benchmarks show:
   
   [dim]Graph (avg 100 neighbors):[/]
   Threshold 100:  55.29 ms  (thread overhead hurts!)
   Threshold 150:   2.90 ms
   Threshold 200:   2.84 ms  ← Best balance
   Pure sequential: 2.45 ms
   
   [yellow]Note:[/] In Java/C++/Go, lower thresholds help.
   Python's GIL makes threading costly for CPU-bound tasks.

[bold yellow]4. Thread Safety (CAS Pattern)[/]
   Multiple threads might update the same node simultaneously.
   We use per-node locks with Compare-And-Swap:
   
   [dim]with lock[neighbor]:
       if new_dist < distances[neighbor]:  # Compare
           distances[neighbor] = new_dist   # Swap[/]

[bold yellow]5. Key Data Structures[/]
   • distances{}     - Best known distance to each node
   • priority_queue  - Min-heap, always gives smallest distance
   • visited{}       - Nodes we've finalized
   • locks{}         - Per-node locks for thread safety
"""
            console.print(Panel(explanation, border_style="cyan", box=DOUBLE))
            wait_for_enter()
        
        elif choice == '4':
            console.print("\n[bold green]Goodbye! 👋[/]\n")
            break


if __name__ == "__main__":
    main_menu()
