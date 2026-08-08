"""Gold-label sampling and weight/threshold tuning.

Weights and a score threshold picked by hand are guesses. This module turns both
into decisions backed by labelled data:

1. --sample-pool  Draw course pairs worth labelling into data/gold_labels.csv,
                  then label the `label` column by hand (see data/LABELING.md).
2. --ablate       Sweep the whole weight simplex against those labels, report
                  where Average Precision peaks, and read a threshold off the
                  precision-recall curve of the best weights.

Usage:
    python evaluation.py --sample-pool
    # ... fill the `label` column: 0 = different, 1 = partial overlap, 2 = duplicate
    python evaluation.py --ablate
"""
import argparse
import csv
import os
import random
import logging

import numpy as np
from sklearn.metrics import (average_precision_score, precision_recall_curve,
                             confusion_matrix, f1_score)

from silver_integration import SilverLayerBuilder
from multilevel_similarity import MultiLevelSimilarityEngine, weighted_score, SIM_TO_WEIGHT
from text_preprocessor import TextPreprocessor, CorpusIDF

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("evaluation")

GOLD_CSV = "data/gold_labels.csv"
SIM_FIELDS = list(SIM_TO_WEIGHT)
WEIGHT_KEYS = list(SIM_TO_WEIGHT.values())
VALID_LABELS = {"0", "1", "2"}
MIN_LABELS = 30

# Weight grid resolution. 0.05 over three weights summing to 1 is 231 points -
# fine enough to locate the peak, coarse enough that the table stays readable.
GRID_STEP = 20  # 1 / 0.05

# Deliberately carries no sim_* or final_score column. Whoever labels - person or
# model - is meant to judge the two courses from their own pages, and a score the
# system already assigned would anchor that judgement towards agreeing with it,
# leaving the system graded against its own output. --ablate recomputes the
# similarities from Silver anyway, so nothing is lost by leaving them out.
CSV_COLUMNS = [
    "course_id_1", "title_1", "source_1", "url_1",
    "course_id_2", "title_2", "source_2", "url_2",
    "stratum", "sample_prob",
    "label", "note",
]


# --------------------------------------------------------------------------- #
# Sampling
# --------------------------------------------------------------------------- #

def _load_courses_and_features():
    courses = SilverLayerBuilder().fetch_all_mediated_courses()
    engine = MultiLevelSimilarityEngine()
    corpus_idfs = CorpusIDF.load_or_build(TextPreprocessor(), courses)
    features = [engine.precompute(c) for c in courses]
    return courses, engine, features, corpus_idfs


def _seed_candidates(courses: list, features: list, corpus_idfs, max_per_token: int = 40) -> list:
    """Cross-source pairs whose titles share a distinctive word.

    The top-scoring pairs alone would only ever show what the current weights
    already rank highly, so a gold set built from them measures precision and is
    blind to what the formula misses. These are pairs a human would call worth
    checking - "Machine Learning" at MIT and at Coursera - regardless of where the
    formula puts them, which is the only recall signal in the set.

    High-IDF tokens only: two courses sharing "introduction" are not candidates,
    two sharing "thermodynamics" are.
    """
    title_idfs = [corpus_idfs[t] for f in features for t in f["title_tokens"]]
    if not title_idfs:
        return []
    cutoff = float(np.percentile(title_idfs, 75))

    by_token = {}
    for idx, f in enumerate(features):
        for tok in f["title_tokens"]:
            if corpus_idfs[tok] >= cutoff:
                by_token.setdefault(tok, []).append(idx)

    pairs = set()
    for tok, idxs in by_token.items():
        # A "distinctive" word shared by dozens of courses is a subject area, not a
        # course identity; those pairs are handled by the top stratum.
        if len(idxs) > max_per_token:
            continue
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                i, j = idxs[a], idxs[b]
                if courses[i].get("source") != courses[j].get("source"):
                    pairs.add((min(i, j), max(i, j)))
    return sorted(pairs)


def _existing_labels(path: str) -> dict:
    """(id1, id2) -> (label, note), so re-sampling never discards labelling work."""
    done = {}
    if not os.path.exists(path):
        return done
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if (row.get("label") or "").strip():
                done[(row["course_id_1"], row["course_id_2"])] = (row["label"].strip(),
                                                                  (row.get("note") or "").strip())
    return done


def sample_pool(n_top: int = 120, n_seed: int = 60, seed: int = 0):
    random.seed(seed)
    courses, engine, features, corpus_idfs = _load_courses_and_features()

    logger.info(f"Scoring all pairs over {len(courses)} courses...")
    scored = []
    for i in range(len(features)):
        for j in range(i + 1, len(features)):
            scored.append((engine.evaluate_pair(features[i], features[j], corpus_idfs)["final_score"], i, j))
    scored.sort(reverse=True)
    logger.info(f"Scored {len(scored)} pairs (max {scored[0][0]:.4f}, min {scored[-1][0]:.4f}).")

    # `top` spans the decision region - where a threshold would actually sit.
    taken = set()
    drawn = []
    for score, i, j in scored[:n_top]:
        taken.add((i, j))
        drawn.append((i, j, "top", 1.0))

    candidates = [p for p in _seed_candidates(courses, features, corpus_idfs) if p not in taken]
    logger.info(f"Seed stratum: {len(candidates)} cross-source candidates sharing a distinctive title word.")
    picked = random.sample(candidates, min(n_seed, len(candidates)))
    prob = len(picked) / len(candidates) if candidates else 0.0
    drawn.extend((i, j, "seed", round(prob, 6)) for i, j in picked)

    done = _existing_labels(GOLD_CSV)
    rows = []
    for i, j, stratum, prob in drawn:
        c1, c2 = courses[i], courses[j]
        label, note = done.get((str(c1.get("id")), str(c2.get("id"))), ("", ""))
        rows.append({
            "course_id_1": c1.get("id"), "title_1": c1.get("title"),
            "source_1": c1.get("source"), "url_1": c1.get("url"),
            "course_id_2": c2.get("id"), "title_2": c2.get("title"),
            "source_2": c2.get("source"), "url_2": c2.get("url"),
            "stratum": stratum, "sample_prob": prob,
            "label": label, "note": note,
        })

    # Shuffled before writing: unshuffled, the top stratum comes first, so the
    # order alone tells whoever labels which pairs the system already rates highly.
    # Deterministic given --seed, and re-running keeps labels (they key on ids).
    random.shuffle(rows)

    os.makedirs("data", exist_ok=True)
    with open(GOLD_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    n_done = sum(1 for r in rows if r["label"])
    logger.info(f"Wrote {len(rows)} pairs to '{GOLD_CSV}' ({n_done} already labelled).")
    logger.info("Label the `label` column from the two course pages (url_1, url_2): "
                "0 = different, 1 = partial overlap, 2 = duplicate.")
    logger.info("Rubric and worked examples: data/LABELING.md. Then run --ablate.")


def merge_labels(source_path: str, gold_path: str = GOLD_CSV):
    """Copy `label` and `note` from another CSV into the gold file, matched on ids.

    Labelling runs in batches - a browsing model only researches properly when
    handed ten or fifteen pairs at a time - so the results arrive as a pile of
    fragments. Matching on the id pair rather than on row order means the
    fragments can be concatenated in any order, with repeated headers, and rows
    the gold file does not contain are reported instead of silently applied.

    "?" (the labeller could not tell) is left blank: --ablate skips unlabelled
    rows already, so an honest gap needs no special handling downstream.
    """
    if not os.path.exists(source_path):
        raise SystemExit(f"'{source_path}' not found.")

    incoming, unknown_label = {}, 0
    with open(source_path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not (r.get("course_id_1") and r.get("course_id_2")):
                continue
            if r["course_id_1"] == "course_id_1":
                continue  # a repeated header line, from concatenated batches
            label = (r.get("label") or "").strip()
            if label not in VALID_LABELS:
                if label and label != "?":
                    unknown_label += 1
                continue
            incoming[(r["course_id_1"], r["course_id_2"])] = (label, (r.get("note") or "").strip())

    with open(gold_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    applied = 0
    for r in rows:
        hit = incoming.pop((r["course_id_1"], r["course_id_2"]), None)
        if hit:
            r["label"], r["note"] = hit
            applied += 1

    with open(gold_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    logger.info(f"Applied {applied} labels to '{gold_path}' "
                f"({sum(1 for r in rows if r['label'])}/{len(rows)} now labelled).")
    if unknown_label:
        logger.warning(f"Skipped {unknown_label} row(s) with a label outside {{0,1,2,?}}.")
    if incoming:
        logger.warning(f"{len(incoming)} labelled pair(s) matched no row in the gold file "
                       f"(ids from a different sample?): "
                       + ", ".join(f"{a}/{b}" for a, b in list(incoming)[:5]))


# --------------------------------------------------------------------------- #
# Loading labels
# --------------------------------------------------------------------------- #

def _parse_label_rows(raw_rows: list) -> list:
    """Keep the labelled rows, complaining about anything outside {0,1,2}.

    A row labelled with something else used to be dropped in silence, which hides
    a typo in the one column the whole evaluation rests on.
    """
    rows, rejected = [], []
    for n, r in enumerate(raw_rows, start=2):  # +2: header is line 1
        label = (r.get("label") or "").strip()
        if not label:
            continue
        if label not in VALID_LABELS:
            rejected.append((n, label))
            continue
        rows.append({**r, "label": int(label)})
    if rejected:
        logger.warning(f"Ignored {len(rejected)} row(s) with a label outside {{0,1,2}}: "
                       + ", ".join(f"line {n}={v!r}" for n, v in rejected[:10]))
    return rows


def _load_labeled_rows(path: str = GOLD_CSV) -> list:
    """Labelled rows, with their similarities computed fresh from Silver.

    The label file holds no scores of its own by design (see CSV_COLUMNS), so the
    features are always those of the formula running right now - there is no way
    to accidentally tune against values frozen at sampling time.
    """
    if not os.path.exists(path):
        raise SystemExit(f"'{path}' not found. Run --sample-pool first, then label the `label` column.")

    with open(path, newline="", encoding="utf-8") as f:
        rows = _parse_label_rows(list(csv.DictReader(f)))
    if len(rows) < MIN_LABELS:
        raise SystemExit(f"Only {len(rows)} labelled rows in '{path}'; need at least {MIN_LABELS}.")

    courses, engine, features, corpus_idfs = _load_courses_and_features()
    by_id = {str(c.get("id")): k for k, c in enumerate(courses)}

    missing = 0
    for r in rows:
        i, j = by_id.get(r["course_id_1"]), by_id.get(r["course_id_2"])
        if i is None or j is None:
            missing += 1
            r["_sims"] = None
            continue
        res = engine.evaluate_pair(features[i], features[j], corpus_idfs)
        r["_sims"] = {k: res[k] for k in SIM_FIELDS}

    rows = [r for r in rows if r["_sims"] is not None]
    if missing:
        logger.warning(f"Dropped {missing} row(s) whose course id is no longer in Silver.")

    n2 = sum(1 for r in rows if r["label"] == 2)
    n1 = sum(1 for r in rows if r["label"] == 1)
    logger.info(f"Loaded {len(rows)} labelled pairs: {n2} duplicate, {n1} partial, "
                f"{len(rows) - n1 - n2} different.")
    return rows


# --------------------------------------------------------------------------- #
# Tuning
# --------------------------------------------------------------------------- #

def _weight_grid(step: int = GRID_STEP) -> list:
    """Every weight triple on the simplex, in 1/step increments.

    Replaces a hand-written list of named configurations. With only three weights
    the whole space fits in a fraction of a second, so there is no reason to guess
    which combinations are worth trying - and "uniform", "desc_heavy" and each
    "drop feature X" are just points on this grid anyway.
    """
    return [{WEIGHT_KEYS[0]: a / step, WEIGHT_KEYS[1]: b / step, WEIGHT_KEYS[2]: (step - a - b) / step}
            for a in range(step + 1) for b in range(step + 1 - a)]


def _scores(rows: list, weights: dict) -> np.ndarray:
    return np.array([weighted_score(r["_sims"], weights) for r in rows])


def _ap(y: np.ndarray, scores: np.ndarray):
    """Average precision, or None when the subset holds no positive to find."""
    return float(average_precision_score(y, scores)) if y.sum() else None


def _operating_points(y: np.ndarray, scores: np.ndarray) -> list:
    """Three thresholds, each named by the rule that produced it.

    A threshold is only defensible if the rule behind it is stated, so these are
    reported as "the lowest cut where precision still holds at 0.80" rather than
    as a bare number.
    """
    precision, recall, thresholds = precision_recall_curve(y, scores)
    # precision_recall_curve appends a (1, 0) point that has no threshold.
    precision, recall = precision[:-1], recall[:-1]
    if not len(thresholds):
        return []

    f1 = np.divide(2 * precision * recall, precision + recall,
                   out=np.zeros_like(precision), where=(precision + recall) > 0)

    out = []
    for name, mask in (("precision >= 0.80", precision >= 0.80),
                       ("recall >= 0.80", recall >= 0.80)):
        if mask.any():
            # Lowest qualifying threshold: the most permissive cut that still obeys the rule.
            k = int(np.flatnonzero(mask)[np.argmin(thresholds[mask])])
            out.append((name, thresholds[k], precision[k], recall[k], f1[k]))
        else:
            out.append((name, None, None, None, None))
    k = int(np.argmax(f1))
    out.insert(1, ("max F1", thresholds[k], precision[k], recall[k], f1[k]))
    return out


LABEL_NAMES = ["khác", "một phần", "trùng lặp"]


def _class_cuts(labels: np.ndarray, scores: np.ndarray, steps: int = 60) -> tuple:
    """The two cut points that split the score line into the three label bands.

    Three ordinal labels need two cuts, not three: n classes have n-1 boundaries.
    Both are swept together rather than solved as two separate binary problems,
    because the pair has to be consistent - the lower cut decides what counts as
    any overlap at all, the upper one what counts as a full duplicate, and a
    cut chosen in isolation can land above the other.

    Scored by macro-F1 so the middle band, which is the smallest and the hardest,
    counts as much as the two easy ends.
    """
    lo, hi = float(scores.min()), float(scores.max())
    candidates = np.linspace(lo, hi, steps)
    best = (-1.0, lo, hi)
    for i, t1 in enumerate(candidates):
        for t2 in candidates[i + 1:]:
            score = f1_score(labels, np.digitize(scores, [t1, t2]), average="macro", zero_division=0)
            if score > best[0]:
                best = (score, float(t1), float(t2))
    return best[1], best[2], best[0]


def _report_classes(rows: list, weights: dict, title: str):
    """Three-band cuts plus the confusion matrix they produce."""
    labels = np.array([r["label"] for r in rows])
    scores = _scores(rows, weights)
    if len(set(labels)) < 3:
        return

    t1, t2, macro = _class_cuts(labels, scores)
    pred = np.digitize(scores, [t1, t2])
    cm = confusion_matrix(labels, pred, labels=[0, 1, 2])

    logger.info("\n=== Three-band cuts, weights %.2f/%.2f/%.2f (%s) ===",
                weights[WEIGHT_KEYS[0]], weights[WEIGHT_KEYS[1]], weights[WEIGHT_KEYS[2]], title)
    logger.info("  t1=%.3f (khác | một phần), t2=%.3f (một phần | trùng lặp)", t1, t2)
    logger.info("  macro-F1 %.3f, exact %.3f", macro, float((pred == labels).mean()))
    logger.info("  %-12s %8s %8s %8s | %6s", "thật \\ đoán", *LABEL_NAMES, "tổng")
    for i, row in enumerate(cm):
        logger.info("  %-12s %8d %8d %8d | %6d", LABEL_NAMES[i], *row, row.sum())
    # Two-band errors are the ones that matter: calling unrelated courses duplicates,
    # or missing a duplicate entirely. Adjacent confusions are a degree, not a mistake.
    logger.info("  lệch 2 bậc (0<->2): %d/%d", cm[0][2] + cm[2][0], cm.sum())


def _report(rows: list, title: str, current: dict, top_n: int = 10):
    y_strict = np.array([r["label"] == 2 for r in rows], dtype=int)
    y_loose = np.array([r["label"] >= 1 for r in rows], dtype=int)

    logger.info("\n%s (n=%d, %d duplicate, %d partial-or-duplicate)",
                title, len(rows), y_strict.sum(), y_loose.sum())
    if not y_loose.sum():
        logger.info("  no positive labels here - nothing to tune against.")
        return

    ranked = []
    for w in _weight_grid():
        s = _scores(rows, w)
        loose = _ap(y_loose, s)
        if loose is not None:
            ranked.append((loose, _ap(y_strict, s), w))
    ranked.sort(key=lambda x: x[0], reverse=True)

    header = f"  {'title':>6} {'desc':>6} {'syll':>6} | {'AP_loose':>9} {'AP_strict':>10}"
    logger.info("\n=== Weights: %d grid points, best %d by AP_loose ===\n%s", len(ranked), top_n, header)
    for loose, strict, w in ranked[:top_n]:
        logger.info("  %6.2f %6.2f %6.2f | %9.4f %10s",
                    w[WEIGHT_KEYS[0]], w[WEIGHT_KEYS[1]], w[WEIGHT_KEYS[2]],
                    loose, f"{strict:.4f}" if strict is not None else "-")

    rank = next((k for k, (_, _, w) in enumerate(ranked, 1) if w == current), None)
    cur = next(((l, s) for l, s, w in ranked if w == current), None)
    if cur:
        logger.info("  ---\n  %6.2f %6.2f %6.2f | %9.4f %10s   <- in use (rank %d/%d)",
                    current[WEIGHT_KEYS[0]], current[WEIGHT_KEYS[1]], current[WEIGHT_KEYS[2]],
                    cur[0], f"{cur[1]:.4f}" if cur[1] is not None else "-", rank, len(ranked))

    logger.info("\n  Differences under ~0.02 AP are noise at this sample size. Read the plateau,")
    logger.info("  not the argmax, and take round numbers from inside it.")

    best = ranked[0][2]
    s = _scores(rows, best)
    for name, y in (("duplicate only (label==2)", y_strict), ("any overlap (label>=1)", y_loose)):
        if not y.sum():
            continue
        logger.info("\n=== Threshold on best weights %.2f/%.2f/%.2f, target: %s ===",
                    best[WEIGHT_KEYS[0]], best[WEIGHT_KEYS[1]], best[WEIGHT_KEYS[2]], name)
        logger.info("  %-20s %10s %8s %8s %8s", "rule", "threshold", "P", "R", "F1")
        for rule, t, p, r, f in _operating_points(y, s):
            if t is None:
                logger.info("  %-20s %10s", rule, "unreachable")
            else:
                logger.info("  %-20s %10.4f %8.3f %8.3f %8.3f", rule, t, p, r, f)

    # Reported for both weight sets: AP measures ranking, macro-F1 measures whether
    # the three bands actually separate, and the two do not have to agree.
    _report_classes(rows, best, "best by AP_loose")
    if best != current:
        _report_classes(rows, current, "in use")


def ablate(path: str = GOLD_CSV):
    rows = _load_labeled_rows(path)
    current = MultiLevelSimilarityEngine().weights

    _report(rows, "ALL PAIRS", current)

    cross = [r for r in rows if r["source_1"] != r["source_2"]]
    if cross and len(cross) != len(rows):
        # The brief is overlap between institutions. Same-source pairs are mostly
        # course sequences (Calculus I / II) and are far easier, so leaving them in
        # flatters every number here.
        _report(cross, "CROSS-SOURCE PAIRS ONLY", current)

    logger.info("\nBoth tables are in-sample: the weights and the threshold are read off the same")
    logger.info("labels. Fine for justifying a choice, not for quoting as performance.")


# --------------------------------------------------------------------------- #

def _self_check():
    grid = _weight_grid()
    assert len(grid) == 231, len(grid)
    assert all(abs(sum(w.values()) - 1.0) < 1e-9 for w in grid)
    # Every hand-written config the grid replaces is a point on it.
    for w in ({"w_title": 1.0, "w_desc": 0.0, "w_syllabus": 0.0},        # title only
              {"w_title": 0.0, "w_desc": 0.5, "w_syllabus": 0.5},        # drop title
              {"w_title": 0.25, "w_desc": 0.30, "w_syllabus": 0.45}):    # shipping default
        assert any(all(abs(w[k] - g[k]) < 1e-9 for k in w) for g in grid), w

    # A row labelled 2 must survive parsing - it used to be dropped in silence,
    # taking the clearest duplicates out of the evaluation.
    parsed = _parse_label_rows([{"label": "2"}, {"label": "1"}, {"label": "0"},
                                {"label": ""}, {"label": "yes"}, {"label": "3"}])
    assert [r["label"] for r in parsed] == [2, 1, 0], parsed

    rows = [{"label": l, "_sims": {"sim_title": t, "sim_desc": d, "sim_syllabus": s}}
            for l, t, d, s in [(2, 0.9, 0.9, 0.9), (2, 0.8, 0.8, None),
                               (1, 0.5, 0.5, 0.5), (0, 0.1, 0.1, 0.1), (0, 0.0, 0.0, None)]]
    y_strict = np.array([r["label"] == 2 for r in rows], dtype=int)
    y_loose = np.array([r["label"] >= 1 for r in rows], dtype=int)
    assert list(y_strict) == [1, 1, 0, 0, 0] and list(y_loose) == [1, 1, 1, 0, 0]

    # A missing feature must not sink a pair: row 2 has no syllabus and still
    # outranks the negatives on the two features it does have.
    s = _scores(rows, {"w_title": 0.25, "w_desc": 0.30, "w_syllabus": 0.45})
    assert s[1] > s[2] > s[3], s
    assert _ap(y_strict, s) == 1.0

    points = dict((name, t) for name, t, *_ in _operating_points(y_loose, s))
    assert points["recall >= 0.80"] <= points["precision >= 0.80"], points
    assert _ap(np.zeros(5, dtype=int), s) is None

    # Three labels need two cuts, and the lower one must stay below the upper.
    clean = np.array([0, 0, 1, 1, 2, 2])
    sep = np.array([0.05, 0.10, 0.40, 0.45, 0.85, 0.90])
    t1, t2, macro = _class_cuts(clean, sep)
    assert t1 < t2 and macro == 1.0, (t1, t2, macro)
    assert list(np.digitize(sep, [t1, t2])) == list(clean)

    print("evaluation self-check passed")


def main():
    parser = argparse.ArgumentParser(description="Gold-label sampling and weight/threshold tuning.")
    parser.add_argument("--sample-pool", action="store_true", help="Write pairs to label into data/gold_labels.csv")
    parser.add_argument("--n-top", type=int, default=120, help="Highest-scoring pairs to draw")
    parser.add_argument("--n-seed", type=int, default=60, help="Cross-source pairs sharing a distinctive title word")
    parser.add_argument("--seed", type=int, default=0, help="RNG seed, so the draw is reproducible")
    parser.add_argument("--ablate", action="store_true", help="Sweep weights and read a threshold off the PR curve")
    parser.add_argument("--merge-labels", metavar="CSV",
                        help="Copy label/note from another CSV into the gold file, matched on course ids")
    parser.add_argument("--gold", default=GOLD_CSV, help="Label file to read and write")
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args()

    if args.self_check:
        _self_check()
    if args.sample_pool:
        sample_pool(n_top=args.n_top, n_seed=args.n_seed, seed=args.seed)
    if args.merge_labels:
        merge_labels(args.merge_labels, args.gold)
    if args.ablate:
        ablate(args.gold)
    if not (args.self_check or args.sample_pool or args.merge_labels or args.ablate):
        parser.print_help()


if __name__ == "__main__":
    main()
