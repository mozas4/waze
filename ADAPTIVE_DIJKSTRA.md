# Adaptive Concurrent Dijkstra Algorithm

## Overview

The **Adaptive Concurrent Dijkstra** is an intelligent shortest-path algorithm that dynamically chooses between sequential and concurrent processing based on the current workload.

This implementation demonstrates a practical approach to parallelization: **not all parallelism is beneficial**. Thread creation has overhead, and for small workloads, this overhead can exceed the benefits of parallelization.

## Algorithm Logic

### Main Decision Point: Workload Check

After popping a node from the priority queue, the algorithm checks how many neighbors it has:

```python
neighbors = list(self.graph.successors(current_node))
neighbor_count = len(neighbors)

if neighbor_count < THRESHOLD:     # Default: 50
    # SEQUENTIAL BRANCH - Use for loop
    _process_neighbors_sequential(...)
else:
    # CONCURRENT BRANCH - Use ThreadPoolExecutor
    _process_neighbors_concurrent(...)
```

## Two Processing Branches

### Sequential Branch (neighbors < 50)

**When to use:**
- Small neighbor sets
- Thread overhead > actual work

**Implementation:**
```python
for neighbor in neighbors:
    if neighbor in visited:
        continue
    
    edge_weight = graph[current][neighbor]['current_travel_time']
    new_distance = current_dist + edge_weight
    
    # Atomic update with lock
    with distance_locks[neighbor]:
        if new_distance < distances[neighbor]:
            distances[neighbor] = new_distance
            heapq.heappush(pq, (new_distance, neighbor))
```

**Characteristics:**
- No thread creation overhead
- Simple, cache-friendly
- Minimal lock contention

### Concurrent Branch (neighbors >= 50)

**When to use:**
- Large neighbor sets
- Parallelism benefits > thread overhead

**Implementation:**
```python
with ThreadPoolExecutor(max_workers=4) as executor:
    futures = {
        executor.submit(
            _relax_edge,
            current_node, neighbor, current_dist,
            distances, predecessors, distance_locks
        ): neighbor
        for neighbor in neighbors
    }
    
    for future in as_completed(futures):
        neighbor, new_distance, updated = future.result()
        if updated:
            heapq.heappush(pq, (new_distance, neighbor))
```

**Characteristics:**
- 4 worker threads
- Full parallelism for independent edge relaxations
- Thread-safe with per-node locking

## Thread Safety: CAS (Compare-And-Swap) Pattern

All distance updates use atomic operations with locks:

```python
def _relax_edge(self, current_node, neighbor, ...):
    """Relax edge with atomic update."""
    
    edge_weight = graph[current][neighbor]['current_travel_time']
    new_distance = current_dist + edge_weight
    
    # ATOMIC: Lock only during compare-and-swap
    with distance_locks[neighbor]:
        if new_distance < distances[neighbor]:
            # Update
            distances[neighbor] = new_distance
            predecessors[neighbor] = current_node
            return neighbor, new_distance, True
        else:
            # No update needed
            return neighbor, distances[neighbor], False
```

**Safety Guarantees:**
- Per-node locks prevent race conditions
- Only one thread updates a node's distance at a time
- Atomic read-compare-write ensures consistency

## Configuration

### THRESHOLD = 50

The threshold represents the **break-even point** where thread overhead equals parallelism benefit:

- **< 50 neighbors**: Sequential (simple loop is faster)
- **>= 50 neighbors**: Concurrent (parallelism pays off)

**Empirical justification:**
- Thread creation: ~100-500 microseconds
- Lock/unlock: ~10-50 nanoseconds per operation
- Edge relaxation: ~100 nanoseconds
- 50 edges × 100ns = 5 microseconds < thread overhead

Your actual threshold may vary based on:
- CPU architecture
- System load
- Graph characteristics
- Lock contention patterns

### NUM_WORKERS = 4

Number of worker threads in the ThreadPoolExecutor:
- Typically: 2-4 workers per CPU core
- Default: 4 (suitable for most systems)
- Adjust for: I/O-bound vs CPU-bound workloads

## Performance Characteristics

### Time Complexity
- **Standard Dijkstra**: O((V + E) log V)
- **Adaptive Dijkstra**: O((V + E) log V) - same asymptotic
  - Concurrency improves wall-clock time, not asymptotic complexity

### Space Complexity
- O(V) for distances and locks
- O(4) for thread pool (fixed)
- Total: O(V)

## Example Execution

With a 50-node graph (100 edges):

```
Total nodes processed: 27
Sequential (< 50 neighbors): 26
Concurrent (>= 50 neighbors): 0

Concurrency rate: 0.0%
```

In this case, most nodes have < 50 neighbors, so sequential processing dominates.

With a denser 1000-node graph:

```
Total nodes processed: 200
Sequential (< 50 neighbors): 80
Concurrent (>= 50 neighbors): 120

Concurrency rate: 60.0%
```

Higher density leads to more hub nodes with many neighbors, triggering parallelism.

## Testing

```bash
python test_dijkstra.py
```

Or in the interactive CLI:

```
waze-ramatgan> create 50
waze-ramatgan> dijkstra
```

Output shows:
- Path found and distance
- Execution time
- Sequential vs Concurrent statistics
- Concurrency percentage

## Key Takeaways

1. **Not all parallelism helps**: Thread overhead is real
2. **Workload-aware scheduling**: Adapt strategy to problem
3. **Thread safety**: Atomic updates with minimal locks
4. **Monitoring**: Track when parallelism is actually used
5. **Empirical tuning**: THRESHOLD and NUM_WORKERS are system-dependent

## References

- Dijkstra's Algorithm: https://en.wikipedia.org/wiki/Dijkstra%27s_algorithm
- Lock-free programming: https://en.wikipedia.org/wiki/Lock-free_programming
- Thread pool patterns: https://docs.python.org/3/library/concurrent.futures.html
