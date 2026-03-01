#include "server/adaptive_dijkstra.hpp"
#include <chrono>
#include <algorithm>
#include <unordered_set>

namespace waze {
namespace server {

AdaptiveDijkstra::AdaptiveDijkstra(const graph::GraphManager& graph, size_t num_threads)
    : graph_(graph)
    , parallel_threshold_(config::PARALLEL_THRESHOLD)
{
    if (num_threads > 0) {
        thread_pool_ = std::make_unique<ThreadPool>(num_threads);
    }
}

void AdaptiveDijkstra::set_parallel_threshold(size_t threshold) {
    parallel_threshold_ = threshold;
}

PathResult AdaptiveDijkstra::find_path(int source, int destination) {
    auto start_time = std::chrono::high_resolution_clock::now();
    
    PathResult result;
    
    // Validate nodes exist
    if (!graph_.has_node(source) || !graph_.has_node(destination)) {
        result.found = false;
        return result;
    }

    // Special case: source == destination
    if (source == destination) {
        result.path = {source};
        result.total_time = 0.0;
        result.found = true;
        result.nodes_visited = 1;
        return result;
    }

    std::unordered_map<int, double> distances;
    std::unordered_map<int, int> predecessors;

    // Run Dijkstra until we reach destination
    dijkstra_core(
        source,
        [destination](int node) { return node == destination; },
        distances,
        predecessors
    );

    // Check if destination was reached
    if (distances.find(destination) != distances.end() && 
        distances[destination] < std::numeric_limits<double>::infinity()) {
        result.path = reconstruct_path(source, destination, predecessors);
        result.total_time = distances[destination];
        result.found = true;
    } else {
        result.found = false;
    }

    result.nodes_visited = last_nodes_visited_;

    auto end_time = std::chrono::high_resolution_clock::now();
    result.computation_time_ms = std::chrono::duration<double, std::milli>(end_time - start_time).count();
    last_computation_time_ = result.computation_time_ms;

    return result;
}

std::vector<PathResult> AdaptiveDijkstra::find_paths(int source, const std::vector<int>& destinations) {
    auto start_time = std::chrono::high_resolution_clock::now();
    
    std::vector<PathResult> results(destinations.size());

    // Validate source exists
    if (!graph_.has_node(source)) {
        return results;
    }

    // Track which destinations we've found
    std::unordered_set<int> remaining_dests(destinations.begin(), destinations.end());
    
    std::unordered_map<int, double> distances;
    std::unordered_map<int, int> predecessors;

    // Run Dijkstra until all destinations found or graph exhausted
    dijkstra_core(
        source,
        [&remaining_dests](int node) {
            remaining_dests.erase(node);
            return remaining_dests.empty();
        },
        distances,
        predecessors
    );

    // Build results for each destination
    for (size_t i = 0; i < destinations.size(); ++i) {
        int dest = destinations[i];
        
        if (source == dest) {
            results[i].path = {source};
            results[i].total_time = 0.0;
            results[i].found = true;
        } else if (distances.find(dest) != distances.end() &&
                   distances[dest] < std::numeric_limits<double>::infinity()) {
            results[i].path = reconstruct_path(source, dest, predecessors);
            results[i].total_time = distances[dest];
            results[i].found = true;
        }
        results[i].nodes_visited = last_nodes_visited_;
    }

    auto end_time = std::chrono::high_resolution_clock::now();
    double time_ms = std::chrono::duration<double, std::milli>(end_time - start_time).count();
    last_computation_time_ = time_ms;

    for (auto& r : results) {
        r.computation_time_ms = time_ms;
    }

    return results;
}

std::unordered_map<int, double> AdaptiveDijkstra::get_all_distances(int source) {
    std::unordered_map<int, double> distances;
    std::unordered_map<int, int> predecessors;

    if (!graph_.has_node(source)) {
        return distances;
    }

    // Run until graph exhausted (never stop early)
    dijkstra_core(
        source,
        [](int) { return false; },
        distances,
        predecessors
    );

    return distances;
}

void AdaptiveDijkstra::dijkstra_core(
    int source,
    const std::function<bool(int)>& stop_condition,
    std::unordered_map<int, double>& distances,
    std::unordered_map<int, int>& predecessors
) {
    // Priority queue: (distance, node)
    std::priority_queue<PQEntry, std::vector<PQEntry>, std::greater<PQEntry>> pq;

    // Per-node locks for thread-safe distance updates
    std::unordered_map<int, std::mutex> distance_locks;

    // Initialize
    distances[source] = 0.0;
    pq.push({0.0, source});

    size_t nodes_visited = 0;

    while (!pq.empty()) {
        auto [current_dist, current] = pq.top();
        pq.pop();

        // Skip if we've already found a better path
        {
            auto it = distances.find(current);
            if (it != distances.end() && current_dist > it->second) {
                continue;
            }
        }

        ++nodes_visited;

        // Check stop condition
        if (stop_condition(current)) {
            last_nodes_visited_ = nodes_visited;
            return;
        }

        // Get neighbors
        auto neighbors = graph_.get_neighbors(current);

        // Decide whether to use parallel or sequential relaxation
        std::vector<RelaxResult> relaxed;
        
        if (thread_pool_ && neighbors.size() >= parallel_threshold_) {
            relaxed = relax_parallel(current, current_dist, neighbors, distances, distance_locks);
        } else {
            relaxed = relax_sequential(current, current_dist, neighbors, distances, distance_locks);
        }

        // Add improved nodes to priority queue
        for (const auto& r : relaxed) {
            if (r.improved) {
                predecessors[r.node] = current;
                pq.push({r.distance, r.node});
            }
        }
    }

    last_nodes_visited_ = nodes_visited;
}

std::vector<RelaxResult> AdaptiveDijkstra::relax_sequential(
    int current,
    double current_dist,
    const std::vector<std::pair<int, graph::EdgeData>>& neighbors,
    std::unordered_map<int, double>& distances,
    std::unordered_map<int, std::mutex>& distance_locks
) {
    std::vector<RelaxResult> results;
    results.reserve(neighbors.size());

    for (const auto& [neighbor, edge] : neighbors) {
        double new_dist = current_dist + edge.current_time;
        
        // Lock this node's distance for safe update
        std::lock_guard lock(distance_locks[neighbor]);

        auto it = distances.find(neighbor);
        if (it == distances.end() || new_dist < it->second) {
            distances[neighbor] = new_dist;
            results.emplace_back(neighbor, new_dist, true);
        } else {
            results.emplace_back(neighbor, new_dist, false);
        }
    }

    return results;
}

std::vector<RelaxResult> AdaptiveDijkstra::relax_parallel(
    int current,
    double current_dist,
    const std::vector<std::pair<int, graph::EdgeData>>& neighbors,
    std::unordered_map<int, double>& distances,
    std::unordered_map<int, std::mutex>& distance_locks
) {
    std::vector<std::future<RelaxResult>> futures;
    futures.reserve(neighbors.size());

    for (const auto& [neighbor, edge] : neighbors) {
        futures.push_back(thread_pool_->submit(
            [&, neighbor, edge_time = edge.current_time]() -> RelaxResult {
                double new_dist = current_dist + edge_time;

                // Lock this node's distance for safe update
                std::lock_guard lock(distance_locks[neighbor]);

                auto it = distances.find(neighbor);
                if (it == distances.end() || new_dist < it->second) {
                    distances[neighbor] = new_dist;
                    return RelaxResult(neighbor, new_dist, true);
                }
                return RelaxResult(neighbor, new_dist, false);
            }
        ));
    }

    std::vector<RelaxResult> results;
    results.reserve(futures.size());

    for (auto& future : futures) {
        results.push_back(future.get());
    }

    return results;
}

std::vector<int> AdaptiveDijkstra::reconstruct_path(
    int source,
    int destination,
    const std::unordered_map<int, int>& predecessors
) {
    std::vector<int> path;
    int current = destination;

    while (current != source) {
        path.push_back(current);
        auto it = predecessors.find(current);
        if (it == predecessors.end()) {
            return {};  // Path broken
        }
        current = it->second;
    }
    path.push_back(source);

    std::reverse(path.begin(), path.end());
    return path;
}

} // namespace server
} // namespace waze
