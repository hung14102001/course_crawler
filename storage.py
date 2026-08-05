"""Storage abstraction for the medallion layers (Bronze/Silver/Gold).

Only MongoDB is wired up today. Moving one layer (typically Gold) to DuckDB or
any other store later means adding one class here and one branch in
get_storage() - callers (main.py, silver_integration.py) never change.
"""
from abc import ABC, abstractmethod


class LayerStorage(ABC):
    @abstractmethod
    def replace_all(self, records: list):
        """Atomically replace the layer's contents with `records`."""

    @abstractmethod
    def fetch_all(self) -> list:
        """Return every record currently in the layer."""


class MongoLayerStorage(LayerStorage):
    def __init__(self, db, collection_name: str):
        self.coll = db[collection_name]

    def replace_all(self, records: list):
        self.coll.delete_many({})
        if records:
            self.coll.insert_many(records)

    def fetch_all(self) -> list:
        return list(self.coll.find({}, {"_id": 0}))


def get_storage(db, collection_name: str, backend: str = "mongo") -> LayerStorage:
    if backend == "mongo":
        return MongoLayerStorage(db, collection_name)
    raise ValueError(f"Unsupported storage backend '{backend}' for collection '{collection_name}'")
