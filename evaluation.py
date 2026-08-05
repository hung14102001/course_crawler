"""Evaluation harness: gold-label sampling, weight/feature ablation, threshold calibration.

Without ground truth, "trọng số nào đúng" and "ngưỡng bao nhiêu" are guesses. This
module makes both decisions from data:

1. --sample-pool   Sample course pairs spread across the whole score range (not just
                    the top) into data/gold_labels.csv for manual 1/0 labeling.
                    Re-running preserves labels already filled in.
2. --ablate        Given filled labels, score several weight configurations (default,
                    each feature dropped, uniform, alternate emphasis) by Average
                    Precision - tells you which weights (or dropped feature) rank
                    true duplicates highest.
3. --calibrate     Build a null distribution from a large random sample of cross-source
                    pairs (courses across MIT/Stanford/Harvard/Coursera are overwhelmingly
                    NOT duplicates), take the (1-alpha) percentile as the operating
                    threshold - a statistically grounded number instead of a picked one.

Usage:
    python evaluation.py --sample-pool --n 200
    # ... fill the `label` column in data/gold_labels.csv (1=duplicate, 0=not) ...
    python evaluation.py --ablate
    python evaluation.py --calibrate --alpha 0.001
"""
import argparse
import csv
import math
import os
import random
import logging
from collections import Counter

from silver_integration import SilverLayerBuilder
from multilevel_similarity import MultiLevelSimilarityEngine
from text_preprocessor import TextPreprocessor

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("evaluation")

GOLD_CSV = "data/gold_labels.csv"
SIM_FIELDS = ["sim_title", "sim_desc", "sim_topics", "sim_outcomes", "sim_prereqs", "sim_provider", "sim_level"]
WEIGHT_KEYS = ["w_title", "w_desc", "w_topics", "w_outcomes", "w_prereqs", "w_provider", "w_level"]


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
        for tok in set(prep.tokenize(text)):
            df[tok] += 1
    total_docs = len(courses)
    return {w: math.log((1.0 + total_docs) / (1.0 + f)) + 1.0 for w, f in df.items()}


def _existing_labels(path: str) -> dict:
    """pair key -> label, so re-sampling doesn't wipe out manual work already done."""
    labels = {}
    if not os.path.exists(path):
        return labels
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("label", "").strip() != "":
                labels[(row["course_id_1"], row["course_id_2"])] = row["label"]
    return labels


def sample_pool(n: int = 200):
    """Stratified sample across the full score distribution, plus the label file
    keeps any labels already filled in on re-run (pooling, not overwriting)."""
    courses, engine, features = _load_courses_and_features()
    corpus_idfs = _build_corpus_idfs(courses)

    logger.info(f"Scoring all pairs for {len(courses)} courses to build the sampling pool...")
    n_docs = len(features)
    scored = []  # (i, j, final_score)
    for i in range(n_docs):
        for j in range(i + 1, n_docs):
            score = engine.evaluate_pair(features[i], features[j], corpus_idfs)["final_score"]
            scored.append((i, j, score))
    scored.sort(key=lambda x: x[2])
    logger.info(f"Scored {len(scored)} pairs. Score range: {scored[0][2]:.4f} .. {scored[-1][2]:.4f}")

    # Stratified sample: split into 10 score buckets, draw evenly from each so the
    # gold set covers the whole range, not just the obvious high-score duplicates.
    n_buckets = 10
    bucket_size = len(scored) // n_buckets
    per_bucket = max(1, n // n_buckets)
    sampled_idx = []
    for b in range(n_buckets):
        start = b * bucket_size
        end = (b + 1) * bucket_size if b < n_buckets - 1 else len(scored)
        bucket = scored[start:end]
        sampled_idx.extend(random.sample(bucket, min(per_bucket, len(bucket))))

    existing = _existing_labels(GOLD_CSV)
    os.makedirs("data", exist_ok=True)
    rows = []
    for i, j, _ in sampled_idx:
        res = engine.evaluate_pair(features[i], features[j], corpus_idfs)
        key = (str(res["course_id_1"]), str(res["course_id_2"]))
        row = {
            "course_id_1": res["course_id_1"], "title_1": res["course_title_1"], "source_1": res["source_1"],
            "course_id_2": res["course_id_2"], "title_2": res["course_title_2"], "source_2": res["source_2"],
            **{k: res[k] for k in SIM_FIELDS},
            "final_score": res["final_score"],
            "label": existing.get(key, ""),
        }
        rows.append(row)

    with open(GOLD_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    n_labeled = sum(1 for r in rows if r["label"] != "")
    logger.info(f"Wrote {len(rows)} sampled pairs to '{GOLD_CSV}' ({n_labeled} already labeled from before).")
    logger.info("Fill the 'label' column by hand: 1 = same course content, 0 = not. Then run --ablate.")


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


def _best_f1(pairs: list) -> tuple:
    """pairs: list of (score, label). Sweep every observed score as threshold."""
    best_f1, best_thresh = 0.0, 0.0
    thresholds = sorted(set(s for s, _ in pairs), reverse=True)
    for t in thresholds:
        tp = sum(1 for s, l in pairs if s >= t and l == 1)
        fp = sum(1 for s, l in pairs if s >= t and l == 0)
        fn = sum(1 for s, l in pairs if s < t and l == 1)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        if f1 > best_f1:
            best_f1, best_thresh = f1, t
    return best_f1, best_thresh


def ablate():
    if not os.path.exists(GOLD_CSV):
        logger.error(f"'{GOLD_CSV}' not found. Run --sample-pool first, then fill the label column.")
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
        logger.error(f"Only {len(rows)} labeled rows in '{GOLD_CSV}' - label more before ablating (need a real sample).")
        return

    n_pos = sum(r["label"] for r in rows)
    logger.info(f"Loaded {len(rows)} labeled pairs ({n_pos} positive, {len(rows) - n_pos} negative).")

    default_weights = MultiLevelSimilarityEngine().weights
    configs = {"default": dict(default_weights)}

    # Drop each feature: zero its weight, renormalize the rest to sum to 1.
    for key in WEIGHT_KEYS:
        cfg = dict(default_weights)
        dropped = cfg.pop(key)
        remaining_sum = sum(cfg.values())
        cfg = {k: v / remaining_sum for k, v in cfg.items()}
        cfg[key] = 0.0
        configs[f"drop_{key}"] = cfg

    configs["uniform"] = {k: 1.0 / len(WEIGHT_KEYS) for k in WEIGHT_KEYS}
    configs["desc_heavy"] = {"w_title": 0.05, "w_desc": 0.5, "w_topics": 0.2, "w_outcomes": 0.15, "w_prereqs": 0.05, "w_provider": 0.025, "w_level": 0.025}
    configs["title_heavy"] = {"w_title": 0.4, "w_desc": 0.3, "w_topics": 0.15, "w_outcomes": 0.1, "w_prereqs": 0.025, "w_provider": 0.0125, "w_level": 0.0125}

    key_map = {"w_title": "sim_title", "w_desc": "sim_desc", "w_topics": "sim_topics",
               "w_outcomes": "sim_outcomes", "w_prereqs": "sim_prereqs", "w_provider": "sim_provider", "w_level": "sim_level"}

    results = []
    for name, weights in configs.items():
        scored = []
        for r in rows:
            score = sum(weights[wk] * r[key_map[wk]] for wk in WEIGHT_KEYS)
            scored.append((score, r["label"]))
        scored.sort(key=lambda x: x[0], reverse=True)
        ap = _average_precision([l for _, l in scored])
        f1, thresh = _best_f1(scored)
        results.append((name, ap, f1, thresh))

    results.sort(key=lambda x: x[1], reverse=True)
    logger.info("\n%-16s %8s %8s %10s", "config", "AP", "best_F1", "@threshold")
    for name, ap, f1, thresh in results:
        logger.info("%-16s %8.4f %8.4f %10.4f", name, ap, f1, thresh)

    logger.info("\nHigher AP = weights rank true duplicates above non-duplicates better.")
    logger.info("If 'drop_X' beats 'default', feature X is adding noise, not signal - consider removing it.")


def calibrate(alpha: float = 0.001, n_samples: int = 50000):
    """Null distribution from random cross-source pairs (courses from different
    sources/departments are overwhelmingly non-duplicates) -> threshold = (1-alpha)
    percentile of that distribution, not a hand-picked number."""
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

    logger.info(f"Null distribution: min={null_scores[0]:.4f} median={null_scores[len(null_scores)//2]:.4f} "
                f"p99={null_scores[int(len(null_scores)*0.99)]:.4f} max={null_scores[-1]:.4f}")
    logger.info(f"Suggested operating threshold at alpha={alpha}: {threshold:.4f} "
                f"(only {alpha*100:.2f}% of random cross-source pairs score this high or higher).")
    logger.info("Use this as --score-threshold in main.py instead of a guessed value.")


def main():
    parser = argparse.ArgumentParser(description="Gold-label sampling, weight/feature ablation, threshold calibration.")
    parser.add_argument("--sample-pool", action="store_true")
    parser.add_argument("--n", type=int, default=200, help="Number of pairs to sample for labeling")
    parser.add_argument("--ablate", action="store_true")
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--alpha", type=float, default=0.001, help="Null-distribution tail probability for the threshold")
    parser.add_argument("--n-null", type=int, default=50000, help="Number of random cross-source pairs for calibration")
    args = parser.parse_args()

    if args.sample_pool:
        sample_pool(n=args.n)
    if args.ablate:
        ablate()
    if args.calibrate:
        calibrate(alpha=args.alpha, n_samples=args.n_null)

    if not (args.sample_pool or args.ablate or args.calibrate):
        parser.print_help()


if __name__ == "__main__":
    main()
