"""Simple server launcher without debug mode for testing."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from server.app_cpp import app, initialize_services
"moshes: This file is used to launch the server without debug mode for testing purposes. It imports the Flask app and initializes services before starting the server on localhost:5000."
if __name__ == '__main__':
    initialize_services()
    print("\n🚗 Starting server on http://localhost:5000")
    print("   Press Ctrl+C to stop\n")
    app.run(host='localhost', port=5000, debug=False, threaded=True)
