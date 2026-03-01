#pragma once

#include <cstddef>
#include <string>

namespace waze {
namespace config {

// ============================================================================
// Thread Pool Configuration
// ============================================================================

// Maximum number of worker threads in the global thread pool
constexpr size_t MAX_WORKERS = 4;

// Default number of worker threads for route computation
constexpr size_t DEFAULT_ROUTE_WORKERS = 2;

// Queue size for pending tasks
constexpr size_t TASK_QUEUE_SIZE = 100;

// ============================================================================
// Graph Configuration
// ============================================================================

// Default number of nodes for random graph generation
constexpr size_t DEFAULT_NUM_NODES = 100;

// Number of nearest neighbors for Watts-Strogatz model (k parameter)
constexpr size_t WATTS_STROGATZ_K = 4;

// Rewiring probability for Watts-Strogatz model (beta parameter)
constexpr double WATTS_STROGATZ_BETA = 0.3;

// Default base travel time for edges (in seconds)
constexpr double DEFAULT_BASE_TIME = 60.0;

// Minimum travel time for edges (in seconds)
constexpr double MIN_TRAVEL_TIME = 10.0;

// Maximum travel time for edges (in seconds)
constexpr double MAX_TRAVEL_TIME = 300.0;

// ============================================================================
// Traffic Update Configuration
// ============================================================================

// Exponential Moving Average alpha for traffic updates
// Higher values give more weight to recent observations
constexpr double EMA_ALPHA = 0.3;

// Traffic congestion multiplier range
constexpr double MIN_TRAFFIC_MULTIPLIER = 1.0;
constexpr double MAX_TRAFFIC_MULTIPLIER = 5.0;

// ============================================================================
// Adaptive Dijkstra Configuration
// ============================================================================

// Threshold for switching from sequential to parallel neighbor processing
// If a node has >= this many neighbors, use parallel processing
constexpr size_t PARALLEL_THRESHOLD = 50;

// Number of threads for parallel neighbor relaxation
constexpr size_t DIJKSTRA_THREAD_POOL_SIZE = 4;

// ============================================================================
// JSON Storage Configuration
// ============================================================================

// Default path for JSON storage file (relative to project root)
inline const std::string DEFAULT_STORAGE_PATH = "data/storage.json";

// Auto-flush interval in seconds (0 = disabled)
constexpr size_t AUTO_FLUSH_INTERVAL_SECONDS = 30;

// Maximum in-memory cache size before forcing a flush
constexpr size_t MAX_CACHE_SIZE_MB = 100;

// ============================================================================
// Server Configuration
// ============================================================================

// Default server port
constexpr int DEFAULT_PORT = 5000;

// Maximum concurrent requests
constexpr size_t MAX_CONCURRENT_REQUESTS = 100;

} // namespace config
} // namespace waze
