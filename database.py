import logging
from pymongo import MongoClient, ASCENDING, UpdateOne
from config import MONGO_URI, BRONZE_DB, SOURCES

logger = logging.getLogger(__name__)

_client = None


def get_client(uri: str = MONGO_URI) -> MongoClient:
    """One MongoClient (connection pool) shared by every layer database."""
    global _client
    if _client is None:
        _client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    return _client


class Database:
    """Bronze-layer raw storage: one collection per source in the bronze database."""

    def __init__(self, uri: str = MONGO_URI, db_name: str = BRONZE_DB):
        self.client = get_client(uri)
        self.db = self.client[db_name]
        self._setup_indexes()

    def _setup_indexes(self):
        for source in SOURCES:
            self.db[source].create_index([("url", ASCENDING)], unique=True)
        logger.info(f"MongoDB indexes initialized on database '{self.db.name}' for sources {SOURCES}.")

    def get_collection(self, source: str):
        return self.db[source]

    def upsert_raw(self, docs: list) -> int:
        if not docs:
            return 0

        by_source = {}
        for doc in docs:
            if doc.get("source") and doc.get("url"):
                by_source.setdefault(doc["source"], []).append(doc)

        total = 0
        for source, group in by_source.items():
            ops = [UpdateOne({"url": d["url"]}, {"$set": d}, upsert=True) for d in group]
            self.db[source].bulk_write(ops, ordered=False)
            total += len(ops)

        logger.info(f"Upserted {total} raw course documents into '{self.db.name}' ({list(by_source)}).")
        return total

    def count_documents(self, source: str) -> int:
        return self.get_collection(source).count_documents({})
