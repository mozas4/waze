# 🚗 Waze Prototype – Adaptive Parallel Routing & Simulation

Navigation prototype demonstrating adaptive parallel Dijkstra routing, concurrent car simulation, and a thread-safe traffic graph, with an optional C++ (pybind11) backend.

## Features
- Adaptive Concurrent Dijkstra: workload-aware switch between sequential and thread-pooled neighbor relaxation; threshold currently set to 5 neighbors.
- Thread-safe graph manager: per-edge locks, EMA travel-time updates, batch parallel updates.
- Car simulation: parallel path computation and per-car step updates; traffic-aware rerouting support.
- Traffic ingestion: producer–consumer queue to apply traffic reports without blocking.
- Real map option: cached OpenStreetMap Ramat Gan graph loader.

## Quick Start
1) Activate venv and install deps:
```bash
pip install -r requirements.txt
```
2) (Optional) Warm cache for Ramat Gan graph:
```bash
python - <<"PY"
from graph.ramat_gan_graph import load_ramat_gan_graph
load_ramat_gan_graph(use_cache=True)
PY
```
3) Run the server or CLI:
- CLI demo: `python main.py`
- Flask server (Python path): `python run_server.py`

## Key Config (config.py)
- ROUTING_WORKERS=4
- SIMULATION_WORKERS=10
- THRESHOLD=5 (neighbors)
- EMA_ALPHA, queue sizes, etc.

## Benchmarks (routing-only, cached Ramat Gan, 100 routes)
- Serial (threshold=1e9, workers=1): total ~3.89 s; median ~30 ms.
- Parallel (threshold=5, workers=4): total ~2.93 s; median ~23 ms.
- Threshold <=3 causes heavy overhead; keep threshold in 5–10 on this graph.

## Repo
https://github.com/mozas4/waze
