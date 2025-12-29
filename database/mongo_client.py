"""
MongoDB Client - Async Database Operations with Write Queue

CONCURRENCY FEATURES:
1. Background writer thread with write queue
2. Batch writes for efficiency
3. Thread-safe operations
4. Non-blocking database operations

This module handles all MongoDB operations with async capabilities
to avoid blocking the main application threads.
"""

import threading
import queue
import time
import atexit
from typing import Dict, Any, List, Optional, Callable
from dataclasses import dataclass
from enum import Enum
import sys
import os

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import (
    MONGODB_URI, MONGODB_DATABASE,
    MONGODB_EDGES_COLLECTION, MONGODB_TRAFFIC_HISTORY_COLLECTION,
    MONGODB_CARS_COLLECTION, DB_BATCH_SIZE, DB_WRITE_QUEUE_SIZE
)

# Try to import pymongo, provide fallback if not installed
try:
    from pymongo import MongoClient
    from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError
    PYMONGO_AVAILABLE = True
except ImportError:
    PYMONGO_AVAILABLE = False
    print("Warning: pymongo not installed. MongoDB features disabled.")


class WriteOperation(Enum):
    """Types of write operations."""
    INSERT_ONE = "insert_one"
    INSERT_MANY = "insert_many"
    UPDATE_ONE = "update_one"
    UPDATE_MANY = "update_many"
    DELETE_ONE = "delete_one"
    DELETE_MANY = "delete_many"
    UPSERT = "upsert"


@dataclass
class WriteTask:
    """A write task to be processed by the background writer."""
    operation: WriteOperation
    collection: str
    data: Any
    filter_query: Dict = None
    callback: Callable = None


class MongoDBClient:
    """
    Thread-safe MongoDB client with async write capabilities.
    
    CONCURRENCY:
    - Background writer thread for async database writes
    - Thread-safe write queue (Producer-Consumer pattern)
    - Batch writes for efficiency
    - Non-blocking operations for main threads
    """
    
    def __init__(
        self,
        uri: str = MONGODB_URI,
        database: str = MONGODB_DATABASE,
        batch_size: int = DB_BATCH_SIZE,
        queue_size: int = DB_WRITE_QUEUE_SIZE,
        auto_start: bool = True
    ):
        """
        Initialize the MongoDB client.
        
        Args:
            uri: MongoDB connection URI
            database: Database name
            batch_size: Number of writes to batch together
            queue_size: Maximum pending writes in queue
            auto_start: Whether to start background writer automatically
        """
        self.uri = uri
        self.database_name = database
        self.batch_size = batch_size
        
        # =================================================================
        # CONCURRENCY: Thread-safe write queue
        # Producers (main threads) add writes, consumer (writer thread) processes
        # =================================================================
        self._write_queue = queue.Queue(maxsize=queue_size)
        
        # MongoDB connection (created lazily)
        self._client: Optional[MongoClient] = None
        self._db = None
        self._connected = False
        self._connection_lock = threading.Lock()
        
        # Background writer
        self._writer_running = False
        self._writer_thread: Optional[threading.Thread] = None
        
        # Statistics
        self._stats_lock = threading.Lock()
        self._total_writes = 0
        self._successful_writes = 0
        self._failed_writes = 0
        self._batches_processed = 0
        
        # Register cleanup on exit
        atexit.register(self.shutdown)
        
        # Start background writer if requested
        if auto_start and PYMONGO_AVAILABLE:
            self.start_background_writer()
    
    def connect(self) -> bool:
        """
        Establish connection to MongoDB.
        
        Thread-safe: Uses lock for connection setup.
        """
        if not PYMONGO_AVAILABLE:
            print("MongoDB not available (pymongo not installed)")
            return False
        
        with self._connection_lock:
            if self._connected:
                return True
            
            try:
                self._client = MongoClient(
                    self.uri,
                    serverSelectionTimeoutMS=5000,
                    connectTimeoutMS=5000
                )
                
                # Test connection
                self._client.admin.command('ping')
                
                self._db = self._client[self.database_name]
                self._connected = True
                print(f"Connected to MongoDB: {self.database_name}")
                return True
                
            except (ConnectionFailure, ServerSelectionTimeoutError) as e:
                print(f"Failed to connect to MongoDB: {e}")
                self._connected = False
                return False
    
    def is_connected(self) -> bool:
        """Check if connected to MongoDB."""
        return self._connected and PYMONGO_AVAILABLE
    
    # =========================================================================
    # SYNCHRONOUS OPERATIONS (Direct database access)
    # =========================================================================
    
    def get_collection(self, name: str):
        """Get a collection by name. Connect if not already connected."""
        if not self._connected:
            self.connect()
        return self._db[name] if self._db else None
    
    def find_one(self, collection: str, query: Dict) -> Optional[Dict]:
        """Find a single document."""
        coll = self.get_collection(collection)
        if coll:
            return coll.find_one(query)
        return None
    
    def find_many(
        self, 
        collection: str, 
        query: Dict, 
        limit: int = 0
    ) -> List[Dict]:
        """Find multiple documents."""
        coll = self.get_collection(collection)
        if coll:
            cursor = coll.find(query)
            if limit > 0:
                cursor = cursor.limit(limit)
            return list(cursor)
        return []
    
    def insert_one_sync(self, collection: str, document: Dict) -> Optional[str]:
        """Insert a document synchronously (blocking)."""
        coll = self.get_collection(collection)
        if coll:
            result = coll.insert_one(document)
            with self._stats_lock:
                self._total_writes += 1
                self._successful_writes += 1
            return str(result.inserted_id)
        return None
    
    def insert_many_sync(self, collection: str, documents: List[Dict]) -> List[str]:
        """Insert multiple documents synchronously (blocking)."""
        coll = self.get_collection(collection)
        if coll and documents:
            result = coll.insert_many(documents)
            with self._stats_lock:
                self._total_writes += len(documents)
                self._successful_writes += len(documents)
            return [str(id) for id in result.inserted_ids]
        return []
    
    # =========================================================================
    # ASYNC OPERATIONS (Non-blocking via write queue)
    # =========================================================================
    
    def insert_one_async(
        self, 
        collection: str, 
        document: Dict,
        callback: Callable = None
    ) -> bool:
        """
        Insert a document asynchronously (non-blocking).
        
        CONCURRENCY: Adds write to queue, processed by background thread.
        Does not block the calling thread.
        
        Args:
            collection: Collection name
            document: Document to insert
            callback: Optional callback when write completes
            
        Returns:
            True if queued successfully
        """
        task = WriteTask(
            operation=WriteOperation.INSERT_ONE,
            collection=collection,
            data=document,
            callback=callback
        )
        return self._enqueue_write(task)
    
    def insert_many_async(
        self, 
        collection: str, 
        documents: List[Dict],
        callback: Callable = None
    ) -> bool:
        """Insert multiple documents asynchronously."""
        task = WriteTask(
            operation=WriteOperation.INSERT_MANY,
            collection=collection,
            data=documents,
            callback=callback
        )
        return self._enqueue_write(task)
    
    def update_one_async(
        self,
        collection: str,
        filter_query: Dict,
        update: Dict,
        upsert: bool = False,
        callback: Callable = None
    ) -> bool:
        """Update a document asynchronously."""
        task = WriteTask(
            operation=WriteOperation.UPSERT if upsert else WriteOperation.UPDATE_ONE,
            collection=collection,
            data=update,
            filter_query=filter_query,
            callback=callback
        )
        return self._enqueue_write(task)
    
    def _enqueue_write(self, task: WriteTask) -> bool:
        """
        Add a write task to the queue.
        
        CONCURRENCY: Thread-safe queue operation.
        """
        try:
            self._write_queue.put(task, timeout=0.1)
            return True
        except queue.Full:
            print("Warning: Write queue full, dropping write")
            with self._stats_lock:
                self._total_writes += 1
                self._failed_writes += 1
            return False
    
    # =========================================================================
    # BACKGROUND WRITER (Producer-Consumer pattern)
    # =========================================================================
    
    def start_background_writer(self):
        """
        Start the background writer thread.
        
        CONCURRENCY: Creates a daemon thread that continuously
        processes the write queue, batching writes for efficiency.
        """
        if self._writer_running:
            return
        
        if not self.connect():
            print("Cannot start background writer: not connected to MongoDB")
            return
        
        self._writer_running = True
        self._writer_thread = threading.Thread(
            target=self._writer_loop,
            name="mongodb_writer",
            daemon=True
        )
        self._writer_thread.start()
        print("Started MongoDB background writer")
    
    def stop_background_writer(self):
        """Stop the background writer thread."""
        self._writer_running = False
        
        # Send poison pill
        try:
            self._write_queue.put(None, timeout=1)
        except queue.Full:
            pass
        
        if self._writer_thread:
            self._writer_thread.join(timeout=5)
        
        print("Stopped MongoDB background writer")
    
    def _writer_loop(self):
        """
        Background writer loop.
        
        CONCURRENCY: Runs in its own thread, batches writes
        for efficiency, processes queue continuously.
        """
        batch: List[WriteTask] = []
        last_flush = time.time()
        flush_interval = 1.0  # Flush at least every 1 second
        
        while self._writer_running:
            try:
                # Try to get a task with timeout
                task = self._write_queue.get(timeout=0.1)
                
                if task is None:  # Poison pill
                    break
                
                batch.append(task)
                self._write_queue.task_done()
                
                # Flush if batch is full or timeout reached
                if len(batch) >= self.batch_size:
                    self._flush_batch(batch)
                    batch = []
                    last_flush = time.time()
                    
            except queue.Empty:
                # Flush partial batch on timeout
                if batch and (time.time() - last_flush) >= flush_interval:
                    self._flush_batch(batch)
                    batch = []
                    last_flush = time.time()
            except Exception as e:
                print(f"Writer loop error: {e}")
        
        # Flush remaining batch on shutdown
        if batch:
            self._flush_batch(batch)
    
    def _flush_batch(self, batch: List[WriteTask]):
        """
        Process a batch of write tasks.
        
        Groups writes by collection and operation for efficiency.
        """
        if not batch:
            return
        
        # Group by collection and operation
        groups: Dict[tuple, List[WriteTask]] = {}
        for task in batch:
            key = (task.collection, task.operation)
            if key not in groups:
                groups[key] = []
            groups[key].append(task)
        
        # Process each group
        for (collection, operation), tasks in groups.items():
            try:
                coll = self.get_collection(collection)
                if not coll:
                    continue
                
                if operation == WriteOperation.INSERT_ONE:
                    # Batch insert_one as insert_many
                    documents = [t.data for t in tasks]
                    coll.insert_many(documents)
                    
                elif operation == WriteOperation.INSERT_MANY:
                    # Flatten all documents
                    documents = []
                    for t in tasks:
                        if isinstance(t.data, list):
                            documents.extend(t.data)
                        else:
                            documents.append(t.data)
                    if documents:
                        coll.insert_many(documents)
                
                elif operation in (WriteOperation.UPDATE_ONE, WriteOperation.UPSERT):
                    # Updates must be done individually
                    for t in tasks:
                        upsert = operation == WriteOperation.UPSERT
                        coll.update_one(t.filter_query, t.data, upsert=upsert)
                
                # Update statistics
                with self._stats_lock:
                    count = len(tasks)
                    self._total_writes += count
                    self._successful_writes += count
                
                # Call callbacks
                for task in tasks:
                    if task.callback:
                        try:
                            task.callback(True, None)
                        except Exception:
                            pass
                            
            except Exception as e:
                print(f"Batch write error for {collection}: {e}")
                with self._stats_lock:
                    self._total_writes += len(tasks)
                    self._failed_writes += len(tasks)
                
                # Call callbacks with error
                for task in tasks:
                    if task.callback:
                        try:
                            task.callback(False, str(e))
                        except Exception:
                            pass
        
        with self._stats_lock:
            self._batches_processed += 1
    
    # =========================================================================
    # SPECIALIZED OPERATIONS FOR WAZE PROTOTYPE
    # =========================================================================
    
    def save_graph_edges(self, edges: List[Dict]):
        """Save graph edges to database."""
        collection = MONGODB_EDGES_COLLECTION
        
        # Clear existing edges
        coll = self.get_collection(collection)
        if coll:
            coll.delete_many({})
        
        # Insert all edges
        if edges:
            return self.insert_many_sync(collection, edges)
        return []
    
    def load_graph_edges(self) -> List[Dict]:
        """Load graph edges from database."""
        return self.find_many(MONGODB_EDGES_COLLECTION, {})
    
    def save_traffic_report(self, report: Dict):
        """Save a traffic report asynchronously."""
        report['saved_at'] = time.time()
        self.insert_one_async(MONGODB_TRAFFIC_HISTORY_COLLECTION, report)
    
    def save_traffic_reports_batch(self, reports: List[Dict]):
        """Save multiple traffic reports asynchronously."""
        for report in reports:
            report['saved_at'] = time.time()
        self.insert_many_async(MONGODB_TRAFFIC_HISTORY_COLLECTION, reports)
    
    def get_traffic_history(
        self, 
        edge_id: int = None, 
        limit: int = 100
    ) -> List[Dict]:
        """Get traffic history, optionally filtered by edge."""
        query = {}
        if edge_id is not None:
            query['edge_id'] = edge_id
        return self.find_many(MONGODB_TRAFFIC_HISTORY_COLLECTION, query, limit)
    
    def update_edge_traffic(self, edge_id: int, travel_time: float):
        """Update edge travel time in database asynchronously."""
        self.update_one_async(
            collection=MONGODB_EDGES_COLLECTION,
            filter_query={'edge_id': edge_id},
            update={'$set': {'current_travel_time': travel_time}},
            upsert=False
        )
    
    # =========================================================================
    # STATISTICS
    # =========================================================================
    
    def get_stats(self) -> Dict[str, Any]:
        """Get MongoDB client statistics."""
        with self._stats_lock:
            return {
                'connected': self._connected,
                'database': self.database_name,
                'total_writes': self._total_writes,
                'successful_writes': self._successful_writes,
                'failed_writes': self._failed_writes,
                'batches_processed': self._batches_processed,
                'queue_size': self._write_queue.qsize(),
                'writer_running': self._writer_running,
                'success_rate': (
                    self._successful_writes / self._total_writes * 100
                    if self._total_writes > 0 else 0
                )
            }
    
    def shutdown(self):
        """Shutdown the MongoDB client."""
        self.stop_background_writer()
        
        if self._client:
            self._client.close()
            self._connected = False
        
        print("MongoDB client shutdown complete")


# =============================================================================
# SINGLETON INSTANCE
# =============================================================================

# Global MongoDB client instance
_mongo_client: Optional[MongoDBClient] = None
_mongo_lock = threading.Lock()


def get_mongo_client() -> MongoDBClient:
    """
    Get the singleton MongoDB client instance.
    
    Thread-safe: Uses lock for lazy initialization.
    """
    global _mongo_client
    
    if _mongo_client is None:
        with _mongo_lock:
            if _mongo_client is None:
                _mongo_client = MongoDBClient()
    
    return _mongo_client


# =============================================================================
# TEST
# =============================================================================
if __name__ == "__main__":
    print("Testing MongoDB Client...")
    
    if not PYMONGO_AVAILABLE:
        print("Skipping test: pymongo not installed")
        print("Install with: pip install pymongo")
        sys.exit(0)
    
    # Create client
    client = MongoDBClient(auto_start=True)
    
    # Wait for connection
    time.sleep(1)
    
    if not client.is_connected():
        print("Could not connect to MongoDB. Make sure MongoDB is running.")
        print("You can start it with: docker run -d -p 27017:27017 mongo:7")
        sys.exit(0)
    
    print(f"Connected: {client.is_connected()}")
    
    # Test sync write
    print("\nTesting sync insert...")
    doc_id = client.insert_one_sync("test_collection", {
        "test": True,
        "timestamp": time.time()
    })
    print(f"Inserted document: {doc_id}")
    
    # Test async writes
    print("\nTesting async inserts (100 documents)...")
    for i in range(100):
        client.insert_one_async("test_collection", {
            "index": i,
            "timestamp": time.time()
        })
    
    # Wait for writes to complete
    print("Waiting for background writer...")
    time.sleep(3)
    
    # Get stats
    print(f"\nStats: {client.get_stats()}")
    
    # Cleanup
    client.shutdown()
