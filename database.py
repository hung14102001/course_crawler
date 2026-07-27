import logging
from pymongo import MongoClient, ASCENDING, UpdateOne
from config import MONGO_URI, DB_NAME, RAW_COLLECTION

logger = logging.getLogger(__name__)

class Database:
    def __init__(self, uri=MONGO_URI, db_name=DB_NAME):
        self.client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        self.db = self.client[db_name]
        self.db_catalog = self.client["course_catalog"]
        self._setup_indexes()

    def _setup_indexes(self):
        # Compound unique index on (source, url) for raw_courses
        self.db[RAW_COLLECTION].create_index([("source", ASCENDING), ("url", ASCENDING)], unique=True)
        
        # Source collection name mapping
        source_collections = {
            "mit": "mit_ocw",
            "coursera": "coursera",
            "stanford": "stanford",
            "edx": "edx",
            "udemy": "udemy"
        }

        for src, coll_name in source_collections.items():
            self.db[coll_name].create_index([("source", ASCENDING), ("url", ASCENDING)], unique=True)
            self.db_catalog[coll_name].create_index([("source", ASCENDING), ("url", ASCENDING)], unique=True)

        logger.info(f"MongoDB indexes initialized across databases '{DB_NAME}' and 'course_catalog'.")

    def get_collection(self, collection_name: str = RAW_COLLECTION, db_target="syllabus"):
        if db_target == "course_catalog":
            return self.db_catalog[collection_name]
        return self.db[collection_name]

    def upsert_raw(self, docs: list, collection_name: str = RAW_COLLECTION):
        if not docs:
            return 0

        source_coll_map = {
            "mit": "mit_ocw",
            "coursera": "coursera",
            "stanford": "stanford",
            "edx": "edx",
            "udemy": "udemy"
        }

        # 1. Bulk write to syllabus.raw_courses
        ops_raw = []
        for doc in docs:
            source = doc.get("source")
            url = doc.get("url")
            if source and url:
                ops_raw.append(
                    UpdateOne({"source": source, "url": url}, {"$set": doc}, upsert=True)
                )

        if ops_raw:
            self.db[RAW_COLLECTION].bulk_write(ops_raw, ordered=False)

        # 2. Bulk write to source-specific collections in BOTH 'syllabus' and 'course_catalog' databases
        grouped_by_source = {}
        for doc in docs:
            src = doc.get("source", "").lower()
            coll_target = source_coll_map.get(src, src)
            grouped_by_source.setdefault(coll_target, []).append(doc)

        total_processed = len(docs)
        for coll_target, s_docs in grouped_by_source.items():
            ops_src = []
            for d in s_docs:
                url = d.get("url")
                if url:
                    ops_src.append(
                        UpdateOne({"url": url}, {"$set": d}, upsert=True)
                    )
            if ops_src:
                self.db[coll_target].bulk_write(ops_src, ordered=False)
                self.db_catalog[coll_target].bulk_write(ops_src, ordered=False)

        logger.info(f"Upserted {total_processed} detailed course documents across all MongoDB databases ('syllabus' & 'course_catalog').")
        return total_processed

    def count_documents(self, collection_name: str = RAW_COLLECTION, db_target="syllabus"):
        return self.get_collection(collection_name, db_target=db_target).count_documents({})
