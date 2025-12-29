# 🚗 Waze Prototype - Concurrent Navigation System

A simplified Waze navigation system demonstrating **parallel and concurrent programming** concepts in Python.

## 📋 Project Overview

This project simulates a navigation system with:
- **Random road network** (graph with nodes and edges)
- **Multiple cars** driving simultaneously
- **Real-time traffic updates** using car speed reports
- **Dijkstra's routing algorithm** for optimal paths
- **Neural network (MLPRegressor)** for traffic prediction
- **Web-based UI** with interactive map

## ⚡ Concurrency Features

| Component | Concurrency Pattern | Description |
|-----------|---------------------|-------------|
| **Flask Server** | `threaded=True` | Handles multiple HTTP requests concurrently |
| **Routing Service** | `ThreadPoolExecutor(4)` | Computes multiple routes in parallel |
| **Traffic Service** | `ThreadPoolExecutor(4)` | Processes traffic reports in parallel |
| **Car Simulator** | `ThreadPoolExecutor(10)` | Simulates all cars moving simultaneously |
| **Graph Manager** | Per-edge `Lock` | Fine-grained locking for thread-safe updates |
| **MongoDB Client** | Background writer thread | Async database writes with queue |
| **ML Predictor** | `ThreadPoolExecutor(4)` | Parallel batch predictions |

## 🚀 Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Run the Server

```bash
python main.py
```

### 3. Open Browser

Navigate to: **http://localhost:5000**

## 📖 How to Use

### Getting a Route

1. **Click on a node** (purple circle with number) → Sets as START
2. **Click another node** → Sets as DESTINATION
3. **Click "Get Route"** → Blue line shows optimal path

### Running Simulation

1. **Click "▶ Start"** → Cars begin moving
2. Watch traffic colors change:
   - 🟢 Green = Light traffic
   - 🟡 Yellow = Moderate traffic
   - 🟠 Orange = Heavy traffic
   - 🔴 Red = Severe congestion
3. **Click "⏹ Stop"** to pause
4. **Click "⏭ Step"** for manual steps

### Identifying Your Car

- **🚙 Green glowing car** = YOUR CAR (Car 0)
- **🚗 Regular cars** = Other simulated vehicles

## 🧠 Training the Neural Network

The ML model predicts traffic based on time of day:

```bash
python train_model.py
```

This will:
1. Run simulation to collect traffic patterns
2. Train MLPRegressor neural network
3. Save model to `ml/trained_model.pkl`

## 📁 Project Structure

```
project/
├── main.py                 # Entry point
├── config.py               # Configuration settings
├── requirements.txt        # Dependencies
├── train_model.py          # ML training script
├── graph/
│   ├── random_graph.py     # Graph generator
│   └── graph_manager.py    # Thread-safe graph (per-edge locks)
├── server/
│   ├── app.py              # Flask server (threaded)
│   ├── routing_service.py  # Dijkstra routing (ThreadPoolExecutor)
│   └── traffic_service.py  # EMA traffic updates (ThreadPoolExecutor)
├── simulation/
│   └── car_simulator.py    # Parallel car movement (ThreadPoolExecutor)
├── database/
│   └── mongo_client.py     # Async MongoDB (background writer)
├── ml/
│   └── traffic_predictor.py # Neural network (parallel predictions)
└── frontend/
    └── index.html          # Web UI with Leaflet.js
```

## 🔌 API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/health` | Health check |
| POST | `/api/route` | Get single route |
| POST | `/api/route/batch` | Get multiple routes (parallel) |
| POST | `/api/traffic/report` | Submit traffic report |
| POST | `/api/traffic/batch` | Submit multiple reports (parallel) |
| GET | `/api/traffic/status` | Get all traffic status |
| GET | `/api/graph/nodes` | Get all nodes |
| GET | `/api/graph/edges` | Get all edges with traffic |
| POST | `/api/simulation/start` | Start continuous simulation |
| POST | `/api/simulation/stop` | Stop simulation |
| POST | `/api/simulation/step` | Run N simulation steps |
| GET | `/api/simulation/cars` | Get car positions |
| GET | `/api/simulation/stats` | Get all statistics |

## ⚙️ Configuration

Edit `config.py` to adjust:

```python
NUM_NODES = 10              # Number of intersections
NUM_CARS = 5                # Number of simulated cars
ROUTING_WORKERS = 4         # Routing thread pool size
TRAFFIC_WORKERS = 4         # Traffic thread pool size
SIMULATION_WORKERS = 10     # Simulation thread pool size
EMA_ALPHA = 0.3             # Traffic smoothing factor
```

## 📊 How Traffic Updates Work

1. **Car drives** on an edge (road)
2. **Car reports speed** to Traffic Service
3. **EMA formula** updates travel time:
   ```
   new_time = α × reported_time + (1-α) × old_time
   ```
4. **Road color changes** based on traffic ratio
5. **Next routing request** uses updated times

## 🧪 Concurrency Concepts Demonstrated

1. **ThreadPoolExecutor** - Parallel task execution
2. **Fine-grained Locking** - Per-edge locks instead of global lock
3. **Producer-Consumer** - Queue-based request handling
4. **Background Workers** - Async database writes
5. **Thread-safe Caching** - TTL-based prediction cache
6. **Embarrassingly Parallel** - Independent car simulations

## 👥 Team

- Developed for: Parallel & Distributed Programming Course
- Team Size: 2 members
- Duration: 4 weeks

## 📝 License

This project is for educational purposes.
