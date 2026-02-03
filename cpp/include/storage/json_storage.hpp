#pragma once

#include <string>
#include <shared_mutex>
#include <fstream>
#include <filesystem>
#include <atomic>
#include <thread>
#include <chrono>
#include <functional>

#include <nlohmann/json.hpp>
#include "config.hpp"

namespace waze {
namespace storage {

using json = nlohmann::json;

/**
 * @brief Thread-safe JSON file storage with in-memory caching.
 * 
 * Features:
 * - Read-many/Write-one locking with std::shared_mutex
 * - Atomic file writes (write to .tmp, then rename)
 * - In-memory cache with periodic flush
 * - Auto-save on destruction
 */
class JsonStorage {
public:
    /**
     * @brief Construct a new Json Storage object
     * 
     * @param file_path Path to the JSON file
     * @param auto_flush_seconds Interval for auto-flush (0 = disabled)
     */
    explicit JsonStorage(
        const std::string& file_path = config::DEFAULT_STORAGE_PATH,
        size_t auto_flush_seconds = config::AUTO_FLUSH_INTERVAL_SECONDS
    );

    /**
     * @brief Destructor - flushes any pending changes
     */
    ~JsonStorage();

    // Disable copy
    JsonStorage(const JsonStorage&) = delete;
    JsonStorage& operator=(const JsonStorage&) = delete;

    // Allow move
    JsonStorage(JsonStorage&&) noexcept;
    JsonStorage& operator=(JsonStorage&&) noexcept;

    /**
     * @brief Get a value by key path (e.g., "users/123/name")
     * 
     * @tparam T Expected type of the value
     * @param key_path Slash-separated path to the value
     * @param default_value Value to return if key not found
     * @return T The value or default
     */
    template<typename T>
    T get(const std::string& key_path, const T& default_value = T{}) const {
        std::shared_lock lock(mutex_);
        try {
            const json* ptr = navigate_to(key_path);
            if (ptr && !ptr->is_null()) {
                return ptr->get<T>();
            }
        } catch (...) {
            // Return default on any error
        }
        return default_value;
    }

    /**
     * @brief Set a value at key path
     * 
     * @tparam T Type of the value
     * @param key_path Slash-separated path
     * @param value Value to set
     */
    template<typename T>
    void set(const std::string& key_path, const T& value) {
        std::unique_lock lock(mutex_);
        set_at_path(key_path, json(value));
        dirty_ = true;
    }

    /**
     * @brief Check if a key exists
     * 
     * @param key_path Slash-separated path
     * @return true if key exists
     */
    bool exists(const std::string& key_path) const;

    /**
     * @brief Remove a key and its value
     * 
     * @param key_path Slash-separated path
     * @return true if key was removed
     */
    bool remove(const std::string& key_path);

    /**
     * @brief Get all keys at a path
     * 
     * @param key_path Path to object (empty for root)
     * @return std::vector<std::string> List of keys
     */
    std::vector<std::string> keys(const std::string& key_path = "") const;

    /**
     * @brief Flush in-memory cache to disk
     * 
     * @return true if successful
     */
    bool flush();

    /**
     * @brief Reload data from disk (discards in-memory changes)
     * 
     * @return true if successful
     */
    bool reload();

    /**
     * @brief Get the entire data as JSON object
     * 
     * @return json Copy of the data
     */
    json get_all() const;

    /**
     * @brief Replace all data
     * 
     * @param data New data
     */
    void set_all(const json& data);

    /**
     * @brief Check if there are unsaved changes
     */
    bool is_dirty() const { return dirty_; }

    /**
     * @brief Get the file path
     */
    std::string get_file_path() const { return file_path_; }

private:
    std::string file_path_;
    json data_;
    mutable std::shared_mutex mutex_;
    std::atomic<bool> dirty_{false};
    std::atomic<bool> running_{true};
    std::thread auto_flush_thread_;
    size_t auto_flush_seconds_;

    /**
     * @brief Navigate to a nested path and return pointer to value
     */
    const json* navigate_to(const std::string& key_path) const;

    /**
     * @brief Set value at a nested path, creating intermediate objects
     */
    void set_at_path(const std::string& key_path, const json& value);

    /**
     * @brief Split path by '/' delimiter
     */
    static std::vector<std::string> split_path(const std::string& path);

    /**
     * @brief Load data from file
     */
    bool load_from_file();

    /**
     * @brief Save data to file atomically
     */
    bool save_to_file();

    /**
     * @brief Auto-flush worker thread function
     */
    void auto_flush_worker();
};

} // namespace storage
} // namespace waze
