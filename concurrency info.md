# Waze Prototype - Concurrency & Parallelism Documentation

## Overview

This document lists all concurrent and parallel aspects of the Simplified Waze Prototype project.
The project emphasizes parallel programming as the core learning objective.

---

## 1. Routing Service Concurrency

### ThreadPoolExecutor for Route Computation
- **What:** Multiple route requests processed simultaneously
- **How:** `ThreadPoolExecutor(max_workers=4)` handles incoming `/route` requests
- **Why:** Users shouldn't wait in line; 4 routes computed at once
- **Pattern:** Producer-Consumer with thread-safe queue

```python
routing_executor = ThreadPoolExecutor(max_workers=4)
future = routing_executor.submit(compute_dijkstra, start, end)
```

---

## 2. Traffic Ingestion Concurrency

### ThreadPoolExecutor for Traffic Reports
- **What:** Multiple traffic reports processed simultaneously
- **How:** `ThreadPoolExecutor(max_workers=4)` handles incoming `/traffic-report` requests
- **Why:** 50+ cars sending reports; must process in parallel
- **Pattern:** Producer-Consumer with thread-safe queue

```python
traffic_executor = ThreadPoolExecutor(max_workers=4)
future = traffic_executor.submit(process_traffic_report, report)
```

---

## 3. Graph Manager - Fine-Grained Locking

### Per-Edge Locks
- **What:** Each edge has its own lock for updates
- **How:** `dict[edge_id, threading.Lock()]`
- **Why:** Multiple edges can be updated simultaneously; only same-edge updates block each other
- **Pattern:** Fine-grained locking (better than single global lock)

```python
edge_locks = {edge_id: threading.Lock() for edge_id in graph.edges}

def update_edge(edge_id, new_time):
    with edge_locks[edge_id]:  # Only locks THIS edge
        old_time = graph[edge_id]['travel_time']
        graph[edge_id]['travel_time'] = alpha * new_time + (1 - alpha) * old_time
```

### Reader-Writer Access
- **What:** Multiple routing threads can read graph simultaneously
- **How:** `threading.RLock()` for graph structure, per-edge locks for weights
- **Why:** Routing reads many edges; shouldn't block other routing threads

---

## 4. Car Simulation Concurrency

### Parallel Car Movement
- **What:** Each simulated car runs in parallel
- **How:** `ThreadPoolExecutor` or individual threads per car
- **Why:** Cars are independent; no reason to simulate sequentially
- **Pattern:** Embarrassingly parallel

```python
simulation_executor = ThreadPoolExecutor(max_workers=10)
for car in cars:
    simulation_executor.submit(simulate_car_step, car)
```

### Concurrent Traffic Report Sending
- **What:** Cars send traffic reports to ingestion queue in parallel
- **How:** Thread-safe `queue.Queue` for reports
- **Why:** Decouples car simulation from traffic processing

---

## 5. Request Queues (Producer-Consumer)

### Routing Request Queue
- **What:** Thread-safe queue between HTTP layer and routing workers
- **How:** `queue.Queue()` with blocking get/put
- **Why:** Handles bursts of requests; workers process at their own pace

```python
routing_queue = queue.Queue(maxsize=100)

# Producer (HTTP handler)
routing_queue.put(request)

# Consumer (routing worker)
request = routing_queue.get()  # Blocks until available
```

### Traffic Report Queue
- **What:** Thread-safe queue between car simulators and traffic workers
- **How:** `queue.Queue()` with blocking get/put
- **Why:** Cars produce reports faster than processing; queue absorbs bursts

---

## 6. Database Write Concurrency

### Async Write Queue
- **What:** Database writes happen in background thread
- **How:** Dedicated writer thread consuming from write queue
- **Why:** Don't block main request threads on slow DB operations
- **Pattern:** Single-consumer background worker

```python
db_write_queue = queue.Queue()

def db_writer_thread():
    while True:
        operation = db_write_queue.get()
        mongo_collection.insert_one(operation)  # Slow, but doesn't block others
```

### Batch Writes
- **What:** Collect multiple writes, execute as batch
- **How:** Writer thread batches items, uses `insert_many()`
- **Why:** Reduces DB round-trips, improves throughput

---

## 7. ML Prediction Concurrency

### Parallel Edge Prediction
- **What:** Predict future traffic for multiple edges simultaneously
- **How:** `ThreadPoolExecutor` for batch predictions
- **Why:** When computing route ETA, predict all edges in path at once

```python
def predict_route_traffic(path_edges):
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {executor.submit(predict_edge, e): e for e in path_edges}
        predictions = {futures[f]: f.result() for f in as_completed(futures)}
    return predictions
```

### Prediction Cache with TTL
- **What:** Cache predictions to avoid redundant computation
- **How:** Thread-safe dict with timestamps
- **Why:** Same edge predicted by multiple routes; cache reduces load

---

## 8. Flask Server Concurrency

### Threaded Request Handling
- **What:** Flask handles multiple HTTP requests concurrently
- **How:** `app.run(threaded=True)` or production server (gunicorn)
- **Why:** Multiple users/cars making requests simultaneously

---

## Summary Table

| Component | Concurrency Mechanism | Workers | Pattern |
|-----------|----------------------|---------|---------|
| Routing Service | ThreadPoolExecutor | 4 | Producer-Consumer |
| Traffic Ingestion | ThreadPoolExecutor | 4 | Producer-Consumer |
| Edge Updates | Per-edge Lock | N/A | Fine-grained locking |
| Graph Reads | RLock (reader-writer) | N/A | Multiple readers |
| Car Simulation | ThreadPoolExecutor | 10 | Embarrassingly parallel |
| Request Queues | queue.Queue | N/A | Producer-Consumer |
| DB Writes | Background thread | 1 | Async batch writer |
| ML Prediction | ThreadPoolExecutor | 4 | Parallel batch |
| Flask HTTP | threaded=True | configurable | Thread-per-request |

---

## Thread Safety Checklist

- [ ] All shared data structures protected by locks
- [ ] No race conditions in EMA updates (per-edge locks)
- [ ] Queue operations are atomic (using queue.Queue)
- [ ] Graph structure read-only after initialization (or use RLock)
- [ ] Database client created once, reused (pymongo is thread-safe)
- [ ] ThreadPoolExecutor properly shutdown on exit

---

## Concurrency Experiments (for Report)

1. **Routing throughput test:**
   - Send 100 route requests
   - Measure total time with 1, 2, 4, 8 worker threads
   - Plot speedup graph

2. **Traffic ingestion throughput test:**
   - Send 1000 traffic reports
   - Measure total time with 1, 2, 4, 8 worker threads
   - Plot speedup graph

3. **Contention test:**
   - Measure lock wait times
   - Compare global lock vs per-edge locks
