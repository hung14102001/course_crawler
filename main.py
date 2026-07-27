import argparse
import logging
import time
from config import DEFAULT_QUERIES, STANFORD_DEPARTMENTS, RAW_COLLECTION, DB_NAME
from database import Database
from crawlers.mit_ocw import MITOCWCrawler
from crawlers.coursera import CourseraCrawler
from crawlers.stanford import StanfordCrawler
from crawlers.edx import EdxCrawler
from crawlers.udemy import UdemyCrawler

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("MainRawRunner")

def main():
    parser = argparse.ArgumentParser(description="Multi-Source Raw Course Crawler (Matching course-similarity architecture)")
    parser.add_argument("--limit", type=int, default=20, help="Maximum number of raw course records to fetch per query/department")
    parser.add_argument("--sources", nargs="+", default=["mit", "coursera", "stanford", "edx", "udemy"], help="List of sources to crawl")
    args = parser.parse_args()

    logger.info(f"Initializing MongoDB connection (DB: '{DB_NAME}', Collection: '{RAW_COLLECTION}')...")
    db = Database(db_name=DB_NAME)

    crawler_map = {
        "mit": (MITOCWCrawler(db_instance=db), DEFAULT_QUERIES[:4]),
        "coursera": (CourseraCrawler(db_instance=db), DEFAULT_QUERIES[:4]),
        "stanford": (StanfordCrawler(db_instance=db), STANFORD_DEPARTMENTS[:4]),
        "edx": (EdxCrawler(db_instance=db), ["computer science", "mathematics"]),
        "udemy": (UdemyCrawler(db_instance=db), ["computer science", "mathematics"]),
    }

    start_time = time.time()

    for source in args.sources:
        if source.lower() not in crawler_map:
            logger.warning(f"Unknown source '{source}'. Available: {list(crawler_map.keys())}")
            continue

        crawler_inst, targets = crawler_map[source.lower()]
        logger.info(f"\n================ Running Raw Crawler: {crawler_inst.source_name.upper()} ================")
        try:
            crawler_inst.run(targets, limit_per_target=args.limit)
        except Exception as e:
            logger.error(f"Failed executing raw crawler '{source}': {e}", exc_info=True)

    elapsed = round(time.time() - start_time, 2)
    logger.info(f"\n================ Crawl Execution Completed in {elapsed}s ================")

    # MongoDB Summary
    raw_coll = db.get_collection(RAW_COLLECTION)
    total_raw = raw_coll.count_documents({})
    logger.info(f"\n📊 Total documents in '{RAW_COLLECTION}': {total_raw}")

    # Breakdown by source
    sources_in_db = raw_coll.distinct("source")
    for s in sources_in_db:
        count_s = raw_coll.count_documents({"source": s})
        logger.info(f" -> Source '{s}': {count_s} raw courses")

if __name__ == "__main__":
    main()
