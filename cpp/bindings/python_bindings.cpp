#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <pybind11/functional.h>

#include "config.hpp"
#include "storage/json_storage.hpp"
#include "graph/graph_manager.hpp"
#include "graph/random_graph.hpp"
#include "server/adaptive_dijkstra.hpp"

namespace py = pybind11;

PYBIND11_MODULE(waze_cpp, m) {
    m.doc() = "Waze C++ Backend - High-performance graph routing with concurrent algorithms";

    // ========================================================================
    // Config module
    // ========================================================================
    auto config_module = m.def_submodule("config", "Configuration constants");
    
    config_module.attr("MAX_WORKERS") = waze::config::MAX_WORKERS;
    config_module.attr("DEFAULT_ROUTE_WORKERS") = waze::config::DEFAULT_ROUTE_WORKERS;
    config_module.attr("TASK_QUEUE_SIZE") = waze::config::TASK_QUEUE_SIZE;
    config_module.attr("DEFAULT_NUM_NODES") = waze::config::DEFAULT_NUM_NODES;
    config_module.attr("WATTS_STROGATZ_K") = waze::config::WATTS_STROGATZ_K;
    config_module.attr("WATTS_STROGATZ_BETA") = waze::config::WATTS_STROGATZ_BETA;
    config_module.attr("DEFAULT_BASE_TIME") = waze::config::DEFAULT_BASE_TIME;
    config_module.attr("MIN_TRAVEL_TIME") = waze::config::MIN_TRAVEL_TIME;
    config_module.attr("MAX_TRAVEL_TIME") = waze::config::MAX_TRAVEL_TIME;
    config_module.attr("EMA_ALPHA") = waze::config::EMA_ALPHA;
    config_module.attr("MIN_TRAFFIC_MULTIPLIER") = waze::config::MIN_TRAFFIC_MULTIPLIER;
    config_module.attr("MAX_TRAFFIC_MULTIPLIER") = waze::config::MAX_TRAFFIC_MULTIPLIER;
    config_module.attr("PARALLEL_THRESHOLD") = waze::config::PARALLEL_THRESHOLD;
    config_module.attr("DIJKSTRA_THREAD_POOL_SIZE") = waze::config::DIJKSTRA_THREAD_POOL_SIZE;
    config_module.attr("DEFAULT_STORAGE_PATH") = waze::config::DEFAULT_STORAGE_PATH;
    config_module.attr("AUTO_FLUSH_INTERVAL_SECONDS") = waze::config::AUTO_FLUSH_INTERVAL_SECONDS;
    config_module.attr("DEFAULT_PORT") = waze::config::DEFAULT_PORT;

    // ========================================================================
    // Storage module
    // ========================================================================
    auto storage_module = m.def_submodule("storage", "JSON file storage");

    py::class_<waze::storage::JsonStorage>(storage_module, "JsonStorage")
        .def(py::init<const std::string&, size_t>(),
             py::arg("file_path") = waze::config::DEFAULT_STORAGE_PATH,
             py::arg("auto_flush_seconds") = waze::config::AUTO_FLUSH_INTERVAL_SECONDS,
             "Create a JSON storage instance")
        
        // Generic get/set using py::object for flexibility
        .def("get_string", &waze::storage::JsonStorage::get<std::string>,
             py::arg("key_path"), py::arg("default_value") = "",
             "Get a string value")
        .def("get_int", &waze::storage::JsonStorage::get<int>,
             py::arg("key_path"), py::arg("default_value") = 0,
             "Get an integer value")
        .def("get_double", &waze::storage::JsonStorage::get<double>,
             py::arg("key_path"), py::arg("default_value") = 0.0,
             "Get a double value")
        .def("get_bool", &waze::storage::JsonStorage::get<bool>,
             py::arg("key_path"), py::arg("default_value") = false,
             "Get a boolean value")
        
        .def("set_string", &waze::storage::JsonStorage::set<std::string>,
             py::arg("key_path"), py::arg("value"),
             "Set a string value")
        .def("set_int", &waze::storage::JsonStorage::set<int>,
             py::arg("key_path"), py::arg("value"),
             "Set an integer value")
        .def("set_double", &waze::storage::JsonStorage::set<double>,
             py::arg("key_path"), py::arg("value"),
             "Set a double value")
        .def("set_bool", &waze::storage::JsonStorage::set<bool>,
             py::arg("key_path"), py::arg("value"),
             "Set a boolean value")
        
        .def("exists", &waze::storage::JsonStorage::exists,
             py::arg("key_path"),
             "Check if a key exists")
        .def("remove", &waze::storage::JsonStorage::remove,
             py::arg("key_path"),
             "Remove a key")
        .def("keys", &waze::storage::JsonStorage::keys,
             py::arg("key_path") = "",
             "Get all keys at a path")
        .def("flush", &waze::storage::JsonStorage::flush,
             "Flush changes to disk")
        .def("reload", &waze::storage::JsonStorage::reload,
             "Reload data from disk")
        .def("is_dirty", &waze::storage::JsonStorage::is_dirty,
             "Check if there are unsaved changes")
        .def("get_file_path", &waze::storage::JsonStorage::get_file_path,
             "Get the storage file path")
        .def("get_json", [](const waze::storage::JsonStorage& self) {
                return self.get_all().dump();
             },
             "Get all data as JSON string")
        .def("set_json", [](waze::storage::JsonStorage& self, const std::string& json_str) {
                self.set_all(nlohmann::json::parse(json_str));
             },
             py::arg("json_str"),
             "Set all data from JSON string");

    // ========================================================================
    // Graph module
    // ========================================================================
    auto graph_module = m.def_submodule("graph", "Graph data structures");

    // NodeData
    py::class_<waze::graph::NodeData>(graph_module, "NodeData")
        .def(py::init<>())
        .def(py::init<double, double, const std::string&>(),
             py::arg("x"), py::arg("y"), py::arg("name") = "")
        .def_readwrite("x", &waze::graph::NodeData::x)
        .def_readwrite("y", &waze::graph::NodeData::y)
        .def_readwrite("name", &waze::graph::NodeData::name)
        .def("__repr__", [](const waze::graph::NodeData& n) {
            return "<NodeData x=" + std::to_string(n.x) + " y=" + std::to_string(n.y) + ">";
        });

    // EdgeData
    py::class_<waze::graph::EdgeData>(graph_module, "EdgeData")
        .def(py::init<>())
        .def(py::init<double, double, const std::string&>(),
             py::arg("base_time"), py::arg("length") = 100.0, py::arg("road_name") = "")
        .def_readwrite("base_time", &waze::graph::EdgeData::base_time)
        .def_readwrite("current_time", &waze::graph::EdgeData::current_time)
        .def_readwrite("traffic_multiplier", &waze::graph::EdgeData::traffic_multiplier)
        .def_readwrite("length", &waze::graph::EdgeData::length)
        .def_readwrite("road_name", &waze::graph::EdgeData::road_name)
        .def("__repr__", [](const waze::graph::EdgeData& e) {
            return "<EdgeData base=" + std::to_string(e.base_time) + 
                   " current=" + std::to_string(e.current_time) + ">";
        });

    // GraphManager
    py::class_<waze::graph::GraphManager>(graph_module, "GraphManager")
        .def(py::init<>())
        
        // Node operations
        .def("add_node", &waze::graph::GraphManager::add_node,
             py::arg("node_id"), py::arg("data") = waze::graph::NodeData(),
             "Add a node to the graph")
        .def("remove_node", &waze::graph::GraphManager::remove_node,
             py::arg("node_id"),
             "Remove a node and its edges")
        .def("has_node", &waze::graph::GraphManager::has_node,
             py::arg("node_id"),
             "Check if node exists")
        .def("get_node", &waze::graph::GraphManager::get_node,
             py::arg("node_id"),
             "Get node data")
        .def("get_nodes", &waze::graph::GraphManager::get_nodes,
             "Get all node IDs")
        .def("node_count", &waze::graph::GraphManager::node_count,
             "Get number of nodes")
        
        // Edge operations
        .def("add_edge", &waze::graph::GraphManager::add_edge,
             py::arg("from"), py::arg("to"),
             py::arg("data") = waze::graph::EdgeData(),
             py::arg("bidirectional") = true,
             "Add an edge")
        .def("remove_edge", &waze::graph::GraphManager::remove_edge,
             py::arg("from"), py::arg("to"), py::arg("bidirectional") = true,
             "Remove an edge")
        .def("has_edge", &waze::graph::GraphManager::has_edge,
             py::arg("from"), py::arg("to"),
             "Check if edge exists")
        .def("get_edge", &waze::graph::GraphManager::get_edge,
             py::arg("from"), py::arg("to"),
             "Get edge data")
        .def("get_neighbors", &waze::graph::GraphManager::get_neighbors,
             py::arg("node_id"),
             "Get neighbors of a node")
        .def("edge_count", &waze::graph::GraphManager::edge_count,
             "Get number of edges")
        
        // Traffic operations
        .def("update_traffic", &waze::graph::GraphManager::update_traffic,
             py::arg("from"), py::arg("to"), py::arg("observed_time"),
             py::arg("alpha") = waze::config::EMA_ALPHA,
             "Update traffic on an edge with EMA smoothing")
        .def("batch_update_traffic", &waze::graph::GraphManager::batch_update_traffic,
             py::arg("updates"), py::arg("alpha") = waze::config::EMA_ALPHA,
             "Update traffic on multiple edges")
        .def("reset_traffic", &waze::graph::GraphManager::reset_traffic,
             "Reset all edges to base traffic")
        
        // I/O
        .def("to_json", &waze::graph::GraphManager::to_json,
             "Export graph to JSON string")
        .def("from_json", &waze::graph::GraphManager::from_json,
             py::arg("json_str"),
             "Import graph from JSON string")
        .def("clear", &waze::graph::GraphManager::clear,
             "Clear the graph")
        
        // Utility
        .def("get_random_node", &waze::graph::GraphManager::get_random_node,
             "Get a random node ID")
        
        .def("__repr__", [](const waze::graph::GraphManager& g) {
            return "<GraphManager nodes=" + std::to_string(g.node_count()) + 
                   " edges=" + std::to_string(g.edge_count()) + ">";
        });

    // RandomGraph generator
    py::class_<waze::graph::RandomGraph>(graph_module, "RandomGraph")
        .def_static("generate_watts_strogatz", &waze::graph::RandomGraph::generate_watts_strogatz,
             py::arg("manager"),
             py::arg("num_nodes") = waze::config::DEFAULT_NUM_NODES,
             py::arg("k") = waze::config::WATTS_STROGATZ_K,
             py::arg("beta") = waze::config::WATTS_STROGATZ_BETA,
             py::arg("seed") = 0,
             "Generate a Watts-Strogatz small-world graph")
        .def_static("generate_grid", &waze::graph::RandomGraph::generate_grid,
             py::arg("manager"),
             py::arg("width"), py::arg("height"),
             py::arg("diagonal_connections") = false,
             py::arg("seed") = 0,
             "Generate a grid graph")
        .def_static("randomize_weights", &waze::graph::RandomGraph::randomize_weights,
             py::arg("manager"),
             py::arg("min_time") = waze::config::MIN_TRAVEL_TIME,
             py::arg("max_time") = waze::config::MAX_TRAVEL_TIME,
             py::arg("seed") = 0,
             "Randomize edge weights");

    // ========================================================================
    // Server module
    // ========================================================================
    auto server_module = m.def_submodule("server", "Routing algorithms");

    // PathResult
    py::class_<waze::server::PathResult>(server_module, "PathResult")
        .def(py::init<>())
        .def_readwrite("path", &waze::server::PathResult::path)
        .def_readwrite("total_time", &waze::server::PathResult::total_time)
        .def_readwrite("found", &waze::server::PathResult::found)
        .def_readwrite("nodes_visited", &waze::server::PathResult::nodes_visited)
        .def_readwrite("computation_time_ms", &waze::server::PathResult::computation_time_ms)
        .def("__repr__", [](const waze::server::PathResult& r) {
            if (r.found) {
                return "<PathResult found=True time=" + std::to_string(r.total_time) + 
                       " path_len=" + std::to_string(r.path.size()) + ">";
            }
            return std::string("<PathResult found=False>");
        });

    // AdaptiveDijkstra
    py::class_<waze::server::AdaptiveDijkstra>(server_module, "AdaptiveDijkstra")
        .def(py::init<const waze::graph::GraphManager&, size_t>(),
             py::arg("graph"),
             py::arg("num_threads") = waze::config::DIJKSTRA_THREAD_POOL_SIZE,
             "Create adaptive Dijkstra instance")
        .def("find_path", &waze::server::AdaptiveDijkstra::find_path,
             py::arg("source"), py::arg("destination"),
             "Find shortest path between two nodes")
        .def("find_paths", &waze::server::AdaptiveDijkstra::find_paths,
             py::arg("source"), py::arg("destinations"),
             "Find shortest paths from source to multiple destinations")
        .def("get_all_distances", &waze::server::AdaptiveDijkstra::get_all_distances,
             py::arg("source"),
             "Get distances from source to all reachable nodes")
        .def("set_parallel_threshold", &waze::server::AdaptiveDijkstra::set_parallel_threshold,
             py::arg("threshold"),
             "Set the threshold for parallel processing")
        .def("get_last_nodes_visited", &waze::server::AdaptiveDijkstra::get_last_nodes_visited,
             "Get number of nodes visited in last search")
        .def("get_last_computation_time", &waze::server::AdaptiveDijkstra::get_last_computation_time,
             "Get computation time of last search in milliseconds");

    // ========================================================================
    // Version info
    // ========================================================================
    m.attr("__version__") = "1.0.0";
}
