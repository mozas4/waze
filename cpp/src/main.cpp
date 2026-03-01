// Main test file for standalone testing of C++ components
#include <iostream>
#include <chrono>
#include <iomanip>

#include "config.hpp"
#include "storage/json_storage.hpp"
#include "graph/graph_manager.hpp"
#include "graph/random_graph.hpp"
#include "server/adaptive_dijkstra.hpp"

using namespace waze;

void test_json_storage() {
    std::cout << "\n=== Testing JsonStorage ===" << std::endl;
    
    storage::JsonStorage store("data/test_storage.json", 0);  // No auto-flush
    
    // Test set/get
    store.set("user/name", std::string("John Doe"));
    store.set("user/age", 30);
    store.set("settings/traffic_enabled", true);
    store.set("settings/threshold", 0.5);
    
    std::cout << "Name: " << store.get<std::string>("user/name", "") << std::endl;
    std::cout << "Age: " << store.get<int>("user/age", 0) << std::endl;
    std::cout << "Traffic enabled: " << std::boolalpha << store.get<bool>("settings/traffic_enabled", false) << std::endl;
    std::cout << "Threshold: " << store.get<double>("settings/threshold", 0.0) << std::endl;
    
    // Test keys
    auto user_keys = store.keys("user");
    std::cout << "User keys: ";
    for (const auto& k : user_keys) std::cout << k << " ";
    std::cout << std::endl;
    
    // Test flush
    store.flush();
    std::cout << "Data flushed to " << store.get_file_path() << std::endl;
}

void test_graph_manager() {
    std::cout << "\n=== Testing GraphManager ===" << std::endl;
    
    graph::GraphManager manager;
    
    // Add nodes
    for (int i = 0; i < 5; ++i) {
        manager.add_node(i, graph::NodeData(i * 10.0, i * 10.0));
    }
    
    // Add edges
    manager.add_edge(0, 1, graph::EdgeData(10.0, 100.0));
    manager.add_edge(1, 2, graph::EdgeData(20.0, 150.0));
    manager.add_edge(2, 3, graph::EdgeData(15.0, 120.0));
    manager.add_edge(3, 4, graph::EdgeData(25.0, 200.0));
    manager.add_edge(0, 4, graph::EdgeData(100.0, 500.0));  // Long direct route
    
    std::cout << "Nodes: " << manager.node_count() << std::endl;
    std::cout << "Edges: " << manager.edge_count() << std::endl;
    
    // Test traffic update
    std::cout << "\nUpdating traffic on edge 0->1..." << std::endl;
    auto edge_before = manager.get_edge(0, 1);
    std::cout << "Before: current_time = " << edge_before->current_time << std::endl;
    
    manager.update_traffic(0, 1, 50.0);  // Simulate congestion
    
    auto edge_after = manager.get_edge(0, 1);
    std::cout << "After:  current_time = " << edge_after->current_time << std::endl;
    std::cout << "Traffic multiplier = " << edge_after->traffic_multiplier << std::endl;
    
    // Test JSON export
    std::cout << "\nGraph JSON (first 200 chars):" << std::endl;
    std::string json = manager.to_json();
    std::cout << json.substr(0, 200) << "..." << std::endl;
}

void test_random_graph() {
    std::cout << "\n=== Testing RandomGraph ===" << std::endl;
    
    graph::GraphManager manager;
    
    // Generate Watts-Strogatz graph
    auto start = std::chrono::high_resolution_clock::now();
    graph::RandomGraph::generate_watts_strogatz(manager, 100, 4, 0.3, 42);
    auto end = std::chrono::high_resolution_clock::now();
    
    double time_ms = std::chrono::duration<double, std::milli>(end - start).count();
    
    std::cout << "Generated Watts-Strogatz graph:" << std::endl;
    std::cout << "  Nodes: " << manager.node_count() << std::endl;
    std::cout << "  Edges: " << manager.edge_count() << std::endl;
    std::cout << "  Time: " << std::fixed << std::setprecision(2) << time_ms << " ms" << std::endl;
    
    // Generate grid graph
    graph::GraphManager grid_manager;
    graph::RandomGraph::generate_grid(grid_manager, 10, 10, true, 42);
    
    std::cout << "\nGenerated 10x10 grid graph (with diagonals):" << std::endl;
    std::cout << "  Nodes: " << grid_manager.node_count() << std::endl;
    std::cout << "  Edges: " << grid_manager.edge_count() << std::endl;
}

void test_adaptive_dijkstra() {
    std::cout << "\n=== Testing AdaptiveDijkstra ===" << std::endl;
    
    // Create a larger graph for testing
    graph::GraphManager manager;
    graph::RandomGraph::generate_watts_strogatz(manager, 500, 6, 0.3, 42);
    
    std::cout << "Graph: " << manager.node_count() << " nodes, " 
              << manager.edge_count() << " edges" << std::endl;
    
    // Create Dijkstra instance
    server::AdaptiveDijkstra dijkstra(manager, 4);
    
    // Find path
    int source = 0;
    int dest = 250;
    
    auto result = dijkstra.find_path(source, dest);
    
    std::cout << "\nPath from " << source << " to " << dest << ":" << std::endl;
    if (result.found) {
        std::cout << "  Found: YES" << std::endl;
        std::cout << "  Total time: " << std::fixed << std::setprecision(2) 
                  << result.total_time << " seconds" << std::endl;
        std::cout << "  Path length: " << result.path.size() << " nodes" << std::endl;
        std::cout << "  Nodes visited: " << result.nodes_visited << std::endl;
        std::cout << "  Computation time: " << result.computation_time_ms << " ms" << std::endl;
        
        std::cout << "  Path: ";
        for (size_t i = 0; i < std::min(result.path.size(), size_t(10)); ++i) {
            std::cout << result.path[i];
            if (i < result.path.size() - 1) std::cout << " -> ";
        }
        if (result.path.size() > 10) std::cout << " ... (truncated)";
        std::cout << std::endl;
    } else {
        std::cout << "  Found: NO" << std::endl;
    }
    
    // Test multiple destinations
    std::cout << "\nFinding paths to multiple destinations..." << std::endl;
    auto results = dijkstra.find_paths(0, {100, 200, 300, 400});
    
    for (size_t i = 0; i < results.size(); ++i) {
        int dest_id = (i + 1) * 100;
        std::cout << "  To " << dest_id << ": ";
        if (results[i].found) {
            std::cout << "time=" << std::fixed << std::setprecision(1) 
                      << results[i].total_time << "s, "
                      << results[i].path.size() << " nodes" << std::endl;
        } else {
            std::cout << "NOT FOUND" << std::endl;
        }
    }
}

void stress_test() {
    std::cout << "\n=== Stress Test ===" << std::endl;
    
    // Large graph
    graph::GraphManager manager;
    
    auto start = std::chrono::high_resolution_clock::now();
    graph::RandomGraph::generate_watts_strogatz(manager, 5000, 10, 0.3, 42);
    auto end = std::chrono::high_resolution_clock::now();
    
    double gen_time = std::chrono::duration<double, std::milli>(end - start).count();
    std::cout << "Generated 5000-node graph in " << gen_time << " ms" << std::endl;
    
    // Multiple path queries
    server::AdaptiveDijkstra dijkstra(manager, 4);
    
    start = std::chrono::high_resolution_clock::now();
    int num_queries = 100;
    int found = 0;
    
    for (int i = 0; i < num_queries; ++i) {
        int src = manager.get_random_node();
        int dst = manager.get_random_node();
        auto result = dijkstra.find_path(src, dst);
        if (result.found) ++found;
    }
    
    end = std::chrono::high_resolution_clock::now();
    double query_time = std::chrono::duration<double, std::milli>(end - start).count();
    
    std::cout << "Ran " << num_queries << " path queries:" << std::endl;
    std::cout << "  Total time: " << query_time << " ms" << std::endl;
    std::cout << "  Avg per query: " << (query_time / num_queries) << " ms" << std::endl;
    std::cout << "  Found: " << found << "/" << num_queries << std::endl;
}

int main() {
    std::cout << "========================================" << std::endl;
    std::cout << "  Waze C++ Backend Test Suite" << std::endl;
    std::cout << "========================================" << std::endl;
    
    try {
        test_json_storage();
        test_graph_manager();
        test_random_graph();
        test_adaptive_dijkstra();
        stress_test();
        
        std::cout << "\n========================================" << std::endl;
        std::cout << "  All tests completed successfully!" << std::endl;
        std::cout << "========================================" << std::endl;
        
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "\nERROR: " << e.what() << std::endl;
        return 1;
    }
}
