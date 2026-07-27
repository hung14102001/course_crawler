import os
import json
import math
import logging
from collections import Counter
from lav_duckdb_integration import LAVDataIntegrator
from text_preprocessor import TextPreprocessor
from multilevel_similarity import MultiLevelSimilarityEngine
from database import Database
from config import DB_NAME

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("CourseSimilarityPipeline")

class CourseSimilarityPipeline:
    def __init__(self, duckdb_path="data/course_catalog.duckdb"):
        self.duckdb_path = duckdb_path
        self.integrator = LAVDataIntegrator(db_path=duckdb_path)
        self.preprocessor = TextPreprocessor()
        self.similarity_engine = MultiLevelSimilarityEngine()

    def build_corpus_idfs(self, courses: list) -> dict:
        total_docs = len(courses)
        if total_docs == 0:
            return {}

        df = Counter()
        for c in courses:
            desc_text = f"{c.get('title', '')} {c.get('description', '')} {c.get('topics', '')} {c.get('outcomes', '')}"
            tokens = set(self.preprocessor.tokenize(desc_text))
            for tok in tokens:
                df[tok] += 1

        idfs = {}
        for word, freq in df.items():
            idfs[word] = math.log((1.0 + total_docs) / (1.0 + freq)) + 1.0
        return idfs

    def run(self, score_threshold: float = 0.15, max_pairs: int = 500) -> list:
        logger.info("================ STARTING COURSE SIMILARITY PIPELINE ================")

        # Step 1: Tầng 2 - LAV Integration Layer with DuckDB
        logger.info("[Tầng 2] Running LAV Data Integration & DuckDB Materialization...")
        mat_count = self.integrator.transform_and_materialize()
        logger.info(f"[Tầng 2] Materialized {mat_count} courses into DuckDB.")

        courses = self.integrator.fetch_all_mediated_courses()
        logger.info(f"Retrieved {len(courses)} courses from DuckDB Mediated Schema.")

        if len(courses) < 2:
            logger.warning("Fewer than 2 courses available for similarity evaluation.")
            return []

        # Step 2: Tầng 3 - Text Preprocessing & IDF Computation
        logger.info("[Tầng 3] Building IDF Term Weights across Course Corpus...")
        corpus_idfs = self.build_corpus_idfs(courses)
        logger.info(f"[Tầng 3] Computed IDF vocabulary size: {len(corpus_idfs)} words.")

        # Step 3: Tầng 4 - Multi-Level Similarity Evaluation
        logger.info("[Tầng 4] Evaluating Pairwise Multi-Level Similarity Matrix...")
        pairwise_results = []
        n = len(courses)
        total_pairs = (n * (n - 1)) // 2
        evaluated = 0

        for i in range(n):
            for j in range(i + 1, n):
                c1 = courses[i]
                c2 = courses[j]

                # Evaluate pairwise similarity
                sim_res = self.similarity_engine.evaluate_pair_similarity(c1, c2, corpus_idfs)
                evaluated += 1

                if sim_res["final_score"] >= score_threshold:
                    pairwise_results.append(sim_res)

        logger.info(f"[Tầng 4] Evaluated {evaluated}/{total_pairs} course pairs.")

        # Sort pairs by final_score descending
        pairwise_results.sort(key=lambda x: x["final_score"], reverse=True)
        if max_pairs:
            pairwise_results = pairwise_results[:max_pairs]

        logger.info(f"Retained top {len(pairwise_results)} course pairs (final_score >= {score_threshold}).")

        # Step 4: Save & Export Results
        self.save_and_export_results(pairwise_results, courses)
        return pairwise_results

    def save_and_export_results(self, pairwise_results: list, courses: list):
        # 1. Export JSON Report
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

        # 2. Save into MongoDB collection 'course_similarity'
        try:
            db = Database(db_name=DB_NAME)
            sim_coll = db.get_collection("course_similarity")
            sim_coll.delete_many({}) # Refresh collection
            if pairwise_results:
                sim_coll.insert_many(pairwise_results)
            logger.info(f"Saved {len(pairwise_results)} similarity pairs into MongoDB collection '{DB_NAME}.course_similarity'.")
        except Exception as e:
            logger.warning(f"Could not save similarity pairs to MongoDB: {e}")

    def close(self):
        self.integrator.close()

if __name__ == "__main__":
    pipeline = CourseSimilarityPipeline()
    results = pipeline.run(score_threshold=0.10)
    print("\n================ TOP 5 MOST SIMILAR COURSE PAIRS ================")
    for idx, pair in enumerate(results[:5], 1):
        print(f"\n[{idx}] Score: {pair['final_score']} | Title Sim: {pair['sim_title']} | Desc Sim: {pair['sim_desc']} | Topic Sim: {pair['sim_topics']}")
        print(f"    Course 1 ({pair['source_1']}): {pair['course_title_1']}")
        print(f"    Course 2 ({pair['source_2']}): {pair['course_title_2']}")
    pipeline.close()
