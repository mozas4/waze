"""
Neural Network Training Script

This script:
1. Runs the simulation to generate training data
2. Collects traffic patterns (time of day → travel times)
3. Trains the MLPRegressor neural network
4. Saves the trained model

USAGE:
    python train_model.py

The simulation will run for a few minutes to collect data,
then train the neural network and save it.
"""

import os
import sys
import time
import random

# Add project directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from graph.graph_manager import GraphManager
from server.routing_service import RoutingService
from server.traffic_service import TrafficService, TrafficReport
from simulation.car_simulator import CarSimulator
from ml.traffic_predictor import TrafficPredictor
from config import NUM_NODES, NUM_CARS


def generate_training_data(num_samples=1000):
    """
    Generate training data by simulating traffic at different times.
    
    Returns list of (edge_id, hour, day_of_week, travel_time) tuples.
    """
    print("\n" + "="*60)
    print("STEP 1: Generating Training Data")
    print("="*60)
    
    # Initialize services
    print("Initializing graph and services...")
    graph_manager = GraphManager()
    routing_service = RoutingService(graph_manager)
    traffic_service = TrafficService(graph_manager)
    car_simulator = CarSimulator(
        graph_manager=graph_manager,
        routing_service=routing_service,
        traffic_service=traffic_service,
        num_cars=NUM_CARS,
        num_workers=4
    )
    car_simulator.initialize_cars()
    
    print(f"  Graph: {graph_manager.get_stats()['num_nodes']} nodes, "
          f"{graph_manager.get_stats()['num_edges']} edges")
    print(f"  Cars: {car_simulator.num_cars}")
    
    training_data = []
    
    # Simulate different times of day
    print("\nSimulating traffic patterns...")
    
    for sample in range(num_samples):
        # Simulate a random time
        hour = random.randint(0, 23)
        day_of_week = random.randint(0, 6)  # 0=Monday, 6=Sunday
        
        # Rush hour has more traffic (slower speeds)
        is_rush_hour = hour in [7, 8, 9, 17, 18, 19]
        is_weekend = day_of_week >= 5
        
        # Adjust car speeds based on time
        if is_rush_hour and not is_weekend:
            speed_multiplier = 0.5  # Slower during rush hour
        elif is_weekend:
            speed_multiplier = 1.2  # Faster on weekends
        else:
            speed_multiplier = 1.0  # Normal
        
        # Run a few simulation steps
        for _ in range(5):
            car_simulator.run_step()
        
        # Collect current travel times for all edges
        traffic_summary = graph_manager.get_traffic_summary()
        
        for edge_info in traffic_summary:
            # Apply time-based adjustment
            adjusted_travel_time = edge_info['current_travel_time'] / speed_multiplier
            
            training_data.append({
                'edge_id': edge_info['edge_id'],
                'hour': hour,
                'day_of_week': day_of_week,
                'travel_time': adjusted_travel_time
            })
        
        # Progress indicator
        if (sample + 1) % 100 == 0:
            print(f"  Generated {sample + 1}/{num_samples} samples "
                  f"({len(training_data)} data points)")
    
    print(f"\n✓ Generated {len(training_data)} training data points")
    
    # Cleanup
    routing_service.shutdown()
    traffic_service.shutdown()
    car_simulator.shutdown()
    
    return training_data


def train_neural_network(training_data):
    """
    Train the neural network with the collected data.
    """
    print("\n" + "="*60)
    print("STEP 2: Training Neural Network")
    print("="*60)
    
    # Initialize predictor
    predictor = TrafficPredictor()
    
    # Prepare data for training
    print("Preparing training data...")
    
    # Group by edge
    edge_data = {}
    for sample in training_data:
        edge_id = sample['edge_id']
        if edge_id not in edge_data:
            edge_data[edge_id] = []
        edge_data[edge_id].append({
            'hour': sample['hour'],
            'day_of_week': sample['day_of_week'],
            'travel_time': sample['travel_time']
        })
    
    print(f"  Edges with data: {len(edge_data)}")
    print(f"  Average samples per edge: {len(training_data) // len(edge_data)}")
    
    # Train the model
    print("\nTraining MLPRegressor neural network...")
    print("  Architecture: Input(4) → Hidden(64, 32, 16) → Output(1)")
    
    success = predictor.train(edge_data)
    
    if success:
        print("\n✓ Neural network trained successfully!")
        
        # Save the model
        model_path = os.path.join(
            os.path.dirname(__file__), 
            'ml', 
            'trained_model.pkl'
        )
        predictor.save_model(model_path)
        print(f"✓ Model saved to: {model_path}")
    else:
        print("\n✗ Training failed!")
    
    return predictor


def test_predictions(predictor):
    """
    Test the trained model with sample predictions.
    """
    print("\n" + "="*60)
    print("STEP 3: Testing Predictions")
    print("="*60)
    
    # Test different scenarios
    test_cases = [
        {"edge_id": 0, "hour": 8, "day": 0, "desc": "Monday 8am (rush hour)"},
        {"edge_id": 0, "hour": 14, "day": 2, "desc": "Wednesday 2pm (normal)"},
        {"edge_id": 0, "hour": 18, "day": 4, "desc": "Friday 6pm (rush hour)"},
        {"edge_id": 0, "hour": 11, "day": 6, "desc": "Sunday 11am (weekend)"},
    ]
    
    print("\nSample predictions for Edge 0:")
    print("-" * 50)
    
    for test in test_cases:
        prediction = predictor.predict(
            edge_id=test["edge_id"],
            hour=test["hour"],
            day_of_week=test["day"]
        )
        print(f"  {test['desc']}: {prediction:.1f} seconds")
    
    print("-" * 50)


def main():
    print("""
    ╔═══════════════════════════════════════════════════════════╗
    ║                                                           ║
    ║        🧠 NEURAL NETWORK TRAINING SCRIPT                  ║
    ║                                                           ║
    ║    This will:                                             ║
    ║    1. Run simulation to generate traffic data             ║
    ║    2. Train MLPRegressor neural network                   ║
    ║    3. Save the trained model                              ║
    ║                                                           ║
    ╚═══════════════════════════════════════════════════════════╝
    """)
    
    start_time = time.time()
    
    # Step 1: Generate training data
    training_data = generate_training_data(num_samples=500)
    
    # Step 2: Train neural network
    predictor = train_neural_network(training_data)
    
    # Step 3: Test predictions
    test_predictions(predictor)
    
    elapsed = time.time() - start_time
    print(f"\n✓ Training complete in {elapsed:.1f} seconds")
    print("\nThe trained model will be used automatically when the server starts.")


if __name__ == '__main__':
    main()
