"""
Traffic Predictor - Neural Network for Traffic Prediction

CONCURRENCY FEATURES:
1. ThreadPoolExecutor for parallel edge predictions
2. Thread-safe prediction cache with TTL
3. Batch prediction for efficiency
4. Model loading with thread safety

This module uses a small neural network (MLPRegressor) to predict
future travel times based on historical traffic data.
"""

import threading
import time
import math
import os
import pickle
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
import sys

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import (
    ML_HIDDEN_LAYERS, ML_MAX_ITERATIONS, ML_LEARNING_RATE,
    PREDICTION_CACHE_TTL, ML_PREDICTION_WORKERS
)

# Try to import sklearn, provide fallback if not installed
try:
    import numpy as np
    from sklearn.neural_network import MLPRegressor
    from sklearn.model_selection import train_test_split
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import mean_squared_error, mean_absolute_error
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False
    print("Warning: sklearn not installed. ML features will use fallback heuristics.")


@dataclass
class TrafficSample:
    """A single training sample for traffic prediction."""
    edge_id: int
    hour_of_day: int           # 0-23
    day_of_week: int           # 0-6 (Monday=0)
    current_speed: float       # km/h
    ema_travel_time: float     # Current EMA travel time
    edge_length: float         # meters
    travel_time: float         # Target: actual travel time observed


@dataclass
class PredictionResult:
    """Result of a traffic prediction."""
    edge_id: int
    predicted_travel_time: float
    confidence: float          # 0-1, higher is more confident
    method: str                # 'neural_network' or 'heuristic'
    cached: bool               # Whether this came from cache


class TrafficPredictor:
    """
    Predicts future travel times using a neural network (MLPRegressor).
    
    CONCURRENCY:
    - ThreadPoolExecutor for parallel predictions
    - Thread-safe prediction cache with TTL
    - Model access is thread-safe (sklearn models are thread-safe for predict)
    """
    
    def __init__(
        self,
        hidden_layers: tuple = ML_HIDDEN_LAYERS,
        max_iterations: int = ML_MAX_ITERATIONS,
        learning_rate: float = ML_LEARNING_RATE,
        num_workers: int = ML_PREDICTION_WORKERS,
        cache_ttl: float = PREDICTION_CACHE_TTL
    ):
        """
        Initialize the traffic predictor.
        
        Args:
            hidden_layers: Neural network architecture (e.g., (64, 32, 16))
            max_iterations: Maximum training iterations
            learning_rate: Learning rate for optimization
            num_workers: Number of worker threads for parallel prediction
            cache_ttl: Cache TTL in seconds
        """
        self.hidden_layers = hidden_layers
        self.max_iterations = max_iterations
        self.learning_rate = learning_rate
        self.num_workers = num_workers
        self.cache_ttl = cache_ttl
        
        # Model and scaler
        self._model: Optional[MLPRegressor] = None
        self._scaler: Optional[StandardScaler] = None
        self._model_lock = threading.Lock()
        self._is_trained = False
        
        # =================================================================
        # CONCURRENCY: ThreadPoolExecutor for parallel predictions
        # =================================================================
        self._executor = ThreadPoolExecutor(
            max_workers=num_workers,
            thread_name_prefix="prediction_worker"
        )
        
        # =================================================================
        # CONCURRENCY: Thread-safe prediction cache with TTL
        # =================================================================
        self._cache: Dict[str, Tuple[PredictionResult, float]] = {}
        self._cache_lock = threading.Lock()
        
        # Training statistics
        self._stats_lock = threading.Lock()
        self._training_samples = 0
        self._predictions_made = 0
        self._cache_hits = 0
        self._last_mse = 0.0
        self._last_mae = 0.0
        
        # Initialize model if sklearn available
        if SKLEARN_AVAILABLE:
            self._init_model()
    
    def _init_model(self):
        """Initialize the neural network model."""
        self._model = MLPRegressor(
            hidden_layer_sizes=self.hidden_layers,
            activation='relu',
            solver='adam',
            learning_rate_init=self.learning_rate,
            max_iter=self.max_iterations,
            early_stopping=True,
            validation_fraction=0.1,
            n_iter_no_change=10,
            random_state=42,
            verbose=False
        )
        self._scaler = StandardScaler()
    
    # =========================================================================
    # FEATURE ENGINEERING
    # =========================================================================
    
    def _build_features(
        self,
        hour_of_day: int,
        day_of_week: int,
        current_speed: float,
        ema_travel_time: float,
        edge_length: float
    ) -> List[float]:
        """
        Build feature vector for prediction.
        
        Features:
        1. hour_sin, hour_cos: Cyclic encoding of hour (handles 23:00 -> 00:00)
        2. day_sin, day_cos: Cyclic encoding of day of week
        3. current_speed: Current measured speed
        4. ema_travel_time: Current EMA travel time
        5. edge_length: Physical length of edge
        6. base_travel_time: Expected time at speed limit
        """
        # Cyclic encoding for hour (prevents 23 and 0 being far apart)
        hour_sin = math.sin(2 * math.pi * hour_of_day / 24)
        hour_cos = math.cos(2 * math.pi * hour_of_day / 24)
        
        # Cyclic encoding for day of week
        day_sin = math.sin(2 * math.pi * day_of_week / 7)
        day_cos = math.cos(2 * math.pi * day_of_week / 7)
        
        # Base travel time assuming 50 km/h speed limit
        base_speed = 50  # km/h
        base_travel_time = (edge_length / 1000) / base_speed * 3600 if base_speed > 0 else 0
        
        return [
            hour_sin,
            hour_cos,
            day_sin,
            day_cos,
            current_speed,
            ema_travel_time,
            edge_length,
            base_travel_time
        ]
    
    def _sample_to_features(self, sample: TrafficSample) -> List[float]:
        """Convert a TrafficSample to feature vector."""
        return self._build_features(
            hour_of_day=sample.hour_of_day,
            day_of_week=sample.day_of_week,
            current_speed=sample.current_speed,
            ema_travel_time=sample.ema_travel_time,
            edge_length=sample.edge_length
        )
    
    # =========================================================================
    # TRAINING
    # =========================================================================
    
    def train(self, samples: List[TrafficSample]) -> Dict[str, float]:
        """
        Train the neural network on traffic samples.
        
        Thread-safe: Uses lock during model update.
        
        Args:
            samples: List of TrafficSample objects
            
        Returns:
            Dict with training metrics (mse, mae, samples_used)
        """
        if not SKLEARN_AVAILABLE:
            print("Cannot train: sklearn not installed")
            return {'error': 'sklearn not available'}
        
        if len(samples) < 10:
            print("Not enough samples for training (need at least 10)")
            return {'error': 'insufficient samples', 'count': len(samples)}
        
        # Build feature matrix and target vector
        X = []
        y = []
        
        for sample in samples:
            features = self._sample_to_features(sample)
            X.append(features)
            y.append(sample.travel_time)
        
        X = np.array(X)
        y = np.array(y)
        
        # Split data
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42
        )
        
        # =================================================================
        # THREAD SAFETY: Lock during model update
        # =================================================================
        with self._model_lock:
            # Reinitialize model for fresh training
            self._init_model()
            
            # Scale features
            X_train_scaled = self._scaler.fit_transform(X_train)
            X_test_scaled = self._scaler.transform(X_test)
            
            # Train the model
            print(f"Training neural network on {len(X_train)} samples...")
            self._model.fit(X_train_scaled, y_train)
            
            # Evaluate
            y_pred = self._model.predict(X_test_scaled)
            mse = mean_squared_error(y_test, y_pred)
            mae = mean_absolute_error(y_test, y_pred)
            
            self._is_trained = True
        
        # Update statistics
        with self._stats_lock:
            self._training_samples = len(samples)
            self._last_mse = mse
            self._last_mae = mae
        
        # Clear cache after retraining
        self.clear_cache()
        
        metrics = {
            'samples_total': len(samples),
            'samples_train': len(X_train),
            'samples_test': len(X_test),
            'mse': mse,
            'rmse': math.sqrt(mse),
            'mae': mae,
            'iterations': self._model.n_iter_
        }
        
        print(f"Training complete: MSE={mse:.2f}, MAE={mae:.2f}")
        return metrics
    
    def train_from_csv(self, csv_path: str) -> Dict[str, float]:
        """
        Train from a CSV file.
        
        CSV format:
        hour_of_day,day_of_week,current_speed,ema_travel_time,edge_length,travel_time
        """
        if not os.path.exists(csv_path):
            return {'error': f'File not found: {csv_path}'}
        
        samples = []
        
        with open(csv_path, 'r') as f:
            # Skip header
            next(f, None)
            
            for line_num, line in enumerate(f, 2):
                try:
                    parts = line.strip().split(',')
                    if len(parts) >= 6:
                        samples.append(TrafficSample(
                            edge_id=int(parts[0]) if len(parts) > 6 else 0,
                            hour_of_day=int(float(parts[0])),
                            day_of_week=int(float(parts[1])),
                            current_speed=float(parts[2]),
                            ema_travel_time=float(parts[3]),
                            edge_length=float(parts[4]),
                            travel_time=float(parts[5])
                        ))
                except Exception as e:
                    print(f"Warning: Could not parse line {line_num}: {e}")
        
        if samples:
            return self.train(samples)
        return {'error': 'No valid samples found in CSV'}
    
    # =========================================================================
    # PREDICTION (Thread-safe with caching)
    # =========================================================================
    
    def predict(
        self,
        edge_id: int,
        hour_of_day: int,
        day_of_week: int,
        current_speed: float,
        ema_travel_time: float,
        edge_length: float,
        use_cache: bool = True
    ) -> PredictionResult:
        """
        Predict travel time for an edge.
        
        Thread-safe: Uses trained model (thread-safe for predict)
        and thread-safe cache.
        
        Args:
            edge_id: Edge identifier
            hour_of_day: Hour (0-23)
            day_of_week: Day (0-6)
            current_speed: Current measured speed
            ema_travel_time: Current EMA travel time
            edge_length: Edge length in meters
            use_cache: Whether to use/update cache
            
        Returns:
            PredictionResult with predicted travel time
        """
        # Check cache first
        if use_cache:
            cache_key = f"{edge_id}_{hour_of_day}_{day_of_week}"
            cached = self._get_from_cache(cache_key)
            if cached:
                with self._stats_lock:
                    self._cache_hits += 1
                return cached
        
        # Build features
        features = self._build_features(
            hour_of_day, day_of_week, current_speed,
            ema_travel_time, edge_length
        )
        
        # Predict using model or fallback to heuristic
        if self._is_trained and SKLEARN_AVAILABLE:
            result = self._predict_with_model(edge_id, features)
        else:
            result = self._predict_heuristic(
                edge_id, current_speed, ema_travel_time, edge_length
            )
        
        # Update cache
        if use_cache:
            self._add_to_cache(cache_key, result)
        
        # Update statistics
        with self._stats_lock:
            self._predictions_made += 1
        
        return result
    
    def _predict_with_model(
        self, 
        edge_id: int, 
        features: List[float]
    ) -> PredictionResult:
        """Predict using the trained neural network."""
        with self._model_lock:
            if not self._is_trained:
                return self._predict_heuristic(edge_id, features[4], features[5], features[6])
            
            X = np.array([features])
            X_scaled = self._scaler.transform(X)
            prediction = self._model.predict(X_scaled)[0]
        
        # Ensure prediction is positive
        prediction = max(0.1, prediction)
        
        return PredictionResult(
            edge_id=edge_id,
            predicted_travel_time=prediction,
            confidence=0.8,  # Could be improved with prediction intervals
            method='neural_network',
            cached=False
        )
    
    def _predict_heuristic(
        self,
        edge_id: int,
        current_speed: float,
        ema_travel_time: float,
        edge_length: float
    ) -> PredictionResult:
        """
        Fallback heuristic prediction when ML is not available.
        
        Simple rule: Use weighted average of current EMA and base time.
        """
        # Base travel time at 50 km/h
        base_speed = 50
        base_time = (edge_length / 1000) / base_speed * 3600 if base_speed > 0 else 60
        
        # Current-based estimate
        current_time = (edge_length / 1000) / max(current_speed, 5) * 3600
        
        # Weighted average
        predicted = 0.3 * base_time + 0.3 * ema_travel_time + 0.4 * current_time
        
        return PredictionResult(
            edge_id=edge_id,
            predicted_travel_time=predicted,
            confidence=0.5,  # Lower confidence for heuristic
            method='heuristic',
            cached=False
        )
    
    # =========================================================================
    # PARALLEL PREDICTION
    # =========================================================================
    
    def predict_batch(
        self,
        predictions: List[Dict[str, Any]]
    ) -> List[PredictionResult]:
        """
        Predict travel times for multiple edges in parallel.
        
        CONCURRENCY: Uses ThreadPoolExecutor to compute predictions
        in parallel across multiple worker threads.
        
        Args:
            predictions: List of dicts with prediction parameters
            
        Returns:
            List of PredictionResult objects
        """
        futures = {}
        
        for pred in predictions:
            future = self._executor.submit(
                self.predict,
                edge_id=pred['edge_id'],
                hour_of_day=pred.get('hour_of_day', 12),
                day_of_week=pred.get('day_of_week', 0),
                current_speed=pred.get('current_speed', 50),
                ema_travel_time=pred.get('ema_travel_time', 60),
                edge_length=pred.get('edge_length', 500)
            )
            futures[future] = pred['edge_id']
        
        results = {}
        for future in as_completed(futures.keys()):
            edge_id = futures[future]
            try:
                results[edge_id] = future.result()
            except Exception as e:
                results[edge_id] = PredictionResult(
                    edge_id=edge_id,
                    predicted_travel_time=60,  # Default
                    confidence=0,
                    method='error',
                    cached=False
                )
        
        # Return in original order
        return [results[p['edge_id']] for p in predictions]
    
    # =========================================================================
    # CACHE MANAGEMENT (Thread-safe)
    # =========================================================================
    
    def _get_from_cache(self, key: str) -> Optional[PredictionResult]:
        """Get prediction from cache if not expired."""
        with self._cache_lock:
            if key in self._cache:
                result, timestamp = self._cache[key]
                if time.time() - timestamp < self.cache_ttl:
                    # Return a copy marked as cached
                    return PredictionResult(
                        edge_id=result.edge_id,
                        predicted_travel_time=result.predicted_travel_time,
                        confidence=result.confidence,
                        method=result.method,
                        cached=True
                    )
                else:
                    # Expired, remove
                    del self._cache[key]
        return None
    
    def _add_to_cache(self, key: str, result: PredictionResult):
        """Add prediction to cache."""
        with self._cache_lock:
            self._cache[key] = (result, time.time())
    
    def clear_cache(self):
        """Clear the prediction cache."""
        with self._cache_lock:
            self._cache.clear()
    
    def cleanup_cache(self):
        """Remove expired entries from cache."""
        now = time.time()
        with self._cache_lock:
            expired = [
                key for key, (_, timestamp) in self._cache.items()
                if now - timestamp >= self.cache_ttl
            ]
            for key in expired:
                del self._cache[key]
    
    # =========================================================================
    # MODEL PERSISTENCE
    # =========================================================================
    
    def save_model(self, path: str):
        """Save trained model to file."""
        with self._model_lock:
            if not self._is_trained:
                print("No trained model to save")
                return False
            
            data = {
                'model': self._model,
                'scaler': self._scaler,
                'hidden_layers': self.hidden_layers
            }
            
            with open(path, 'wb') as f:
                pickle.dump(data, f)
            
            print(f"Model saved to {path}")
            return True
    
    def load_model(self, path: str) -> bool:
        """Load trained model from file."""
        if not os.path.exists(path):
            print(f"Model file not found: {path}")
            return False
        
        with self._model_lock:
            try:
                with open(path, 'rb') as f:
                    data = pickle.load(f)
                
                self._model = data['model']
                self._scaler = data['scaler']
                self.hidden_layers = data['hidden_layers']
                self._is_trained = True
                
                print(f"Model loaded from {path}")
                return True
            except Exception as e:
                print(f"Failed to load model: {e}")
                return False
    
    # =========================================================================
    # STATISTICS
    # =========================================================================
    
    def get_stats(self) -> Dict[str, Any]:
        """Get predictor statistics."""
        with self._stats_lock:
            with self._cache_lock:
                cache_size = len(self._cache)
            
            return {
                'is_trained': self._is_trained,
                'training_samples': self._training_samples,
                'predictions_made': self._predictions_made,
                'cache_hits': self._cache_hits,
                'cache_size': cache_size,
                'cache_hit_rate': (
                    self._cache_hits / self._predictions_made * 100
                    if self._predictions_made > 0 else 0
                ),
                'last_mse': self._last_mse,
                'last_mae': self._last_mae,
                'hidden_layers': self.hidden_layers,
                'num_workers': self.num_workers,
                'sklearn_available': SKLEARN_AVAILABLE
            }
    
    def shutdown(self):
        """Shutdown the predictor."""
        self._executor.shutdown(wait=True)


# =============================================================================
# UTILITY: Training Data Generator
# =============================================================================

def generate_training_data(num_samples: int = 1000) -> List[TrafficSample]:
    """
    Generate synthetic training data for testing.
    
    In production, this would come from actual traffic reports.
    """
    import random
    
    samples = []
    
    for i in range(num_samples):
        hour = random.randint(0, 23)
        day = random.randint(0, 6)
        edge_length = random.uniform(100, 2000)
        base_speed = 50
        
        # Simulate traffic patterns
        # Morning rush (7-9) and evening rush (17-19)
        if 7 <= hour <= 9 or 17 <= hour <= 19:
            speed_factor = random.uniform(0.4, 0.7)  # Slower during rush
        elif 23 <= hour or hour <= 5:
            speed_factor = random.uniform(0.9, 1.1)  # Faster at night
        else:
            speed_factor = random.uniform(0.7, 1.0)  # Normal
        
        # Weekend is generally faster
        if day >= 5:  # Saturday, Sunday
            speed_factor *= 1.1
        
        current_speed = base_speed * speed_factor * random.uniform(0.8, 1.2)
        
        # Calculate travel time
        actual_time = (edge_length / 1000) / max(current_speed, 5) * 3600
        
        # EMA is close to current
        ema_time = actual_time * random.uniform(0.9, 1.1)
        
        samples.append(TrafficSample(
            edge_id=i % 100,
            hour_of_day=hour,
            day_of_week=day,
            current_speed=current_speed,
            ema_travel_time=ema_time,
            edge_length=edge_length,
            travel_time=actual_time
        ))
    
    return samples


# =============================================================================
# TEST
# =============================================================================
if __name__ == "__main__":
    print("Testing Traffic Predictor...")
    
    # Create predictor
    predictor = TrafficPredictor(
        hidden_layers=(64, 32, 16),
        num_workers=4
    )
    
    if not SKLEARN_AVAILABLE:
        print("sklearn not available, testing heuristic mode only")
    
    # Generate synthetic training data
    print("\nGenerating training data...")
    samples = generate_training_data(2000)
    print(f"Generated {len(samples)} samples")
    
    # Train model
    if SKLEARN_AVAILABLE:
        print("\nTraining neural network...")
        metrics = predictor.train(samples)
        print(f"Training metrics: {metrics}")
    
    # Test prediction
    print("\nTesting single prediction...")
    result = predictor.predict(
        edge_id=1,
        hour_of_day=8,  # Morning rush
        day_of_week=1,  # Tuesday
        current_speed=30,
        ema_travel_time=120,
        edge_length=1000
    )
    print(f"Prediction: {result}")
    
    # Test parallel prediction
    print("\nTesting parallel predictions (20 edges)...")
    predictions = [
        {
            'edge_id': i,
            'hour_of_day': 12,
            'day_of_week': 3,
            'current_speed': 40 + i,
            'ema_travel_time': 90,
            'edge_length': 500 + i * 50
        }
        for i in range(20)
    ]
    
    start_time = time.time()
    results = predictor.predict_batch(predictions)
    elapsed = time.time() - start_time
    print(f"Completed {len(results)} predictions in {elapsed:.3f}s")
    
    for r in results[:3]:
        print(f"  Edge {r.edge_id}: {r.predicted_travel_time:.1f}s ({r.method})")
    
    # Print stats
    print(f"\nPredictor stats: {predictor.get_stats()}")
    
    # Cleanup
    predictor.shutdown()
