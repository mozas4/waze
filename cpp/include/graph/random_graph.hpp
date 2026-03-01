#pragma once

#include "graph/graph_manager.hpp"
#include "config.hpp"
#include <random>
#include <cmath>

// Define M_PI for MSVC which doesn't define it by default
#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

namespace waze {
namespace graph {

/**
 * @brief Random graph generator using Watts-Strogatz small-world model.
 * 
 * Creates a graph with small-world properties:
 * - High clustering coefficient
 * - Short average path length
 * 
 * This is suitable for road networks which exhibit similar properties.
 */
class RandomGraph {
public:
    /**
     * @brief Generate a Watts-Strogatz small-world graph
     * 
     * @param manager GraphManager to populate
     * @param num_nodes Number of nodes
     * @param k Number of nearest neighbors for initial ring (must be even)
     * @param beta Rewiring probability (0 = regular ring, 1 = random)
     * @param seed Random seed (0 = random)
     */
    static void generate_watts_strogatz(
        GraphManager& manager,
        size_t num_nodes = config::DEFAULT_NUM_NODES,
        size_t k = config::WATTS_STROGATZ_K,
        double beta = config::WATTS_STROGATZ_BETA,
        unsigned int seed = 0
    );

    /**
     * @brief Generate a random grid graph (like city blocks)
     * 
     * @param manager GraphManager to populate
     * @param width Grid width
     * @param height Grid height
     * @param diagonal_connections Allow diagonal streets
     * @param seed Random seed (0 = random)
     */
    static void generate_grid(
        GraphManager& manager,
        size_t width,
        size_t height,
        bool diagonal_connections = false,
        unsigned int seed = 0
    );

    /**
     * @brief Generate random edge weights for existing graph
     * 
     * @param manager GraphManager with existing edges
     * @param min_time Minimum travel time
     * @param max_time Maximum travel time
     * @param seed Random seed (0 = random)
     */
    static void randomize_weights(
        GraphManager& manager,
        double min_time = config::MIN_TRAVEL_TIME,
        double max_time = config::MAX_TRAVEL_TIME,
        unsigned int seed = 0
    );

private:
    /**
     * @brief Calculate distance between two nodes (for edge length)
     */
    static double node_distance(const NodeData& a, const NodeData& b);
};

// ============================================================================
// Implementation
// ============================================================================

inline void RandomGraph::generate_watts_strogatz(
    GraphManager& manager,
    size_t num_nodes,
    size_t k,
    double beta,
    unsigned int seed
) {
    manager.clear();

    std::mt19937 gen(seed ? seed : std::random_device{}());
    std::uniform_real_distribution<> angle_dist(0.0, 2.0 * M_PI);
    std::uniform_real_distribution<> prob_dist(0.0, 1.0);
    std::uniform_int_distribution<size_t> node_dist(0, num_nodes - 1);
    std::uniform_real_distribution<> time_dist(config::MIN_TRAVEL_TIME, config::MAX_TRAVEL_TIME);

    // Ensure k is even
    k = (k / 2) * 2;
    if (k == 0) k = 2;

    // Create nodes in a ring layout
    double radius = 100.0 * num_nodes / (2.0 * M_PI);
    for (size_t i = 0; i < num_nodes; ++i) {
        double angle = 2.0 * M_PI * i / num_nodes;
        NodeData node(radius * std::cos(angle), radius * std::sin(angle));
        manager.add_node(static_cast<int>(i), node);
    }

    // Create initial ring lattice: connect each node to k/2 neighbors on each side
    for (size_t i = 0; i < num_nodes; ++i) {
        for (size_t j = 1; j <= k / 2; ++j) {
            size_t target = (i + j) % num_nodes;
            
            auto node_i = manager.get_node(static_cast<int>(i));
            auto node_t = manager.get_node(static_cast<int>(target));
            double length = node_distance(*node_i, *node_t);
            double base_time = time_dist(gen);

            EdgeData edge(base_time, length);
            manager.add_edge(static_cast<int>(i), static_cast<int>(target), edge, true);
        }
    }

    // Rewiring step
    for (size_t i = 0; i < num_nodes; ++i) {
        for (size_t j = 1; j <= k / 2; ++j) {
            if (prob_dist(gen) < beta) {
                size_t old_target = (i + j) % num_nodes;
                
                // Find a new target that isn't already connected
                size_t new_target;
                int attempts = 0;
                do {
                    new_target = node_dist(gen);
                    ++attempts;
                } while ((new_target == i || manager.has_edge(static_cast<int>(i), static_cast<int>(new_target)))
                         && attempts < 100);

                if (attempts < 100) {
                    // Remove old edge
                    manager.remove_edge(static_cast<int>(i), static_cast<int>(old_target), true);

                    // Add new edge
                    auto node_i = manager.get_node(static_cast<int>(i));
                    auto node_t = manager.get_node(static_cast<int>(new_target));
                    double length = node_distance(*node_i, *node_t);
                    double base_time = time_dist(gen);

                    EdgeData edge(base_time, length);
                    manager.add_edge(static_cast<int>(i), static_cast<int>(new_target), edge, true);
                }
            }
        }
    }
}

inline void RandomGraph::generate_grid(
    GraphManager& manager,
    size_t width,
    size_t height,
    bool diagonal_connections,
    unsigned int seed
) {
    manager.clear();

    std::mt19937 gen(seed ? seed : std::random_device{}());
    std::uniform_real_distribution<> time_dist(config::MIN_TRAVEL_TIME, config::MAX_TRAVEL_TIME);

    double spacing = 100.0;  // 100 meters between intersections

    // Create grid nodes
    for (size_t y = 0; y < height; ++y) {
        for (size_t x = 0; x < width; ++x) {
            int node_id = static_cast<int>(y * width + x);
            NodeData node(x * spacing, y * spacing);
            manager.add_node(node_id, node);
        }
    }

    // Create edges
    for (size_t y = 0; y < height; ++y) {
        for (size_t x = 0; x < width; ++x) {
            int current = static_cast<int>(y * width + x);

            // Right neighbor
            if (x + 1 < width) {
                int right = static_cast<int>(y * width + (x + 1));
                EdgeData edge(time_dist(gen), spacing);
                manager.add_edge(current, right, edge, true);
            }

            // Bottom neighbor
            if (y + 1 < height) {
                int bottom = static_cast<int>((y + 1) * width + x);
                EdgeData edge(time_dist(gen), spacing);
                manager.add_edge(current, bottom, edge, true);
            }

            // Diagonal connections
            if (diagonal_connections) {
                double diag_length = spacing * std::sqrt(2.0);

                // Bottom-right
                if (x + 1 < width && y + 1 < height) {
                    int diag = static_cast<int>((y + 1) * width + (x + 1));
                    EdgeData edge(time_dist(gen), diag_length);
                    manager.add_edge(current, diag, edge, true);
                }

                // Bottom-left
                if (x > 0 && y + 1 < height) {
                    int diag = static_cast<int>((y + 1) * width + (x - 1));
                    EdgeData edge(time_dist(gen), diag_length);
                    manager.add_edge(current, diag, edge, true);
                }
            }
        }
    }
}

inline void RandomGraph::randomize_weights(
    GraphManager& manager,
    double min_time,
    double max_time,
    unsigned int seed
) {
    std::mt19937 gen(seed ? seed : std::random_device{}());
    std::uniform_real_distribution<> time_dist(min_time, max_time);

    auto nodes = manager.get_nodes();
    for (int node_id : nodes) {
        auto neighbors = manager.get_neighbors(node_id);
        for (const auto& [neighbor, edge] : neighbors) {
            if (node_id < neighbor) {  // Only update once per bidirectional edge
                EdgeData new_edge = edge;
                new_edge.base_time = time_dist(gen);
                new_edge.current_time = new_edge.base_time;
                manager.add_edge(node_id, neighbor, new_edge, true);
            }
        }
    }
}

inline double RandomGraph::node_distance(const NodeData& a, const NodeData& b) {
    double dx = a.x - b.x;
    double dy = a.y - b.y;
    return std::sqrt(dx * dx + dy * dy);
}

} // namespace graph
} // namespace waze
