cmake_minimum_required(VERSION 3.14)
project(waze_backend VERSION 1.0.0 LANGUAGES CXX)

# C++17 required for shared_mutex, structured bindings, etc.
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

# Output directories
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin)
set(CMAKE_LIBRARY_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/lib)
set(CMAKE_ARCHIVE_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/lib)

# Find Python first
find_package(Python REQUIRED COMPONENTS Interpreter Development)

# Tell pybind11 to use the Python we found
set(PYTHON_EXECUTABLE ${Python_EXECUTABLE})
set(PYBIND11_PYTHON_VERSION ${Python_VERSION})

# Use local pybind11 from third_party (avoids encoding issues with Hebrew paths)
add_subdirectory(third_party/pybind11)

# Include directories
include_directories(${CMAKE_SOURCE_DIR}/include)
include_directories(${CMAKE_SOURCE_DIR}/third_party/json/include)

# Collect source files
file(GLOB_RECURSE STORAGE_SOURCES "src/storage/*.cpp")
file(GLOB_RECURSE GRAPH_SOURCES "src/graph/*.cpp")
file(GLOB_RECURSE SERVER_SOURCES "src/server/*.cpp")

# Create static library for core functionality
add_library(waze_core STATIC
    ${STORAGE_SOURCES}
    ${GRAPH_SOURCES}
    ${SERVER_SOURCES}
)

# No external library dependencies - we use standard C++17 only
target_include_directories(waze_core
    PUBLIC
        ${CMAKE_SOURCE_DIR}/include
        ${CMAKE_SOURCE_DIR}/third_party/json/include
)

# Python bindings module
pybind11_add_module(waze_cpp
    bindings/python_bindings.cpp
)

target_link_libraries(waze_cpp
    PRIVATE
        waze_core
)

# Standalone executable for testing
add_executable(waze_test
    src/main.cpp
)

target_link_libraries(waze_test
    PRIVATE
        waze_core
)

# Installation
install(TARGETS waze_cpp
    LIBRARY DESTINATION ${CMAKE_SOURCE_DIR}/../server
)

# Copy the compiled module to the server directory for easy import
add_custom_command(TARGET waze_cpp POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy
        $<TARGET_FILE:waze_cpp>
        ${CMAKE_SOURCE_DIR}/../server/
    COMMENT "Copying waze_cpp module to server directory"
)
