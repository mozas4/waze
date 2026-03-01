#include "graph/graph_manager.hpp"
#include <nlohmann/json.hpp>
#include <random>
#include <algorithm>
#include <sstream>

namespace waze {
namespace graph {

using json = nlohmann::json;

GraphManager::GraphManager() = default;

// ============================================================================
// Node Operations
// ============================================================================

bool GraphManager::add_node(int node_id, const NodeData& data) {
    std::unique_lock lock(structure_mutex_);
    
    if (nodes_.find(node_id) != nodes_.end()) {
        return false;  // Node already exists
    }

    nodes_[node_id] = data;
    adjacency_[node_id] = {};  // Initialize empty adjacency list
    return true;
}

bool GraphManager::remove_node(int node_id) {
    std::unique_lock lock(structure_mutex_);

    auto it = nodes_.find(node_id);
    if (it == nodes_.end()) {
        return false;
    }

    // Remove all edges from this node
    adjacency_.erase(node_id);

    // Remove all edges to this node
    for (auto& [id, neighbors] : adjacency_) {
        neighbors.erase(
            std::remove_if(neighbors.begin(), neighbors.end(),
                [node_id](const auto& p) { return p.first == node_id; }),
            neighbors.end()
        );
    }

    // Remove edge locks for this node
    {
        std::lock_guard edge_lock(edge_locks_mutex_);
        for (auto it = edge_locks_.begin(); it != edge_locks_.end(); ) {
            if (it->first.first == node_id || it->first.second == node_id) {
                it = edge_locks_.erase(it);
            } else {
                ++it;
            }
        }
    }

    nodes_.erase(it);
    return true;
}

bool GraphManager::has_node(int node_id) const {
    std::shared_lock lock(structure_mutex_);
    return nodes_.find(node_id) != nodes_.end();
}

std::optional<NodeData> GraphManager::get_node(int node_id) const {
    std::shared_lock lock(structure_mutex_);
    auto it = nodes_.find(node_id);
    if (it != nodes_.end()) {
        return it->second;
    }
    return std::nullopt;
}

std::vector<int> GraphManager::get_nodes() const {
    std::shared_lock lock(structure_mutex_);
    std::vector<int> result;
    result.reserve(nodes_.size());
    for (const auto& [id, _] : nodes_) {
        result.push_back(id);
    }
    return result;
}

size_t GraphManager::node_count() const {
    std::shared_lock lock(structure_mutex_);
    return nodes_.size();
}

// ============================================================================
// Edge Operations
// ============================================================================

bool GraphManager::add_edge(int from, int to, const EdgeData& data, bool bidirectional) {
    std::unique_lock lock(structure_mutex_);

    // Check that both nodes exist
    if (nodes_.find(from) == nodes_.end() || nodes_.find(to) == nodes_.end()) {
        return false;
    }

    // Add edge from -> to
    auto& neighbors = adjacency_[from];
    
    // Check if edge already exists
    for (auto& [neighbor, edge_data] : neighbors) {
        if (neighbor == to) {
            edge_data = data;  // Update existing edge
            if (bidirectional) {
                // Also update reverse edge
                for (auto& [rev_neighbor, rev_data] : adjacency_[to]) {
                    if (rev_neighbor == from) {
                        rev_data = data;
                        break;
                    }
                }
            }
            return true;
        }
    }

    neighbors.emplace_back(to, data);

    if (bidirectional) {
        adjacency_[to].emplace_back(from, data);
    }

    return true;
}

bool GraphManager::remove_edge(int from, int to, bool bidirectional) {
    std::unique_lock lock(structure_mutex_);

    auto it = adjacency_.find(from);
    if (it == adjacency_.end()) {
        return false;
    }

    auto& neighbors = it->second;
    auto edge_it = std::find_if(neighbors.begin(), neighbors.end(),
        [to](const auto& p) { return p.first == to; });

    if (edge_it == neighbors.end()) {
        return false;
    }

    neighbors.erase(edge_it);

    // Remove edge lock
    {
        std::lock_guard edge_lock(edge_locks_mutex_);
        edge_locks_.erase({from, to});
    }

    if (bidirectional) {
        auto rev_it = adjacency_.find(to);
        if (rev_it != adjacency_.end()) {
            auto& rev_neighbors = rev_it->second;
            rev_neighbors.erase(
                std::remove_if(rev_neighbors.begin(), rev_neighbors.end(),
                    [from](const auto& p) { return p.first == from; }),
                rev_neighbors.end()
            );
        }
        {
            std::lock_guard edge_lock(edge_locks_mutex_);
            edge_locks_.erase({to, from});
        }
    }

    return true;
}

bool GraphManager::has_edge(int from, int to) const {
    std::shared_lock lock(structure_mutex_);
    return find_edge_internal(from, to) != nullptr;
}

std::optional<EdgeData> GraphManager::get_edge(int from, int to) const {
    std::shared_lock lock(structure_mutex_);
    const EdgeData* ptr = find_edge_internal(from, to);
    if (ptr) {
        return *ptr;
    }
    return std::nullopt;
}

std::vector<std::pair<int, EdgeData>> GraphManager::get_neighbors(int node_id) const {
    std::shared_lock lock(structure_mutex_);
    auto it = adjacency_.find(node_id);
    if (it != adjacency_.end()) {
        return it->second;
    }
    return {};
}

size_t GraphManager::edge_count() const {
    std::shared_lock lock(structure_mutex_);
    size_t count = 0;
    for (const auto& [_, neighbors] : adjacency_) {
        count += neighbors.size();
    }
    return count / 2;  // Bidirectional edges are counted twice
}

// ============================================================================
// Traffic Updates
// ============================================================================

bool GraphManager::update_traffic(int from, int to, double observed_time, double alpha) {
    // Get the edge mutex for fine-grained locking
    std::mutex& edge_mutex = get_edge_mutex(from, to);
    std::lock_guard edge_lock(edge_mutex);

    // Now get shared lock on structure
    std::shared_lock structure_lock(structure_mutex_);

    EdgeData* edge = const_cast<GraphManager*>(this)->find_edge_internal(from, to);
    if (!edge) {
        return false;
    }

    // EMA update: new_time = alpha * observed + (1 - alpha) * current
    edge->current_time = alpha * observed_time + (1.0 - alpha) * edge->current_time;
    
    // Clamp to reasonable bounds
    edge->current_time = std::max(config::MIN_TRAVEL_TIME, 
                         std::min(config::MAX_TRAVEL_TIME, edge->current_time));

    // Update traffic multiplier
    edge->traffic_multiplier = edge->current_time / edge->base_time;
    edge->traffic_multiplier = std::max(config::MIN_TRAFFIC_MULTIPLIER,
                               std::min(config::MAX_TRAFFIC_MULTIPLIER, edge->traffic_multiplier));

    return true;
}

void GraphManager::batch_update_traffic(
    const std::vector<std::tuple<int, int, double>>& updates, double alpha) 
{
    for (const auto& [from, to, time] : updates) {
        update_traffic(from, to, time, alpha);
    }
}

void GraphManager::reset_traffic() {
    std::unique_lock lock(structure_mutex_);
    
    for (auto& [_, neighbors] : adjacency_) {
        for (auto& [__, edge] : neighbors) {
            edge.current_time = edge.base_time;
            edge.traffic_multiplier = 1.0;
        }
    }
}

// ============================================================================
// Graph I/O
// ============================================================================

std::string GraphManager::to_json() const {
    std::shared_lock lock(structure_mutex_);

    json j;
    
    // Export nodes
    json nodes_json = json::object();
    for (const auto& [id, data] : nodes_) {
        nodes_json[std::to_string(id)] = {
            {"x", data.x},
            {"y", data.y},
            {"name", data.name}
        };
    }
    j["nodes"] = nodes_json;

    // Export edges
    json edges_json = json::array();
    for (const auto& [from, neighbors] : adjacency_) {
        for (const auto& [to, data] : neighbors) {
            // Only export one direction of bidirectional edges
            if (from < to) {
                edges_json.push_back({
                    {"from", from},
                    {"to", to},
                    {"base_time", data.base_time},
                    {"current_time", data.current_time},
                    {"traffic_multiplier", data.traffic_multiplier},
                    {"length", data.length},
                    {"road_name", data.road_name}
                });
            }
        }
    }
    j["edges"] = edges_json;

    return j.dump(2);
}

bool GraphManager::from_json(const std::string& json_str) {
    try {
        json j = json::parse(json_str);
        
        std::unique_lock lock(structure_mutex_);
        
        // Clear existing data
        nodes_.clear();
        adjacency_.clear();
        edge_locks_.clear();

        // Import nodes
        if (j.contains("nodes")) {
            for (auto& [id_str, data] : j["nodes"].items()) {
                int id = std::stoi(id_str);
                NodeData node_data;
                node_data.x = data.value("x", 0.0);
                node_data.y = data.value("y", 0.0);
                node_data.name = data.value("name", "");
                nodes_[id] = node_data;
                adjacency_[id] = {};
            }
        }

        // Import edges
        if (j.contains("edges")) {
            for (const auto& edge : j["edges"]) {
                int from = edge["from"];
                int to = edge["to"];
                EdgeData edge_data;
                edge_data.base_time = edge.value("base_time", config::DEFAULT_BASE_TIME);
                edge_data.current_time = edge.value("current_time", edge_data.base_time);
                edge_data.traffic_multiplier = edge.value("traffic_multiplier", 1.0);
                edge_data.length = edge.value("length", 100.0);
                edge_data.road_name = edge.value("road_name", "");

                adjacency_[from].emplace_back(to, edge_data);
                adjacency_[to].emplace_back(from, edge_data);
            }
        }

        return true;
    } catch (const std::exception& e) {
        return false;
    }
}

void GraphManager::clear() {
    std::unique_lock lock(structure_mutex_);
    nodes_.clear();
    adjacency_.clear();
    
    std::lock_guard edge_lock(edge_locks_mutex_);
    edge_locks_.clear();
}

// ============================================================================
// Utility
// ============================================================================

int GraphManager::get_random_node() const {
    std::shared_lock lock(structure_mutex_);
    if (nodes_.empty()) {
        return -1;
    }

    static thread_local std::mt19937 gen(std::random_device{}());
    std::uniform_int_distribution<size_t> dist(0, nodes_.size() - 1);
    
    auto it = nodes_.begin();
    std::advance(it, dist(gen));
    return it->first;
}

void GraphManager::for_each_edge(const std::function<void(int, int, const EdgeData&)>& func) const {
    std::shared_lock lock(structure_mutex_);
    for (const auto& [from, neighbors] : adjacency_) {
        for (const auto& [to, data] : neighbors) {
            if (from < to) {  // Only call once per bidirectional edge
                func(from, to, data);
            }
        }
    }
}

// ============================================================================
// Private Helpers
// ============================================================================

std::mutex& GraphManager::get_edge_mutex(int from, int to) const {
    EdgeKey key = {std::min(from, to), std::max(from, to)};
    
    std::lock_guard lock(edge_locks_mutex_);
    auto it = edge_locks_.find(key);
    if (it == edge_locks_.end()) {
        auto [inserted, _] = edge_locks_.emplace(key, std::make_unique<std::mutex>());
        return *inserted->second;
    }
    return *it->second;
}

EdgeData* GraphManager::find_edge_internal(int from, int to) {
    auto it = adjacency_.find(from);
    if (it == adjacency_.end()) {
        return nullptr;
    }

    for (auto& [neighbor, data] : it->second) {
        if (neighbor == to) {
            return &data;
        }
    }
    return nullptr;
}

const EdgeData* GraphManager::find_edge_internal(int from, int to) const {
    auto it = adjacency_.find(from);
    if (it == adjacency_.end()) {
        return nullptr;
    }

    for (const auto& [neighbor, data] : it->second) {
        if (neighbor == to) {
            return &data;
        }
    }
    return nullptr;
}

} // namespace graph
} // namespace waze
