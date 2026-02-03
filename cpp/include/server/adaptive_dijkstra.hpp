#pragma once

#include <vector>
#include <queue>
#include <unordered_map>
#include <mutex>
#include <thread>
#include <future>
#include <atomic>
#include <limits>
#include <functional>
#include <condition_variable>

#include "graph/graph_manager.hpp"
#include "config.hpp"

namespace waze {
namespace server {

/**
 * @brief Result of a path finding operation
 */
struct PathResult {
    std::vector<int> path;      // Sequence of node IDs from source to destination
    double total_time;          // Total travel time
    bool found;                 // Whether a path was found
    size_t nodes_visited;       // Number of nodes visited during search
    double computation_time_ms; // Time taken to compute the path

    PathResult() 
        : total_time(std::numeric_limits<double>::infinity())
        , found(false)
        , nodes_visited(0)
        , computation_time_ms(0.0) {}
};

/**
 * @brief Result of relaxing a single neighbor (used in parallel processing)
 */
struct RelaxResult {
    int node;           // Neighbor node ID
    double distance;    // New distance to this node
    bool improved;      // Whether this relaxation improved the distance

    RelaxResult() : node(-1), distance(std::numeric_limits<double>::infinity()), improved(false) {}
    RelaxResult(int n, double d, bool i) : node(n), distance(d), improved(i) {}
};

/**
 * @brief Simple thread pool for parallel neighbor relaxation
 */
class ThreadPool {
public:
    explicit ThreadPool(size_t num_threads);
    ~ThreadPool();

    // Submit a task and get a future for the result
    template<typename F, typename... Args>
    auto submit(F&& f, Args&&... args) -> std::future<decltype(f(args...))>;

    void shutdown();

private:
    std::vector<std::thread> workers_;
    std::queue<std::function<void()>> tasks_;
    std::mutex queue_mutex_;
    std::condition_variable condition_;
    std::atomic<bool> stop_{false};
};

/**
 * @brief Adaptive Dijkstra's algorithm with hybrid sequential/parallel processing.
 * 
 * Features:
 * - Sequential processing for nodes with few neighbors (< PARALLEL_THRESHOLD)
 * - Parallel neighbor relaxation for nodes with many neighbors
 * - Per-node distance locks for thread-safe updates
 * - Uses current traffic-weighted travel times
 * 
 * Based on the concurrent Dijkstra implementation from the Python version.
 */
class AdaptiveDijkstra {
public:
    /**
     * @brief Construct with reference to graph manager
     * 
     * @param graph Reference to the graph (must outlive this object)
     * @param num_threads Number of threads for parallel processing
     */
    explicit AdaptiveDijkstra(
        const graph::GraphManager& graph,
        size_t num_threads = config::DIJKSTRA_THREAD_POOL_SIZE
    );

    ~AdaptiveDijkstra() = default;

    // Disable copy
    AdaptiveDijkstra(const AdaptiveDijkstra&) = delete;
    AdaptiveDijkstra& operator=(const AdaptiveDijkstra&) = delete;

    /**
     * @brief Find shortest path from source to destination
     * 
     * @param source Source node ID
     * @param destination Destination node ID
     * @return PathResult Result containing path, distance, and statistics
     */
    PathResult find_path(int source, int destination);

    /**
     * @brief Find shortest paths from source to multiple destinations
     * 
     * More efficient than calling find_path multiple times as it
     * runs a single Dijkstra until all destinations are found.
     * 
     * @param source Source node ID
     * @param destinations List of destination node IDs
     * @return std::vector<PathResult> Results for each destination
     */
    std::vector<PathResult> find_paths(int source, const std::vector<int>& destinations);

    /**
     * @brief Get distance from source to all reachable nodes
     * 
     * @param source Source node ID
     * @return std::unordered_map<int, double> Map of node_id -> distance
     */
    std::unordered_map<int, double> get_all_distances(int source);

    /**
     * @brief Set the parallel processing threshold
     * 
     * @param threshold Number of neighbors above which parallel processing is used
     */
    void set_parallel_threshold(size_t threshold);

    /**
     * @brief Get statistics from last run
     */
    size_t get_last_nodes_visited() const { return last_nodes_visited_; }
    double get_last_computation_time() const { return last_computation_time_; }

private:
    const graph::GraphManager& graph_;
    std::unique_ptr<ThreadPool> thread_pool_;
    size_t parallel_threshold_;
    
    // Statistics
    std::atomic<size_t> last_nodes_visited_{0};
    std::atomic<double> last_computation_time_{0.0};

    /**
     * @brief Priority queue entry
     */
    struct PQEntry {
        double distance;
        int node;

        bool operator>(const PQEntry& other) const {
            return distance > other.distance;
        }
    };

    /**
     * @brief Core Dijkstra implementation
     * 
     * @param source Source node
     * @param stop_condition Function that returns true when we should stop
     * @param distances Output distances
     * @param predecessors Output predecessors for path reconstruction
     */
    void dijkstra_core(
        int source,
        const std::function<bool(int)>& stop_condition,
        std::unordered_map<int, double>& distances,
        std::unordered_map<int, int>& predecessors
    );

    /**
     * @brief Relax neighbors sequentially (for small neighbor count)
     */
    std::vector<RelaxResult> relax_sequential(
        int current,
        double current_dist,
        const std::vector<std::pair<int, graph::EdgeData>>& neighbors,
        std::unordered_map<int, double>& distances,
        std::unordered_map<int, std::mutex>& distance_locks
    );

    /**
     * @brief Relax neighbors in parallel (for large neighbor count)
     */
    std::vector<RelaxResult> relax_parallel(
        int current,
        double current_dist,
        const std::vector<std::pair<int, graph::EdgeData>>& neighbors,
        std::unordered_map<int, double>& distances,
        std::unordered_map<int, std::mutex>& distance_locks
    );

    /**
     * @brief Reconstruct path from predecessors map
     */
    std::vector<int> reconstruct_path(
        int source,
        int destination,
        const std::unordered_map<int, int>& predecessors
    );
};

// ============================================================================
// ThreadPool Implementation
// ============================================================================

inline ThreadPool::ThreadPool(size_t num_threads) {
    for (size_t i = 0; i < num_threads; ++i) {
        workers_.emplace_back([this] {
            while (true) {
                std::function<void()> task;
                {
                    std::unique_lock lock(queue_mutex_);
                    condition_.wait(lock, [this] {
                        return stop_ || !tasks_.empty();
                    });

                    if (stop_ && tasks_.empty()) {
                        return;
                    }

                    task = std::move(tasks_.front());
                    tasks_.pop();
                }
                task();
            }
        });
    }
}

inline ThreadPool::~ThreadPool() {
    shutdown();
}

template<typename F, typename... Args>
auto ThreadPool::submit(F&& f, Args&&... args) -> std::future<decltype(f(args...))> {
    using ReturnType = decltype(f(args...));
    
    auto task = std::make_shared<std::packaged_task<ReturnType()>>(
        std::bind(std::forward<F>(f), std::forward<Args>(args)...)
    );
    
    std::future<ReturnType> result = task->get_future();
    {
        std::unique_lock lock(queue_mutex_);
        if (stop_) {
            throw std::runtime_error("Cannot submit to stopped thread pool");
        }
        tasks_.emplace([task]() { (*task)(); });
    }
    condition_.notify_one();
    return result;
}

inline void ThreadPool::shutdown() {
    {
        std::unique_lock lock(queue_mutex_);
        stop_ = true;
    }
    condition_.notify_all();
    for (auto& worker : workers_) {
        if (worker.joinable()) {
            worker.join();
        }
    }
    workers_.clear();
}

} // namespace server
} // namespace waze
