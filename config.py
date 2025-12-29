"""
Configuration file for Waze Prototype
All configurable parameters in one place
"""

# =============================================================================
# SERVER CONFIGURATION
# =============================================================================
SERVER_HOST = "localhost"
SERVER_PORT = 5000
DEBUG_MODE = True

# =============================================================================
# THREAD POOL SIZES (Concurrency Configuration)
# =============================================================================
ROUTING_WORKERS = 4          # Number of threads for route computation
TRAFFIC_WORKERS = 4          # Number of threads for traffic report processing
SIMULATION_WORKERS = 10      # Number of threads for car simulation
ML_PREDICTION_WORKERS = 4    # Number of threads for ML predictions
DB_BATCH_SIZE = 50           # Number of writes to batch before committing

# =============================================================================
# QUEUE SIZES
# =============================================================================
ROUTING_QUEUE_SIZE = 100     # Max pending routing requests
TRAFFIC_QUEUE_SIZE = 500     # Max pending traffic reports
DB_WRITE_QUEUE_SIZE = 1000   # Max pending database writes

# =============================================================================
# GRAPH CONFIGURATION
# =============================================================================
NUM_NODES = 10               # Number of intersections in random graph
CONNECTIVITY = 3             # Average number of roads per intersection
MIN_EDGE_LENGTH = 100        # Minimum road length in meters
MAX_EDGE_LENGTH = 2000       # Maximum road length in meters
DEFAULT_SPEED_LIMIT = 50     # Default speed limit in km/h

# Map bounds for visualization (arbitrary coordinates)
MAP_CENTER_LAT = 32.07       # Center latitude
MAP_CENTER_LON = 34.82       # Center longitude
MAP_SCALE = 0.02             # Scale for spreading nodes

# =============================================================================
# TRAFFIC CONFIGURATION
# =============================================================================
EMA_ALPHA = 0.3              # Exponential Moving Average smoothing factor
                             # Higher = more weight to new measurements
MIN_SPEED = 5                # Minimum speed in km/h (to avoid division issues)
MAX_SPEED = 120              # Maximum speed in km/h

# =============================================================================
# SIMULATION CONFIGURATION
# =============================================================================
NUM_CARS = 15                # Total cars (5 user cars + 10 AI cars for traffic)
NUM_USER_CARS = 5            # Number of user-controlled cars
SIMULATION_DELTA_T = 1.0     # Time step in seconds
REPORT_INTERVAL = 10         # Send traffic report every N simulation steps
CAR_SPEED_VARIANCE = 0.2     # Random variance in car speeds (+/- 20%)

# =============================================================================
# ML PREDICTION CONFIGURATION
# =============================================================================
ML_HIDDEN_LAYERS = (64, 32, 16)  # Neural network architecture
ML_MAX_ITERATIONS = 1000         # Training iterations
ML_LEARNING_RATE = 0.001         # Learning rate
PREDICTION_CACHE_TTL = 60        # Cache predictions for N seconds

# =============================================================================
# DATABASE CONFIGURATION
# =============================================================================
MONGODB_URI = "mongodb://localhost:27017/"
MONGODB_DATABASE = "waze_prototype"
MONGODB_EDGES_COLLECTION = "edges"
MONGODB_TRAFFIC_HISTORY_COLLECTION = "traffic_history"
MONGODB_CARS_COLLECTION = "cars"

# =============================================================================
# LOGGING
# =============================================================================
LOG_LEVEL = "INFO"
LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
