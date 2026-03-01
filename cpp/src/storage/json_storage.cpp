#include "storage/json_storage.hpp"
#include <iostream>
#include <sstream>

namespace waze {
namespace storage {

JsonStorage::JsonStorage(const std::string& file_path, size_t auto_flush_seconds)
    : file_path_(file_path)
    , data_(json::object())
    , auto_flush_seconds_(auto_flush_seconds)
{
    // Create parent directories if they don't exist
    std::filesystem::path path(file_path_);
    if (path.has_parent_path()) {
        std::filesystem::create_directories(path.parent_path());
    }

    // Load existing data if file exists
    load_from_file();

    // Start auto-flush thread if enabled
    if (auto_flush_seconds_ > 0) {
        auto_flush_thread_ = std::thread(&JsonStorage::auto_flush_worker, this);
    }
}

JsonStorage::~JsonStorage() {
    // Stop auto-flush thread
    running_ = false;
    if (auto_flush_thread_.joinable()) {
        auto_flush_thread_.join();
    }

    // Final flush
    if (dirty_) {
        flush();
    }
}

JsonStorage::JsonStorage(JsonStorage&& other) noexcept
    : file_path_(std::move(other.file_path_))
    , data_(std::move(other.data_))
    , dirty_(other.dirty_.load())
    , running_(other.running_.load())
    , auto_flush_seconds_(other.auto_flush_seconds_)
{
    other.running_ = false;
    if (other.auto_flush_thread_.joinable()) {
        other.auto_flush_thread_.join();
    }
}

JsonStorage& JsonStorage::operator=(JsonStorage&& other) noexcept {
    if (this != &other) {
        running_ = false;
        if (auto_flush_thread_.joinable()) {
            auto_flush_thread_.join();
        }
        if (dirty_) {
            flush();
        }

        file_path_ = std::move(other.file_path_);
        data_ = std::move(other.data_);
        dirty_ = other.dirty_.load();
        auto_flush_seconds_ = other.auto_flush_seconds_;

        other.running_ = false;
        if (other.auto_flush_thread_.joinable()) {
            other.auto_flush_thread_.join();
        }
    }
    return *this;
}

bool JsonStorage::exists(const std::string& key_path) const {
    std::shared_lock lock(mutex_);
    const json* ptr = navigate_to(key_path);
    return ptr != nullptr && !ptr->is_null();
}

bool JsonStorage::remove(const std::string& key_path) {
    std::unique_lock lock(mutex_);
    
    auto parts = split_path(key_path);
    if (parts.empty()) {
        return false;
    }

    // Navigate to parent
    json* current = &data_;
    for (size_t i = 0; i < parts.size() - 1; ++i) {
        if (!current->is_object() || !current->contains(parts[i])) {
            return false;
        }
        current = &(*current)[parts[i]];
    }

    // Remove the key
    const std::string& last_key = parts.back();
    if (current->is_object() && current->contains(last_key)) {
        current->erase(last_key);
        dirty_ = true;
        return true;
    }

    return false;
}

std::vector<std::string> JsonStorage::keys(const std::string& key_path) const {
    std::shared_lock lock(mutex_);
    std::vector<std::string> result;

    const json* ptr = key_path.empty() ? &data_ : navigate_to(key_path);
    if (ptr && ptr->is_object()) {
        for (auto it = ptr->begin(); it != ptr->end(); ++it) {
            result.push_back(it.key());
        }
    }

    return result;
}

bool JsonStorage::flush() {
    std::unique_lock lock(mutex_);
    if (save_to_file()) {
        dirty_ = false;
        return true;
    }
    return false;
}

bool JsonStorage::reload() {
    std::unique_lock lock(mutex_);
    if (load_from_file()) {
        dirty_ = false;
        return true;
    }
    return false;
}

json JsonStorage::get_all() const {
    std::shared_lock lock(mutex_);
    return data_;
}

void JsonStorage::set_all(const json& data) {
    std::unique_lock lock(mutex_);
    data_ = data;
    dirty_ = true;
}

const json* JsonStorage::navigate_to(const std::string& key_path) const {
    if (key_path.empty()) {
        return &data_;
    }

    auto parts = split_path(key_path);
    const json* current = &data_;

    for (const auto& part : parts) {
        if (!current->is_object() || !current->contains(part)) {
            return nullptr;
        }
        current = &(*current)[part];
    }

    return current;
}

void JsonStorage::set_at_path(const std::string& key_path, const json& value) {
    auto parts = split_path(key_path);
    if (parts.empty()) {
        data_ = value;
        return;
    }

    json* current = &data_;
    for (size_t i = 0; i < parts.size() - 1; ++i) {
        if (!current->contains(parts[i]) || !(*current)[parts[i]].is_object()) {
            (*current)[parts[i]] = json::object();
        }
        current = &(*current)[parts[i]];
    }

    (*current)[parts.back()] = value;
}

std::vector<std::string> JsonStorage::split_path(const std::string& path) {
    std::vector<std::string> parts;
    std::istringstream stream(path);
    std::string part;

    while (std::getline(stream, part, '/')) {
        if (!part.empty()) {
            parts.push_back(part);
        }
    }

    return parts;
}

bool JsonStorage::load_from_file() {
    if (!std::filesystem::exists(file_path_)) {
        data_ = json::object();
        return true;
    }

    try {
        std::ifstream file(file_path_);
        if (!file.is_open()) {
            std::cerr << "Failed to open file for reading: " << file_path_ << std::endl;
            return false;
        }

        file >> data_;
        return true;
    } catch (const std::exception& e) {
        std::cerr << "Failed to parse JSON file: " << e.what() << std::endl;
        data_ = json::object();
        return false;
    }
}

bool JsonStorage::save_to_file() {
    try {
        // Atomic write: write to temp file first
        std::string temp_path = file_path_ + ".tmp";
        
        {
            std::ofstream file(temp_path);
            if (!file.is_open()) {
                std::cerr << "Failed to open temp file for writing: " << temp_path << std::endl;
                return false;
            }
            file << data_.dump(2);  // Pretty print with 2-space indent
        }

        // Rename temp file to actual file (atomic on most systems)
        std::filesystem::rename(temp_path, file_path_);
        return true;
    } catch (const std::exception& e) {
        std::cerr << "Failed to save JSON file: " << e.what() << std::endl;
        return false;
    }
}

void JsonStorage::auto_flush_worker() {
    while (running_) {
        // Sleep in small increments to allow quick shutdown
        for (size_t i = 0; i < auto_flush_seconds_ * 10 && running_; ++i) {
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        }

        if (running_ && dirty_) {
            flush();
        }
    }
}

} // namespace storage
} // namespace waze
