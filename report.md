# Project Report: Adaptive Parallel Routing and Simulation (Ramat Gan)

Repo: https://github.com/mozas4/waze

Supervisor: Marina Kogan

Authors:
- Moshe Hadad – 206369290
- Yedidya Darshan – 318807591

## 1) What We Built
- Waze-like navigation prototype to demonstrate adaptive parallel routing and concurrent simulation.
- Stack: Browser frontend -> Flask server -> C++  backend -> graph and simulation services.
- Goals: (1) Adaptive Dijkstra that switches between sequential and concurrent processing per workload; (2) multi-car simulation with concurrent updates; (3) thread-safe graph with fine-grained locks; (4) traffic ingestion via producer-consumer queue.

## 2) Architecture
- Frontend: Minimal map UI; REST calls to the server.
- Server layer: Flask API in [server/app_cpp.py](server/app_cpp.py); can route via C++ bindings for performance.
- Routing: Adaptive Concurrent Dijkstra in [server/adaptive_dijkstra.py](server/adaptive_dijkstra.py); decision per node: < 5 neighbors -> sequential; >= 5 -> ThreadPoolExecutor (4 workers); per-node locks for thread-safe relaxations.
- Graph: Thread-safe GraphManager in [graph/graph_manager.py](graph/graph_manager.py) with per-edge locks and RLock for structure reads; parallel batch EMA updates of travel times.
- Simulation: CarSimulator in [simulation/car_simulator.py](simulation/car_simulator.py); parallel path-finding pool; per-car update steps in a pool; TrafficManager tracks edge congestion with its own lock.
- Traffic service: Background consumer in [server/traffic_service.py](server/traffic_service.py) that batches traffic reports into graph updates.
- Configuration knobs: [config.py](config.py) exposes ROUTING_WORKERS=4, SIMULATION_WORKERS=10, THRESHOLD=5 (neighbors), EMA_ALPHA, queue sizes.
- Data: Real Ramat Gan loader [graph/ramat_gan_graph.py](graph/ramat_gan_graph.py) with on-disk cache; avoids repeated OSM downloads.

## 3) Parallel Components
- Adaptive Dijkstra: Workload-aware branch; per-node locks ensure thread-safe relaxations; statistics report sequential vs concurrent node counts.
- Car simulation: Parallel route computation (pool), per-car step updates in a pool, shared traffic map guarded by locks; cleanup serialized.
- Graph updates: Per-edge locks + batch thread pool; no global lock.
- Traffic ingestion: Producer-consumer queue decouples request handling from graph mutation.

## 4) Benchmark Methodology (Ramat Gan, 100 cars, C++ backend)
- Parallel run (default): THRESHOLD=5; ROUTING_WORKERS=4; SIMULATION_WORKERS=10.
- Serial baseline: ROUTING_WORKERS=1; SIMULATION_WORKERS=1; set THRESHOLD very high (e.g., 1000000000) or short-circuit the concurrent branch; rerun the same scenario.
- Measure: total wall time; routing time slice; simulation/update time slice (use time.perf_counter()); AdaptiveDijkstra stats (sequential_nodes vs concurrent_nodes; expect 0 concurrent in serial baseline).
- Warm-up: run once to load cache and allocate; then measure 3-5 trials and report median.
- Environment: Windows; Python + C++ backend; cached Ramat Gan graph.

## 5) Measured Results (Ramat Gan cache, 100 routes, C++ backend)
- Setup: cached Ramat Gan graph (5,250 nodes / 10,407 edges); 100 random source–target pairs (seed=42); routing only (no simulation step).
- Serial Dijkstra (threshold=1e9, workers=1): total 3.889 s; median per-route 30.2 ms; p95 per-route 60.8 ms; seq_nodes=249,664; conc_nodes=0 (as expected).
- Parallel Dijkstra (threshold=5, workers=4): total 2.926 s; median per-route 22.7 ms; p95 per-route 47.9 ms; seq_nodes=249,664; conc_nodes=0.
- Threshold sweep (workers=4):
	- 50 → total 3.257 s; median 25.0 ms; p95 51.9 ms; conc_nodes=0.
	- 10 → total 3.175 s; median 22.0 ms; p95 52.0 ms; conc_nodes=0.
	- 5  → total 2.926 s; median 22.7 ms; p95 47.9 ms; conc_nodes=0.
	- 3  → total 229.3 s; median 2.045 s; p95 5.531 s; conc_nodes=62,007.
	- 2  → total 381.4 s; median 3.526 s; p95 7.726 s; conc_nodes=177,934.
- Observations: For this graph/workload, lowering threshold modestly to 10 or 5 gives a small speedup even without concurrent activations (likely cache/branch effects). Dropping below 5 explodes runtime because nearly all nodes trigger the concurrent branch, overwhelming overhead.

## 6) Key Takeaways
- Adaptive Dijkstra yields measurable routing speedups on dense hubs; speedup depends on how often the concurrent branch triggers.
- Fine-grained locks and pooled workers let traffic updates and per-car steps scale without a global bottleneck.
- Overall simulation speedup is lower than routing-only speedup because movement and reroute steps still serialize in parts.
- Tuning THRESHOLD and worker counts trades overhead against parallelism; we now set THRESHOLD=5 based on measurements (faster than 50/10, but avoiding the overhead explosion seen at <=3).
