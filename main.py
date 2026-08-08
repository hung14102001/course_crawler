import argparse
import json
import os
import logging
import time

from config import DEFAULT_QUERIES, STANFORD_DEPARTMENTS, HARVARD_SUBJECTS, SOURCES, SOURCE_LIMITS, BRONZE_DB, GOLD_DB, GOLD_COLLECTION
from database import Database
from crawlers.mit_ocw import MITOCWCrawler
from crawlers.coursera import CourseraCrawler
from crawlers.stanford import StanfordCrawler
from crawlers.harvard import HarvardCrawler
from silver_integration import SilverLayerBuilder
from text_preprocessor import TextPreprocessor, CorpusIDF
from multilevel_similarity import MultiLevelSimilarityEngine, OVERLAP_CUTS, OVERLAP_LEVELS
from storage import LayerStorage

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("main")


def run_crawl(sources: list, limit: int = None) -> Database:
    """limit=None uses the per-source values in SOURCE_LIMITS (balanced corpus);
    an explicit --limit overrides them for every source."""
    logger.info(f"Initializing MongoDB connection (Bronze DB: '{BRONZE_DB}')...")
    db = Database(db_name=BRONZE_DB)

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
        per_target = limit if limit is not None else SOURCE_LIMITS.get(source.lower(), 10)
        logger.info(f"\n================ [Bronze] Running Raw Crawler: {crawler_inst.source_name.upper()} "
                    f"({len(targets)} targets x {per_target}) ================")
        try:
            crawler_inst.run(targets, limit_per_target=per_target)
        except Exception as e:
            logger.error(f"Failed executing raw crawler '{source}': {e}", exc_info=True)

    elapsed = round(time.time() - start_time, 2)
    logger.info(f"\n================ Crawl Execution Completed in {elapsed}s ================")

    total_raw = 0
    for source in SOURCES:
        n = db.count_documents(source)
        total_raw += n
        logger.info(f" -> Source '{source}': {n} raw courses")
    logger.info(f"\n📊 Total documents in Bronze DB '{BRONZE_DB}': {total_raw}")

    return db


def run_silver_and_gold(db: Database, score_threshold: float, max_pairs: int, rebuild_idf: bool = False) -> list:
    logger.info("================ SILVER + GOLD ================")

    silver = SilverLayerBuilder(client=db.client)
    preprocessor = TextPreprocessor()
    similarity_engine = MultiLevelSimilarityEngine()
    gold_storage = LayerStorage(db.client[GOLD_DB], GOLD_COLLECTION)

    logger.info("[Silver] Running LAV Data Integration into per-source Silver collections...")
    mat_count = silver.transform_and_materialize()
    logger.info(f"[Silver] Materialized {mat_count} courses.")

    courses = silver.fetch_all_mediated_courses()
    logger.info(f"Retrieved {len(courses)} courses from Silver layer.")

    if len(courses) < 2:
        logger.warning("Fewer than 2 courses available for similarity evaluation.")
        return []

    corpus_idfs = CorpusIDF.load_or_build(preprocessor, courses, rebuild=rebuild_idf)
    logger.info(f"Corpus IDF: {len(corpus_idfs)} words ({'rebuilt' if rebuild_idf else 'frozen'}).")

    logger.info("[Gold] Precomputing per-course features (tokenize once, not per pair)...")
    features = [similarity_engine.precompute(c) for c in courses]

    logger.info("[Gold] Evaluating Pairwise Multi-Level Similarity Matrix...")
    pairwise_results = []
    n = len(features)
    total_pairs = (n * (n - 1)) // 2
    evaluated = 0
    # Counted over every pair, not over what survives --max-pairs: the top slice is
    # all duplicates by construction, so counting there would say nothing about the
    # corpus and hide the partial-overlap band entirely.
    band_counts = [0] * len(OVERLAP_LEVELS)

    for i in range(n):
        for j in range(i + 1, n):
            sim_res = similarity_engine.evaluate_pair(features[i], features[j], corpus_idfs)
            evaluated += 1
            band_counts[sim_res["overlap_level"]] += 1

            if sim_res["final_score"] >= score_threshold:
                pairwise_results.append(sim_res)

            if evaluated % 500000 == 0:
                logger.info(f"[Gold] ...{evaluated}/{total_pairs} pairs evaluated")

    logger.info(f"[Gold] Evaluated {evaluated}/{total_pairs} course pairs.")
    for level, name in enumerate(OVERLAP_LEVELS):
        logger.info(f"  [Gold] level {level} ({name}): {band_counts[level]} pairs "
                    f"({100 * band_counts[level] / max(1, evaluated):.2f}%)")

    pairwise_results.sort(key=lambda x: x["final_score"], reverse=True)
    if max_pairs:
        pairwise_results = pairwise_results[:max_pairs]

    logger.info(f"Retained top {len(pairwise_results)} course pairs (final_score >= {score_threshold}).")

    # JSON snapshot first: replace_all() below inserts these same dicts into Mongo,
    # which mutates them in place with an ObjectId `_id`.
    os.makedirs("data/raw", exist_ok=True)
    with open("data/raw/similarity_report.json", "w", encoding="utf-8") as f:
        json.dump({"total_courses_integrated": len(courses),
                   "total_pairs_evaluated": evaluated,
                   "overlap_level_counts": dict(zip(OVERLAP_LEVELS, band_counts)),
                   "total_similar_pairs_found": len(pairwise_results),
                   "top_similarity_pairs": pairwise_results}, f, ensure_ascii=False, indent=2)

    gold_storage.replace_all(pairwise_results)
    logger.info(f"[Gold] Saved {len(pairwise_results)} pairs to '{GOLD_COLLECTION}' + data/raw/similarity_report.json.")
    return pairwise_results


def main():
    parser = argparse.ArgumentParser(description="Course Similarity Pipeline: Bronze (crawl) -> Silver (LAV integration) -> Gold (similarity evaluation)")
    parser.add_argument("--limit", type=int, default=None, help="Override the per-source SOURCE_LIMITS with one value for every source")
    parser.add_argument("--sources", nargs="+", default=["mit", "coursera", "stanford", "harvard"], help="List of sources to crawl")
    parser.add_argument("--skip-crawl", action="store_true", help="Skip Bronze extraction, reuse raw_courses already in MongoDB")
    parser.add_argument("--crawl-only", action="store_true", help="Only run Bronze extraction, skip Silver/Gold")
    parser.add_argument("--score-threshold", type=float, default=OVERLAP_CUTS[0],
                        help=f"Minimum final_score to keep a pair in the Gold layer. Defaults to the "
                             f"lower overlap cut ({OVERLAP_CUTS[0]}), below which a pair is graded "
                             f"'{OVERLAP_LEVELS[0]}' - keeping those would store non-overlapping pairs")
    parser.add_argument("--max-pairs", type=int, default=None,
                        help="Cap on pairs kept in the Gold layer. Uncapped by default: a cap keeps only "
                             "the highest-scoring pairs, which are all graded 'duplicate', so the "
                             "partial-overlap band would never reach the Gold layer at all")
    parser.add_argument("--rebuild-idf", action="store_true",
                        help="Refreeze the corpus IDF from the current Silver layer. Rescores every pair, "
                             "so any gold labels and calibrated threshold must be re-derived afterwards.")
    args = parser.parse_args()

    if not args.skip_crawl:
        db = run_crawl(args.sources, args.limit)
    else:
        logger.info(f"Skipping Bronze extraction (--skip-crawl); reusing existing Bronze DB '{BRONZE_DB}'.")
        db = Database(db_name=BRONZE_DB)

    if args.crawl_only:
        return

    run_silver_and_gold(db, score_threshold=args.score_threshold, max_pairs=args.max_pairs,
                        rebuild_idf=args.rebuild_idf)


if __name__ == "__main__":
    main()
