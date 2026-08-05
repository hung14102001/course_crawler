import logging
from pymongo import MongoClient, ASCENDING, UpdateOne
from config import MONGO_URI, DB_NAME, RAW_COLLECTION

logger = logging.getLogger(__name__)

class Database:
    def __init__(self, uri=MONGO_URI, db_name=DB_NAME):
        self.client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        self.db = self.client[db_name]
        self._setup_indexes()

    def _setup_indexes(self):
        # Bronze layer: compound unique index on (source, url) for raw_courses
        self.db[RAW_COLLECTION].create_index([("source", ASCENDING), ("url", ASCENDING)], unique=True)
        logger.info(f"MongoDB indexes initialized on database '{DB_NAME}'.")

    def get_collection(self, collection_name: str = RAW_COLLECTION):
        return self.db[collection_name]

    def upsert_raw(self, docs: list, collection_name: str = RAW_COLLECTION):
        if not docs:
            return 0

        ops = []
        for doc in docs:
            source = doc.get("source")
            url = doc.get("url")
            if source and url:
                ops.append(UpdateOne({"source": source, "url": url}, {"$set": doc}, upsert=True))

        if ops:
            self.db[collection_name].bulk_write(ops, ordered=False)

        logger.info(f"Upserted {len(ops)} raw course documents into '{DB_NAME}.{collection_name}'.")
        return len(ops)

    def count_documents(self, collection_name: str = RAW_COLLECTION):
        return self.get_collection(collection_name).count_documents({})
