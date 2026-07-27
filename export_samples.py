import os
import json
from bson import json_util
from database import Database
from config import DB_NAME, RAW_COLLECTION

def export_raw_samples(out_dir: str = "/home/hunglt26/dev/course_crawler/data/raw", limit_per_source: int = 10):
    os.makedirs(out_dir, exist_ok=True)
    db = Database(db_name=DB_NAME)
    coll = db.get_collection(RAW_COLLECTION)

    sources = coll.distinct("source")
    if not sources:
        sources = ["mit", "coursera", "stanford", "edx", "udemy"]

    all_samples = []

    for s in sources:
        docs = list(coll.find({"source": s}).limit(limit_per_source))
        if not docs:
            # Fallback query if source string varies
            docs = list(coll.find({"source": {"$regex": f"^{s}", "$options": "i"}}).limit(limit_per_source))

        clean_docs = json.loads(json_util.dumps(docs))
        out_file = os.path.join(out_dir, f"{s}_sample.json")
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(clean_docs, f, ensure_ascii=False, indent=2)
        print(f"Exported {len(clean_docs)} samples for source '{s}' -> {out_file}")
        all_samples.extend(clean_docs)

    all_out_file = os.path.join(out_dir, "raw_courses_samples.json")
    with open(all_out_file, "w", encoding="utf-8") as f:
        json.dump(all_samples, f, ensure_ascii=False, indent=2)
    print(f"Exported total {len(all_samples)} samples across all sources -> {all_out_file}")

if __name__ == "__main__":
    export_raw_samples()
