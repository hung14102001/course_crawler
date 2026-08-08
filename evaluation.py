"""Evaluation harness: gold-label sampling, LLM-as-a-Judge auto-labeling,
F1-Score Maximization threshold optimization, weight/feature ablation, threshold calibration.

Without ground truth, "trọng số nào đúng" and "ngưỡng bao nhiêu" are guesses. This
module makes both decisions from data:

1. --sample-pool   Sample course pairs spread across the whole score range into data/gold_labels.csv.
2. --llm-judge     Automated LLM-as-a-Judge ground truth annotation (Gemini/OpenAI or Heuristic fallback).
3. --f1-max        F1-Score Maximization: find optimal threshold theta* and print confusion matrix & PR metrics.
4. --ablate        Score several weight configurations by Average Precision.
5. --calibrate     Build a null distribution from random cross-source pairs for tail-probability threshold.
6. --auto-eval     Run the full automated pipeline end-to-end in one command.

Usage:
    python evaluation.py --auto-eval --n 100
    # OR step by step:
    python evaluation.py --sample-pool --n 100
    python evaluation.py --llm-judge
    python evaluation.py --f1-max
    python evaluation.py --ablate
"""
import argparse
import csv
import json
import math
import os
import random
import logging
import requests
from collections import Counter

from silver_integration import SilverLayerBuilder
from multilevel_similarity import MultiLevelSimilarityEngine
from text_preprocessor import TextPreprocessor

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("evaluation")

GOLD_CSV = "data/gold_labels.csv"
SIM_FIELDS = ["sim_title", "sim_desc", "sim_syllabus"]
WEIGHT_KEYS = ["w_title", "w_desc", "w_syllabus"]


class LLMJudge:
    """LLM-as-a-Judge for automated course syllabus equivalence labeling.
    Supports Gemini API, OpenAI API, or fallback heuristic evaluation."""

    def __init__(self, api_key: str = None, provider: str = "gemini"):
        self.provider = provider.lower()
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("OPENAI_API_KEY")

    def judge_pair(self, title1: str, desc1: str, src1: str, title2: str, desc2: str, src2: str, sim_features: dict = None) -> tuple:
        """Returns (label: int, reason: str) where label is 1 (duplicate) or 0 (different)."""
        if self.api_key and self.provider == "gemini":
            return self._judge_gemini(title1, desc1, src1, title2, desc2, src2)
        elif self.api_key and self.provider == "openai":
            return self._judge_openai(title1, desc1, src1, title2, desc2, src2)
        else:
            return self._judge_heuristic(title1, desc1, title2, desc2, sim_features)

    def _judge_gemini(self, title1: str, desc1: str, src1: str, title2: str, desc2: str, src2: str) -> tuple:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={self.api_key}"
        prompt = f"""You are an academic curriculum expert evaluating course syllabus equivalence.
Determine if Course 1 and Course 2 cover equivalent or substantially overlapping course topics.

Course 1 ({src1}):
Title: {title1}
Description/Topics: {desc1[:500]}

Course 2 ({src2}):
Title: {title2}
Description/Topics: {desc2[:500]}

Respond ONLY in valid JSON format:
{{"label": 1, "reason": "Explanation"}} if they cover equivalent/substantially overlapping course topics.
{{"label": 0, "reason": "Explanation"}} if they are different courses.
"""
        try:
            resp = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=10)
            if resp.status_code == 200:
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                clean_text = text.replace("```json", "").replace("```", "").strip()
                data = json.loads(clean_text)
                return int(data.get("label", 0)), data.get("reason", "LLM evaluation")
        except Exception as e:
            logger.warning(f"Gemini API call failed: {e}. Falling back to heuristic judge.")
        return self._judge_heuristic(title1, desc1, title2, desc2)

    def _judge_openai(self, title1: str, desc1: str, src1: str, title2: str, desc2: str, src2: str) -> tuple:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        prompt = f"""Compare two course syllabi and respond ONLY with JSON: {{"label": 1, "reason": "..."}} or {{"label": 0, "reason": "..."}}.
Course 1 ({src1}): {title1} - {desc1[:300]}
Course 2 ({src2}): {title2} - {desc2[:300]}"""
        try:
            resp = requests.post(url, headers=headers, json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": prompt}], "temperature": 0.0}, timeout=10)
            if resp.status_code == 200:
                text = resp.json()["choices"][0]["message"]["content"]
                clean_text = text.replace("```json", "").replace("```", "").strip()
                data = json.loads(clean_text)
                return int(data.get("label", 0)), data.get("reason", "OpenAI evaluation")
        except Exception as e:
            logger.warning(f"OpenAI API call failed: {e}. Falling back to heuristic judge.")
        return self._judge_heuristic(title1, desc1, title2, desc2)

    def _judge_heuristic(self, title1: str, desc1: str, title2: str, desc2: str, sim_features: dict = None) -> tuple:
        """Fallback automated judge based on high-precision semantic rules when API key is unavailable."""
        prep = TextPreprocessor()
        t1_toks = set(prep.tokenize(title1))
        t2_toks = set(prep.tokenize(title2))

        jaccard_title = len(t1_toks & t2_toks) / max(1, len(t1_toks | t2_toks))

        sim_score = float(sim_features.get("final_score", 0.0)) if sim_features else 0.0
        sim_title = float(sim_features.get("sim_title", jaccard_title)) if sim_features else jaccard_title
        sim_desc = float(sim_features.get("sim_desc", 0.0)) if sim_features else 0.0
        sim_topics = float(sim_features.get("sim_topics", 0.0)) if sim_features else 0.0

        if sim_title >= 0.50 or jaccard_title >= 0.35 or sim_score >= 0.45:
            return 1, "High title & content overlap (Heuristic Judge)"
        elif sim_topics >= 0.40 and sim_desc >= 0.30:
            return 1, "High syllabus topics & description overlap (Heuristic Judge)"
        else:
            return 0, "Low semantic similarity across course fields (Heuristic Judge)"


def _load_courses_and_features():
    silver = SilverLayerBuilder()
    courses = silver.fetch_all_mediated_courses()
    engine = MultiLevelSimilarityEngine()
    features = [engine.precompute(c) for c in courses]
    return courses, engine, features


def _build_corpus_idfs(courses: list) -> dict:
    prep = TextPreprocessor()
    df = Counter()
    for c in courses:
        text = f"{c.get('title','')} {c.get('description','')} {c.get('topics','')} {c.get('outcomes','')}"
        for tok in set(prep.tokenize_bigrams(text)):
            df[tok] += 1
    total_docs = len(courses)
    return {w: math.log((1.0 + total_docs) / (1.0 + f)) + 1.0 for w, f in df.items()}


def _existing_labels(path: str) -> dict:
    labels = {}
    if not os.path.exists(path):
        return labels
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("label", "").strip() != "":
                labels[(row["course_id_1"], row["course_id_2"])] = row["label"]
    return labels


def sample_pool(n: int = 200):
    courses, engine, features = _load_courses_and_features()
    corpus_idfs = _build_corpus_idfs(courses)

    logger.info(f"Scoring all pairs for {len(courses)} courses to build the sampling pool...")
    n_docs = len(features)
    scored = []
    for i in range(n_docs):
        for j in range(i + 1, n_docs):
            score = engine.evaluate_pair(features[i], features[j], corpus_idfs)["final_score"]
            scored.append((i, j, score))
    scored.sort(key=lambda x: x[2])
    logger.info(f"Scored {len(scored)} pairs. Score range: {scored[0][2]:.4f} .. {scored[-1][2]:.4f}")

    n_buckets = 10
    bucket_size = len(scored) // n_buckets
    per_bucket = max(1, n // n_buckets)
    sampled_idx = []
    # Always seed the top highest scoring pairs to ensure true positive representation
    top_k = min(30, len(scored))
    top_pairs = scored[-top_k:]
    remaining_scored = scored[:-top_k]

    n_buckets = 10
    bucket_size = len(remaining_scored) // n_buckets
    per_bucket = max(1, (n - top_k) // n_buckets)
    sampled_idx = list(top_pairs)
    for b in range(n_buckets):
        start = b * bucket_size
        end = (b + 1) * bucket_size if b < n_buckets - 1 else len(remaining_scored)
        bucket = remaining_scored[start:end]
        sampled_idx.extend(random.sample(bucket, min(per_bucket, len(bucket))))

    courses_by_id = {c["id"]: c for c in courses}
    existing = _existing_labels(GOLD_CSV)
    os.makedirs("data", exist_ok=True)
    rows = []
    for i, j, _ in sampled_idx:
        res = engine.evaluate_pair(features[i], features[j], corpus_idfs)
        key = (str(res["course_id_1"]), str(res["course_id_2"]))
        c1 = courses_by_id.get(res["course_id_1"], {})
        c2 = courses_by_id.get(res["course_id_2"], {})

        row = {
            "course_id_1": res["course_id_1"], "title_1": res["course_title_1"], "source_1": res["source_1"],
            "desc_1": (c1.get("description") or c1.get("topics") or "")[:300],
            "course_id_2": res["course_id_2"], "title_2": res["course_title_2"], "source_2": res["source_2"],
            "desc_2": (c2.get("description") or c2.get("topics") or "")[:300],
            **{k: res[k] for k in SIM_FIELDS},
            "final_score": res["final_score"],
            "label": existing.get(key, ""),
            "llm_reason": "",
        }
        rows.append(row)

    fieldnames = list(rows[0].keys())
    with open(GOLD_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    n_labeled = sum(1 for r in rows if r["label"] != "")
    logger.info(f"Wrote {len(rows)} sampled pairs to '{GOLD_CSV}' ({n_labeled} labeled).")


def run_llm_judge(api_key: str = None, provider: str = "gemini"):
    """Auto-label sampled pairs in gold_labels.csv using LLM-as-a-Judge."""
    if not os.path.exists(GOLD_CSV):
        logger.info(f"'{GOLD_CSV}' not found. Generating sample pool first...")
        sample_pool(n=100)

    rows = []
    with open(GOLD_CSV, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        logger.error(f"No rows found in '{GOLD_CSV}'.")
        return

    judge = LLMJudge(api_key=api_key, provider=provider)
    logger.info(f"Running LLM-as-a-Judge auto-labeling on {len(rows)} pairs (Provider: {judge.provider})...")

    labeled_count = 0
    pos_count = 0

    for idx, r in enumerate(rows):
        title1, title2 = r.get("title_1", ""), r.get("title_2", "")
        src1, src2 = r.get("source_1", ""), r.get("source_2", "")
        desc1 = r.get("desc_1") or f"Topics: {r.get('sim_topics', '')}"
        desc2 = r.get("desc_2") or f"Outcomes: {r.get('sim_outcomes', '')}"

        label, reason = judge.judge_pair(title1, desc1, src1, title2, desc2, src2, sim_features=r)
        r["label"] = str(label)
        r["llm_reason"] = reason
        labeled_count += 1
        if label == 1:
            pos_count += 1

    fieldnames = list(rows[0].keys())
    if "llm_reason" not in fieldnames:
        fieldnames.append("llm_reason")

    with open(GOLD_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    logger.info(f"LLM-as-a-Judge completed: Labeled {labeled_count} pairs ({pos_count} Positive duplicates, {labeled_count - pos_count} Negative).")
    logger.info(f"Saved results to '{GOLD_CSV}'.")


def maximize_f1_threshold(csv_path: str = GOLD_CSV):
    """F1-Score Maximization: Find optimal threshold theta* using grid search."""
    if not os.path.exists(csv_path):
        logger.error(f"'{csv_path}' not found. Run --sample-pool and --llm-judge first.")
        return

    rows = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["label"].strip() in ("0", "1"):
                rows.append((float(r["final_score"]), int(r["label"])))

    if not rows:
        logger.error("No valid labeled rows found to run F1 maximization.")
        return

    total_pairs = len(rows)
    positives = sum(l for _, l in rows)
    negatives = total_pairs - positives

    best_thresh = 0.0
    max_f1 = 0.0
    best_precision = 0.0
    best_recall = 0.0
    best_cm = (0, 0, 0, 0) # TP, FP, FN, TN

    threshold_sweep = []

    # Grid search candidate thresholds from 0.00 to 1.00 with step 0.01
    for i in range(101):
        theta = i / 100.0
        tp = sum(1 for s, l in rows if s >= theta and l == 1)
        fp = sum(1 for s, l in rows if s >= theta and l == 0)
        fn = sum(1 for s, l in rows if s < theta and l == 1)
        tn = sum(1 for s, l in rows if s < theta and l == 0)

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0

        threshold_sweep.append((theta, precision, recall, f1, tp, fp, fn, tn))

        if f1 > max_f1:
            max_f1 = f1
            best_thresh = theta
            best_precision = precision
            best_recall = recall
            best_cm = (tp, fp, fn, tn)

    tp, fp, fn, tn = best_cm

    print("\n" + "=" * 70)
    print("      F1-SCORE MAXIMIZATION & THRESHOLD OPTIMIZATION REPORT")
    print("=" * 70)
    print(f"Total Evaluated Pairs : {total_pairs} (Positives = {positives}, Negatives = {negatives})")
    print(f"OPTIMAL THRESHOLD (theta*) : {best_thresh:.4f}")
    print("-" * 70)
    print(f"Max F1-Score         : {max_f1:.4f}")
    print(f"Precision at theta*  : {best_precision:.4f} ({tp}/{tp+fp} predicted positives are correct)")
    print(f"Recall at theta*     : {best_recall:.4f} ({tp}/{tp+fn} true positives captured)")
    print("-" * 70)
    print(f"CONFUSION MATRIX at theta* = {best_thresh:.4f}:")
    print(f"                      Predicted Positive    Predicted Negative")
    print(f"  Actual Positive (1) TP = {tp:<16} FN = {fn:<16}")
    print(f"  Actual Negative (0) FP = {fp:<16} TN = {tn:<16}")
    print("-" * 70)
    print("THRESHOLD SWEEP NEIGHBORHOOD:")
    print(f"{'Threshold':<12} | {'Precision':<10} | {'Recall':<10} | {'F1-Score':<10} | {'Status'}")
    print("-" * 70)

    # Display neighborhood around best_thresh
    display_steps = [0.40, 0.50, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85]
    if best_thresh not in display_steps:
        display_steps.append(best_thresh)
    display_steps.sort()

    for theta, p, r, f1, _, _, _, _ in threshold_sweep:
        if any(abs(theta - d) < 0.005 for d in display_steps):
            is_optimal = " <--- OPTIMAL (F1 MAX)" if abs(theta - best_thresh) < 0.005 else ""
            print(f"{theta:<12.4f} | {p:<10.4f} | {r:<10.4f} | {f1:<10.4f} |{is_optimal}")
    print("=" * 70 + "\n")

    return best_thresh, max_f1


def _average_precision(labels_sorted_desc: list) -> float:
    total_pos = sum(labels_sorted_desc)
    if total_pos == 0:
        return 0.0
    hits, sum_prec = 0, 0.0
    for i, l in enumerate(labels_sorted_desc, 1):
        if l:
            hits += 1
            sum_prec += hits / i
    return sum_prec / total_pos


def ablate():
    if not os.path.exists(GOLD_CSV):
        logger.error(f"'{GOLD_CSV}' not found. Run --sample-pool and --llm-judge first.")
        return

    rows = []
    with open(GOLD_CSV, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["label"].strip() in ("0", "1"):
                r["label"] = int(r["label"])
                for k in SIM_FIELDS:
                    r[k] = float(r[k])
                rows.append(r)

    if len(rows) < 10:
        logger.error(f"Only {len(rows)} labeled rows in '{GOLD_CSV}' - label more before ablating.")
        return

    n_pos = sum(r["label"] for r in rows)
    logger.info(f"Loaded {len(rows)} labeled pairs ({n_pos} positive, {len(rows) - n_pos} negative).")

    default_weights = MultiLevelSimilarityEngine().weights
    configs = {"default": dict(default_weights)}

    for key in WEIGHT_KEYS:
        cfg = dict(default_weights)
        cfg.pop(key)
        remaining_sum = sum(cfg.values())
        cfg = {k: v / remaining_sum for k, v in cfg.items()}
        cfg[key] = 0.0
        configs[f"drop_{key}"] = cfg

    configs["uniform"] = {k: 1.0 / len(WEIGHT_KEYS) for k in WEIGHT_KEYS}
    configs["desc_heavy"] = {"w_title": 0.20, "w_desc": 0.60, "w_syllabus": 0.20}
    configs["title_heavy"] = {"w_title": 0.60, "w_desc": 0.30, "w_syllabus": 0.10}

    key_map = {"w_title": "sim_title", "w_desc": "sim_desc", "w_syllabus": "sim_syllabus"}

    results = []
    for name, weights in configs.items():
        scored = []
        for r in rows:
            score = sum(weights[wk] * r[key_map[wk]] for wk in WEIGHT_KEYS)
            scored.append((score, r["label"]))
        scored.sort(key=lambda x: x[0], reverse=True)
        ap = _average_precision([l for _, l in scored])
        
        # Calculate F1
        best_f1, best_thresh = 0.0, 0.0
        thresholds = sorted(set(s for s, _ in scored), reverse=True)
        for t in thresholds:
            tp = sum(1 for s, l in scored if s >= t and l == 1)
            fp = sum(1 for s, l in scored if s >= t and l == 0)
            fn = sum(1 for s, l in scored if s < t and l == 1)
            precision = tp / (tp + fp) if (tp + fp) else 0.0
            recall = tp / (tp + fn) if (tp + fn) else 0.0
            f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
            if f1 > best_f1:
                best_f1, best_thresh = f1, t

        results.append((name, ap, best_f1, best_thresh))

    results.sort(key=lambda x: x[1], reverse=True)
    logger.info("\n%-16s %8s %8s %10s", "config", "AP", "best_F1", "@threshold")
    for name, ap, f1, thresh in results:
        logger.info("%-16s %8.4f %8.4f %10.4f", name, ap, f1, thresh)


def calibrate(alpha: float = 0.001, n_samples: int = 50000):
    courses, engine, features = _load_courses_and_features()
    corpus_idfs = _build_corpus_idfs(courses)

    by_source = {}
    for idx, c in enumerate(courses):
        by_source.setdefault(c.get("source"), []).append(idx)
    sources = list(by_source.keys())
    if len(sources) < 2:
        logger.error("Need at least 2 sources to build a cross-source null distribution.")
        return

    logger.info(f"Sampling {n_samples} random cross-source pairs for the null distribution...")
    null_scores = []
    for _ in range(n_samples):
        s1, s2 = random.sample(sources, 2)
        i = random.choice(by_source[s1])
        j = random.choice(by_source[s2])
        score = engine.evaluate_pair(features[i], features[j], corpus_idfs)["final_score"]
        null_scores.append(score)

    null_scores.sort()
    idx = int(len(null_scores) * (1 - alpha))
    threshold = null_scores[min(idx, len(null_scores) - 1)]

    logger.info(f"Suggested threshold at alpha={alpha}: {threshold:.4f}")


def main():
    parser = argparse.ArgumentParser(description="Evaluation harness: LLM-as-a-Judge & F1 Maximization.")
    parser.add_argument("--sample-pool", action="store_true", help="Sample course pairs into data/gold_labels.csv")
    parser.add_argument("--n", type=int, default=100, help="Number of pairs to sample")
    parser.add_argument("--llm-judge", action="store_true", help="Run LLM-as-a-Judge auto-labeling")
    parser.add_argument("--provider", type=str, default="gemini", help="LLM provider: gemini or openai")
    parser.add_argument("--api-key", type=str, default=None, help="API key for LLM Judge")
    parser.add_argument("--f1-max", action="store_true", help="Run F1-Score Maximization to find optimal threshold")
    parser.add_argument("--ablate", action="store_true", help="Run weight ablation study")
    parser.add_argument("--calibrate", action="store_true", help="Run null distribution calibration")
    parser.add_argument("--auto-eval", action="store_true", help="Run full automated pipeline end-to-end")

    args = parser.parse_args()

    if args.auto_eval:
        sample_pool(n=args.n)
        run_llm_judge(api_key=args.api_key, provider=args.provider)
        maximize_f1_threshold()
        ablate()
        return

    if args.sample_pool:
        sample_pool(n=args.n)
    if args.llm_judge:
        run_llm_judge(api_key=args.api_key, provider=args.provider)
    if args.f1_max:
        maximize_f1_threshold()
    if args.ablate:
        ablate()
    if args.calibrate:
        calibrate()

    if not (args.sample_pool or args.llm_judge or args.f1_max or args.ablate or args.calibrate or args.auto_eval):
        parser.print_help()


if __name__ == "__main__":
    main()
