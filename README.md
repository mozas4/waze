# 🚗 Waze Prototype - Week 1

## Course: Parallel & Concurrent Programming
## Week 1: Core Infrastructure & Graph System

---

## 📋 Project Overview

This is the first week of our Waze navigation system prototype. We're starting with the core infrastructure:

- **Random road network** generation using NetworkX
- **Thread-safe graph manager** with per-edge locks
- **Basic concurrency patterns**

## ⚡ Week 1 Concurrency Features

| Component | Concurrency Pattern | Description |
|-----------|---------------------|-------------|
| **Graph Manager** | Per-edge `Lock` | Fine-grained locking for thread-safe updates |
| **Graph Manager** | `RLock` | Structure lock for read operations |

## 🚀 Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Run the Demo

```bash
python main.py
```

## 📁 Project Structure

```
waze/
├── main.py              # Entry point - Week 1 demo
├── config.py            # Configuration constants
├── requirements.txt     # Dependencies
├── graph/
│   ├── random_graph.py  # ✅ Random graph generator
│   └── graph_manager.py # ✅ Thread-safe graph manager
├── server/              # (Coming in Week 2)
├── simulation/          # (Coming in Week 2)
├── database/            # (Coming in Week 2)
└── ml/                  # (Coming in Week 3)
```

## 🎯 Week 1 Deliverables

### ✅ Completed
- [x] Random graph generation (Watts-Strogatz model)
- [x] Thread-safe graph manager
- [x] Per-edge fine-grained locks
- [x] Concurrent read/write operations demo

### 🔜 Coming Next (Week 2)
- [ ] Routing service with Dijkstra
- [ ] Traffic service with EMA updates
- [ ] Flask server with API endpoints

## 🔧 Technical Details

### Graph Generation
We use the **Watts-Strogatz model** to generate realistic road networks:
- Creates small-world topology (realistic street connectivity)
- Adds lat/lon coordinates to each node
- Calculates distance and travel time for each edge

### Thread Safety
The `GraphManager` uses **fine-grained locking**:
- **Per-edge locks**: Each edge has its own `Lock` for updates
- **Structure lock**: `RLock` protects graph structure during reads
- **No global lock**: Multiple edges can be updated simultaneously

## 📚 Concurrency Concepts (Week 1)

1. **Fine-grained locking** - Locks at edge level, not graph level
2. **Critical section protection** - Safe concurrent access
3. **Reader-writer pattern** - RLock for structure, Lock for edges

---

*Week 1 of 4 - More features coming soon!*
