import argparse
import json
import math
import os
import logging
import time
from collections import Counter

from config import DEFAULT_QUERIES, STANFORD_DEPARTMENTS, HARVARD_SUBJECTS, RAW_COLLECTION, DB_NAME, GOLD_COLLECTION, GOLD_BACKEND
from database import Database
from crawlers.mit_ocw import MITOCWCrawler
from crawlers.coursera import CourseraCrawler
from crawlers.stanford import StanfordCrawler
from crawlers.harvard import HarvardCrawler
from silver_integration import SilverLayerBuilder
from text_preprocessor import TextPreprocessor
from multilevel_similarity import MultiLevelSimilarityEngine
from storage import get_storage

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("main")


def run_crawl(sources: list, limit: int, max_total_per_source: int = None) -> Database:
    logger.info(f"Initializing MongoDB connection (DB: '{DB_NAME}', Collection: '{RAW_COLLECTION}')...")
    db = Database(db_name=DB_NAME)

    crawler_map = {
        "mit": (MITOCWCrawler(db_instance=db), DEFAULT_QUERIES),
        "coursera": (CourseraCrawler(db_instance=db), DEFAULT_QUERIES),
        "stanford": (StanfordCrawler(db_instance=db), STANFORD_DEPARTMENTS),
        "harvard": (HarvardCrawler(db_instance=db), HARVARD_SUBJECTS),
    }

    start_time = time.time()

    for source in sources:
        if source.lower() not in crawler_map:
            logger.warning(f"Unknown source '{source}'. Available: {list(crawler_map.keys())}")
            continue

        crawler_inst, targets = crawler_map[source.lower()]
        logger.info(f"\n================ [Bronze] Running Raw Crawler: {crawler_inst.source_name.upper()} ================")
        try:
            crawler_inst.run(targets, limit_per_target=limit, max_total=max_total_per_source)
        except Exception as e:
            logger.error(f"Failed executing raw crawler '{source}': {e}", exc_info=True)

    elapsed = round(time.time() - start_time, 2)
    logger.info(f"\n================ Crawl Execution Completed in {elapsed}s ================")

    raw_coll = db.get_collection(RAW_COLLECTION)
    total_raw = raw_coll.count_documents({})
    logger.info(f"\n📊 Total documents in '{RAW_COLLECTION}': {total_raw}")
    for s in raw_coll.distinct("source"):
        logger.info(f" -> Source '{s}': {raw_coll.count_documents({'source': s})} raw courses")

    return db


def build_corpus_idfs(preprocessor: TextPreprocessor, courses: list) -> dict:
    total_docs = len(courses)
    if total_docs == 0:
        return {}

    df = Counter()
    for c in courses:
        desc_text = f"{c.get('title', '')} {c.get('description', '')} {c.get('topics', '')} {c.get('outcomes', '')}"
        for tok in set(preprocessor.tokenize_bigrams(desc_text)):
            df[tok] += 1

    return {word: math.log((1.0 + total_docs) / (1.0 + freq)) + 1.0 for word, freq in df.items()}


def save_and_export_results(gold_storage, pairwise_results: list, courses: list):
    # Convenience JSON snapshot first: gold_storage.replace_all() below inserts
    # these same dicts into Mongo, which mutates them in place with an ObjectId `_id`.
    os.makedirs("data/raw", exist_ok=True)
    report_file = "data/raw/similarity_report.json"
    report_data = {
        "total_courses_integrated": len(courses),
        "total_similar_pairs_found": len(pairwise_results),
        "top_similarity_pairs": pairwise_results
    }
    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(report_data, f, ensure_ascii=False, indent=2)
    logger.info(f"Exported similarity report to '{report_file}'.")

    # Gold layer of record: MongoDB collection `evaluation_data` (swap backend via GOLD_BACKEND/get_storage)
    gold_storage.replace_all(pairwise_results)
    logger.info(f"Saved {len(pairwise_results)} similarity pairs into Gold layer ('{GOLD_COLLECTION}', backend={GOLD_BACKEND}).")


def run_silver_and_gold(db: Database, score_threshold: float, max_pairs: int) -> list:
    logger.info("================ SILVER + GOLD ================")

    silver = SilverLayerBuilder(db=db.db)
    preprocessor = TextPreprocessor()
    similarity_engine = MultiLevelSimilarityEngine()
    gold_storage = get_storage(db.db, GOLD_COLLECTION, backend=GOLD_BACKEND)

    logger.info("[Silver] Running LAV Data Integration into 'integrated_data'...")
    mat_count = silver.transform_and_materialize()
    logger.info(f"[Silver] Materialized {mat_count} courses.")

    courses = silver.fetch_all_mediated_courses()
    logger.info(f"Retrieved {len(courses)} courses from Silver layer.")

    if len(courses) < 2:
        logger.warning("Fewer than 2 courses available for similarity evaluation.")
        return []

    logger.info("Building IDF Term Weights across Course Corpus...")
    corpus_idfs = build_corpus_idfs(preprocessor, courses)
    logger.info(f"Computed IDF vocabulary size: {len(corpus_idfs)} words.")

    logger.info("[Gold] Precomputing per-course features (tokenize once, not per pair)...")
    features = [similarity_engine.precompute(c) for c in courses]

    logger.info("[Gold] Evaluating Pairwise Multi-Level Similarity Matrix...")
    pairwise_results = []
    n = len(features)
    total_pairs = (n * (n - 1)) // 2
    evaluated = 0

    for i in range(n):
        for j in range(i + 1, n):
            sim_res = similarity_engine.evaluate_pair(features[i], features[j], corpus_idfs)
            evaluated += 1

            if sim_res["final_score"] >= score_threshold:
                pairwise_results.append(sim_res)

            if evaluated % 500000 == 0:
                logger.info(f"[Gold] ...{evaluated}/{total_pairs} pairs evaluated")

    logger.info(f"[Gold] Evaluated {evaluated}/{total_pairs} course pairs.")

    pairwise_results.sort(key=lambda x: x["final_score"], reverse=True)
    if max_pairs:
        pairwise_results = pairwise_results[:max_pairs]

    logger.info(f"Retained top {len(pairwise_results)} course pairs (final_score >= {score_threshold}).")

    save_and_export_results(gold_storage, pairwise_results, courses)
    return pairwise_results


def main():
    parser = argparse.ArgumentParser(description="Course Similarity Pipeline: Bronze (crawl) -> Silver (LAV integration) -> Gold (similarity evaluation)")
    parser.add_argument("--limit", type=int, default=100, help="Maximum number of raw course records to fetch per query/department")
    parser.add_argument("--max-total-per-source", type=int, default=None, help="Maximum total number of course records to fetch per source across all queries")
    parser.add_argument("--sources", nargs="+", default=["mit", "coursera", "stanford", "harvard"], help="List of sources to crawl")
    parser.add_argument("--skip-crawl", action="store_true", help="Skip Bronze extraction, reuse raw_courses already in MongoDB")
    parser.add_argument("--crawl-only", action="store_true", help="Only run Bronze extraction, skip Silver/Gold")
    parser.add_argument("--score-threshold", type=float, default=0.15, help="Minimum final_score to keep a course pair in the Gold layer")
    parser.add_argument("--max-pairs", type=int, default=500, help="Maximum number of course pairs to keep in the Gold layer")
    args = parser.parse_args()

    if not args.skip_crawl:
        db = run_crawl(args.sources, args.limit, max_total_per_source=args.max_total_per_source)
    else:
        logger.info("Skipping Bronze extraction (--skip-crawl); reusing existing raw_courses.")
        db = Database(db_name=DB_NAME)

    if args.crawl_only:
        return

    results = run_silver_and_gold(db, score_threshold=args.score_threshold, max_pairs=args.max_pairs)

    print("\n================ TOP 5 MOST SIMILAR COURSE PAIRS ================")
    for idx, pair in enumerate(results[:5], 1):
        print(f"\n[{idx}] Score: {pair['final_score']} | Title Sim: {pair['sim_title']} | Desc Sim: {pair['sim_desc']} | Topic Sim: {pair['sim_topics']}")
        print(f"    Course 1 ({pair['source_1']}): {pair['course_title_1']}")
        print(f"    Course 2 ({pair['source_2']}): {pair['course_title_2']}")


if __name__ == "__main__":
    main()
