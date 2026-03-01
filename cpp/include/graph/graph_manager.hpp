#pragma once

#include <vector>
#include <unordered_map>
#include <shared_mutex>
#include <mutex>
#include <optional>
#include <string>
#include <functional>
#include <cmath>

#include "config.hpp"

namespace waze {
namespace graph {

/**
 * @brief Edge data containing travel time and traffic information
 */
struct EdgeData {
    double base_time;           // Base travel time without traffic (seconds)
    double current_time;        // Current travel time with traffic (seconds)
    double traffic_multiplier;  // Traffic congestion factor (1.0 = no traffic)
    double length;              // Edge length in meters (for visualization)
    std::string road_name;      // Optional road name

    EdgeData()
        : base_time(config::DEFAULT_BASE_TIME)
        , current_time(config::DEFAULT_BASE_TIME)
        , traffic_multiplier(1.0)
        , length(100.0)
        , road_name("")
    {}

    EdgeData(double base, double length_m = 100.0, const std::string& name = "")
        : base_time(base)
        , current_time(base)
        , traffic_multiplier(1.0)
        , length(length_m)
        , road_name(name)
    {}
};

/**
 * @brief Node data containing position and metadata
 */
struct NodeData {
    double x;           // X coordinate (or longitude)
    double y;           // Y coordinate (or latitude)
    std::string name;   // Optional node name

    NodeData() : x(0.0), y(0.0), name("") {}
    NodeData(double x_, double y_, const std::string& n = "")
        : x(x_), y(y_), name(n) {}
};

/**
 * @brief Hash function for edge keys (pair of node IDs)
 */
struct EdgeKeyHash {
    size_t operator()(const std::pair<int, int>& key) const {
        return std::hash<int>()(key.first) ^ (std::hash<int>()(key.second) << 16);
    }
};

using EdgeKey = std::pair<int, int>;
using AdjacencyList = std::unordered_map<int, std::vector<std::pair<int, EdgeData>>>;

/**
 * @brief Thread-safe graph manager with fine-grained locking.
 * 
 * Features:
 * - std::shared_mutex for structure access (read-many/write-one)
 * - Per-edge mutexes for traffic updates (allows concurrent updates on different edges)
 * - EMA-based traffic smoothing
 * - Bidirectional edge support
 */
class GraphManager {
public:
    GraphManager();
    ~GraphManager() = default;

    // Disable copy
    GraphManager(const GraphManager&) = delete;
    GraphManager& operator=(const GraphManager&) = delete;

    // ========================================================================
    // Node Operations
    // ========================================================================

    /**
     * @brief Add a node to the graph
     * 
     * @param node_id Unique node identifier
     * @param data Node metadata
     * @return true if node was added (false if already exists)
     */
    bool add_node(int node_id, const NodeData& data = NodeData());

    /**
     * @brief Remove a node and all its edges
     * 
     * @param node_id Node to remove
     * @return true if node was removed
     */
    bool remove_node(int node_id);

    /**
     * @brief Check if a node exists
     */
    bool has_node(int node_id) const;

    /**
     * @brief Get node data
     * 
     * @param node_id Node identifier
     * @return std::optional<NodeData> Node data or nullopt if not found
     */
    std::optional<NodeData> get_node(int node_id) const;

    /**
     * @brief Get all node IDs
     */
    std::vector<int> get_nodes() const;

    /**
     * @brief Get number of nodes
     */
    size_t node_count() const;

    // ========================================================================
    // Edge Operations
    // ========================================================================

    /**
     * @brief Add an edge between two nodes
     * 
     * @param from Source node
     * @param to Target node
     * @param data Edge data
     * @param bidirectional If true, also add reverse edge
     * @return true if edge was added
     */
    bool add_edge(int from, int to, const EdgeData& data = EdgeData(), bool bidirectional = true);

    /**
     * @brief Remove an edge
     * 
     * @param from Source node
     * @param to Target node
     * @param bidirectional If true, also remove reverse edge
     * @return true if edge was removed
     */
    bool remove_edge(int from, int to, bool bidirectional = true);

    /**
     * @brief Check if an edge exists
     */
    bool has_edge(int from, int to) const;

    /**
     * @brief Get edge data
     * 
     * @return std::optional<EdgeData> Edge data or nullopt if not found
     */
    std::optional<EdgeData> get_edge(int from, int to) const;

    /**
     * @brief Get all neighbors of a node
     * 
     * @param node_id Node identifier
     * @return std::vector<std::pair<int, EdgeData>> List of (neighbor_id, edge_data)
     */
    std::vector<std::pair<int, EdgeData>> get_neighbors(int node_id) const;

    /**
     * @brief Get number of edges
     */
    size_t edge_count() const;

    // ========================================================================
    // Traffic Updates (Fine-grained locking)
    // ========================================================================

    /**
     * @brief Update traffic on an edge using EMA smoothing
     * 
     * Thread-safe: Uses per-edge locks for concurrent updates
     * 
     * @param from Source node
     * @param to Target node
     * @param observed_time Observed travel time
     * @param alpha EMA alpha (default from config)
     * @return true if edge was updated
     */
    bool update_traffic(int from, int to, double observed_time, 
                        double alpha = config::EMA_ALPHA);

    /**
     * @brief Update traffic on multiple edges atomically
     * 
     * @param updates Vector of (from, to, observed_time)
     * @param alpha EMA alpha
     */
    void batch_update_traffic(const std::vector<std::tuple<int, int, double>>& updates,
                              double alpha = config::EMA_ALPHA);

    /**
     * @brief Reset all edges to base traffic
     */
    void reset_traffic();

    // ========================================================================
    // Graph I/O
    // ========================================================================

    /**
     * @brief Export graph to JSON
     */
    std::string to_json() const;

    /**
     * @brief Import graph from JSON
     * 
     * @param json_str JSON string
     * @return true if successful
     */
    bool from_json(const std::string& json_str);

    /**
     * @brief Clear the entire graph
     */
    void clear();

    // ========================================================================
    // Utility
    // ========================================================================

    /**
     * @brief Get a random node ID
     * 
     * @return int Random node ID, or -1 if graph is empty
     */
    int get_random_node() const;

    /**
     * @brief Apply a function to all edges (read-only)
     */
    void for_each_edge(const std::function<void(int, int, const EdgeData&)>& func) const;

private:
    // Node storage
    std::unordered_map<int, NodeData> nodes_;
    
    // Adjacency list: node_id -> [(neighbor_id, edge_data), ...]
    AdjacencyList adjacency_;

    // Structure lock (for add/remove node/edge operations)
    mutable std::shared_mutex structure_mutex_;

    // Per-edge locks for traffic updates
    mutable std::unordered_map<EdgeKey, std::unique_ptr<std::mutex>, EdgeKeyHash> edge_locks_;
    mutable std::mutex edge_locks_mutex_;  // Protects edge_locks_ map itself

    /**
     * @brief Get or create mutex for an edge
     */
    std::mutex& get_edge_mutex(int from, int to) const;

    /**
     * @brief Find edge in adjacency list
     * 
     * @return Pointer to edge data or nullptr
     */
    EdgeData* find_edge_internal(int from, int to);
    const EdgeData* find_edge_internal(int from, int to) const;
};

} // namespace graph
} // namespace waze
