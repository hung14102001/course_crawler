import csv
import json
import math
import os
import time
from collections import Counter
import numpy as np

from database import Database
from config import DB_NAME, SILVER_COLLECTION, GOLD_COLLECTION, GOLD_BACKEND
from silver_integration import SilverLayerBuilder
from text_preprocessor import TextPreprocessor
from multilevel_similarity import MultiLevelSimilarityEngine
from storage import get_storage


def otsu_threshold(scores: np.ndarray) -> float:
    """Otsu 1D thresholding algorithm from method 1 (di approach)."""
    if len(scores) == 0:
        return 0.5
    counts, bin_edges = np.histogram(scores, bins=100, range=(0.0, 1.0))
    bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2.0
    weight1 = np.cumsum(counts)
    weight2 = np.cumsum(counts[::-1])[::-1]
    mean1 = np.cumsum(counts * bin_centers) / np.maximum(weight1, 1)
    mean2 = (np.cumsum((counts * bin_centers)[::-1]) / np.maximum(weight2[::-1], 1))[::-1]
    variance = weight1[:-1] * weight2[1:] * (mean1[:-1] - mean2[1:]) ** 2
    idx = np.argmax(variance)
    return float(bin_centers[idx])


def classify_match(score: float, threshold: float) -> tuple:
    """Classify match into granular tiers based on similarity score."""
    if score >= 0.85:
        return "EXACT_MATCH", "Trùng lặp hoàn toàn", "Auto-Merge"
    elif score >= 0.70:
        return "EQUIVALENT", "Tương đương học phần", "Credit Transfer"
    elif score >= threshold:
        return "PARTIALLY_SIMILAR", "Tương đồng một phần", "Prerequisite / Elective"
    else:
        return "DISTINCT", "Khác biệt hoàn toàn", "No Action"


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


def main():
    print("================ 1. NẠP DỮ LIỆU TỪ SILVER LAYER ================")
    db = Database(db_name=DB_NAME)
    silver = SilverLayerBuilder(db=db.db)
    
    # Materialize & retrieve mediated courses
    silver.transform_and_materialize()
    courses = silver.fetch_all_mediated_courses()
    print(f"Tổng số môn học thu thập từ Silver Layer: {len(courses)} môn.")

    raw_coll = db.get_collection("raw_courses")
    url_map = {}
    for rc in raw_coll.find({}, {"_id": 1, "title": 1, "url": 1}):
        url_map[str(rc["_id"])] = rc.get("url", "")
        if rc.get("title"):
            url_map[rc["title"]] = rc.get("url", "")

    preprocessor = TextPreprocessor()
    similarity_engine = MultiLevelSimilarityEngine()

    print("\n================ 2. TÍNH TOÁN ĐỘ TƯƠNG ĐỒNG TOÀN BỘ MA TRẬN ================")
    corpus_idfs = build_corpus_idfs(preprocessor, courses)
    features = [similarity_engine.precompute(c) for c in courses]

    pairwise_results = []
    n = len(features)
    total_pairs = (n * (n - 1)) // 2
    print(f"Tổng số cặp so sánh: {total_pairs} cặp.")

    start_time = time.time()
    for i in range(n):
        for j in range(i + 1, n):
            sim_res = similarity_engine.evaluate_pair(features[i], features[j], corpus_idfs)
            
            # Attach original URLs
            c1_raw = features[i]["raw"]
            c2_raw = features[j]["raw"]
            sim_res["url_1"] = c1_raw.get("url") or url_map.get(c1_raw.get("title"), "")
            sim_res["url_2"] = c2_raw.get("url") or url_map.get(c2_raw.get("title"), "")
            
            if sim_res["final_score"] >= 0.15:
                pairwise_results.append(sim_res)

    elapsed = round(time.time() - start_time, 2)
    print(f"-> Hoàn tất đánh giá {total_pairs} cặp trong {elapsed} giây.")
    print(f"-> Giữ lại {len(pairwise_results)} cặp có final_score >= 0.15.")

    print("\n================ 3. TỰ ĐỘNG DÒ NGƯỠNG (BƯỚC 1 CÁCH DI - OTSU METHOD) ================")
    scores = np.array([p["final_score"] for p in pairwise_results])
    auto_tau = otsu_threshold(scores)
    print(f"-> Ngưỡng tự động tối ưu (Otsu Threshold τ): {auto_tau:.4f}")

    print("\n================ 4. PHÂN HẠNG VÀ ĐỔ DỮ LIỆU RA CSV ================")
    pairwise_results.sort(key=lambda x: x["final_score"], reverse=True)

    os.makedirs("data/raw", exist_ok=True)
    csv_file = "data/raw/course_similarity_results.csv"

    fieldnames = [
        "pair_id",
        "final_score",
        "is_duplicate",
        "match_category",
        "category_label_vi",
        "recommended_action",
        "course_id_1",
        "course_title_1",
        "source_1",
        "url_1",
        "course_id_2",
        "course_title_2",
        "source_2",
        "url_2",
        "sim_title",
        "sim_desc",
        "sim_topics",
        "sim_outcomes",
        "sim_prereqs",
        "sim_provider",
        "sim_level"
    ]

    with open(csv_file, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for p in pairwise_results:
            score = p["final_score"]
            is_dup = score >= auto_tau
            cat_code, cat_vi, action = classify_match(score, auto_tau)

            row = {
                "pair_id": f"{p['course_id_1']}___{p['course_id_2']}",
                "final_score": score,
                "is_duplicate": is_dup,
                "match_category": cat_code,
                "category_label_vi": cat_vi,
                "recommended_action": action,
                "course_id_1": p["course_id_1"],
                "course_title_1": p["course_title_1"],
                "source_1": p["source_1"],
                "url_1": p.get("url_1", ""),
                "course_id_2": p["course_id_2"],
                "course_title_2": p["course_title_2"],
                "source_2": p["source_2"],
                "url_2": p.get("url_2", ""),
                "sim_title": p["sim_title"],
                "sim_desc": p["sim_desc"],
                "sim_topics": p["sim_topics"],
                "sim_outcomes": p["sim_outcomes"],
                "sim_prereqs": p["sim_prereqs"],
                "sim_provider": p["sim_provider"],
                "sim_level": p["sim_level"]
            }
            writer.writerow(row)

    print(f"✅ Đã đổ {len(pairwise_results)} dòng dữ liệu ra file CSV: '{csv_file}'")

    # Update Gold Storage in MongoDB as well
    gold_storage = get_storage(db.db, GOLD_COLLECTION, backend=GOLD_BACKEND)
    gold_storage.replace_all(pairwise_results[:500])
    print(f"Saved top 500 similarity pairs into Gold layer collection '{GOLD_COLLECTION}'.")


if __name__ == "__main__":
    main()
