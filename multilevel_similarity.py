import math
import json
from collections import Counter
from rapidfuzz.distance import Levenshtein
from text_preprocessor import TextPreprocessor

# ponytail: Monge-Elkan section matching is O(len(secs1)*len(secs2)) per course
# pair; MIT lecture lists run 20-30 items. Capping bounds a single pair's cost;
# raise if section-level precision matters more than corpus-wide runtime.
MAX_SECTIONS_COMPARED = 6

# Three features, one per Silver field that survives a cross-source comparison.
# Everything else the mediated schema carries was measured and dropped:
#   prereqs  - 0% coverage on MIT/Stanford/Harvard
#   provider - encodes which source a course came from, the opposite of the signal
#              wanted when hunting duplicates ACROSS institutions
#   level    - two different scales (academic career vs difficulty), never comparable
#   outcomes - present, but no source pair shares it above 24%, and MIT has none
# sim_* key -> weight key, the single place the two namings are tied together.
SIM_TO_WEIGHT = {
    "sim_title": "w_title",
    "sim_desc": "w_desc",
    "sim_syllabus": "w_syllabus",
}

DEFAULT_WEIGHTS = {"w_title": 0.35, "w_desc": 0.45, "w_syllabus": 0.20}


def weighted_score(sims: dict, weights: dict) -> float:
    """Weighted mean over the features that are actually comparable.

    A None sim means "no data on one/both sides", which is not the same as
    "scored zero" - counting it as 0 punishes a pair for a source's missing
    field. Missing features drop out and the remaining weights renormalize.
    """
    num = den = 0.0
    for sim_key, w_key in SIM_TO_WEIGHT.items():
        value = sims.get(sim_key)
        if value is None:
            continue
        w = weights.get(w_key, 0.0)
        num += w * value
        den += w
    return num / den if den else 0.0


class MultiLevelSimilarityEngine:
    def __init__(self, weights: dict = None):
        self.preprocessor = TextPreprocessor()
        self.weights = weights or dict(DEFAULT_WEIGHTS)

    def _title_sim(self, clean1: str, tok1: set, clean2: str, tok2: set):
        if not clean1 or not clean2:
            return None
        if clean1 == clean2:
            return 1.0

        lev_sim = Levenshtein.normalized_similarity(clean1, clean2)
        jaccard_sim = len(tok1 & tok2) / max(1, len(tok1 | tok2))
        return float(max(lev_sim, jaccard_sim))

    def _cosine_tfidf(self, tf1: Counter, len1: int, tf2: Counter, len2: int, corpus_idfs=None) -> float:
        if not tf1 or not tf2:
            return 0.0

        dot = mag1 = mag2 = 0.0
        for word in tf1.keys() | tf2.keys():
            idf = corpus_idfs[word] if corpus_idfs else 1.0
            v1 = (tf1.get(word, 0) / len1) * idf
            v2 = (tf2.get(word, 0) / len2) * idf
            dot += v1 * v2
            mag1 += v1 * v1
            mag2 += v2 * v2

        if mag1 == 0 or mag2 == 0:
            return 0.0
        return float(dot / math.sqrt(mag1 * mag2))

    def _section_pair_sim(self, sec1: dict, sec2: dict, corpus_idfs: dict = None) -> float:
        has_name = bool(sec1["name_clean"] and sec2["name_clean"])
        has_desc = sec1["desc_len"] > 0 and sec2["desc_len"] > 0

        sim_name = self._title_sim(sec1["name_clean"], sec1["name_tokens"],
                                   sec2["name_clean"], sec2["name_tokens"]) or 0.0 if has_name else 0.0
        sim_desc = self._cosine_tfidf(sec1["desc_tf"], sec1["desc_len"],
                                      sec2["desc_tf"], sec2["desc_len"], corpus_idfs) if has_desc else 0.0

        if has_name and has_desc:
            return 0.4 * sim_name + 0.6 * sim_desc
        return sim_name if has_name else sim_desc

    def _sections_sim(self, secs1: list, secs2: list, corpus_idfs: dict = None) -> float:
        """Monge-Elkan best-match average over precomputed syllabus sections (name + description)."""
        best1 = [max(self._section_pair_sim(m1, m2, corpus_idfs) for m2 in secs2) for m1 in secs1]
        best2 = [max(self._section_pair_sim(m2, m1, corpus_idfs) for m1 in secs1) for m2 in secs2]

        avg1 = sum(best1) / len(best1)
        avg2 = sum(best2) / len(best2)
        return float(0.5 * avg1 + 0.5 * avg2)

    def precompute(self, course: dict) -> dict:
        """Tokenize/clean everything for one course once, so evaluate_pair() over
        O(n^2) pairs only does cheap set/Counter operations, not re-tokenization."""
        # title_norm has each source's course-code prefix stripped (Silver); plain
        # `title` is the display form and still carries Stanford's "CS 46: " prefix.
        title = course.get("title_norm") or course.get("title", "") or ""
        desc = course.get("description", "") or ""

        desc_toks = self.preprocessor.tokenize(desc)

        raw_secs = course.get("sections_json")
        try:
            parsed_secs = json.loads(raw_secs) if isinstance(raw_secs, str) and raw_secs else (raw_secs or [])
        except Exception:
            parsed_secs = []

        sections = []
        for sec in parsed_secs[:MAX_SECTIONS_COMPARED]:
            if isinstance(sec, str):
                sec = {"name": sec}
            name = sec.get("name") or sec.get("module_name", "") or ""
            sdesc = sec.get("description", "") or ""
            sdesc_toks = self.preprocessor.tokenize(sdesc)
            sections.append({
                "name_clean": self.preprocessor.clean_text(name),
                "name_tokens": set(self.preprocessor.tokenize(name)),
                "desc_tf": Counter(sdesc_toks),
                "desc_len": len(sdesc_toks),
            })

        return {
            "raw": course,
            "title_clean": self.preprocessor.clean_text(title),
            "title_tokens": set(self.preprocessor.tokenize(title)),
            "desc_tf": Counter(desc_toks),
            "desc_len": len(desc_toks),
            "sections": sections,
        }

    def evaluate_pair(self, f1: dict, f2: dict, corpus_idfs: dict = None) -> dict:
        c1, c2 = f1["raw"], f2["raw"]

        has_desc = f1["desc_len"] > 0 and f2["desc_len"] > 0
        has_secs = bool(f1["sections"] and f2["sections"])

        sims = {
            "sim_title": self._title_sim(f1["title_clean"], f1["title_tokens"],
                                         f2["title_clean"], f2["title_tokens"]),
            "sim_desc": self._cosine_tfidf(f1["desc_tf"], f1["desc_len"],
                                           f2["desc_tf"], f2["desc_len"], corpus_idfs) if has_desc else None,
            "sim_syllabus": self._sections_sim(f1["sections"], f2["sections"], corpus_idfs) if has_secs else None,
        }

        result = {
            "course_id_1": c1.get("id"),
            "course_title_1": c1.get("title"),
            "source_1": c1.get("source"),
            "course_id_2": c2.get("id"),
            "course_title_2": c2.get("title"),
            "source_2": c2.get("source"),
            "final_score": round(weighted_score(sims, self.weights), 4),
        }
        result.update({k: (round(v, 4) if v is not None else None) for k, v in sims.items()})
        return result


def _self_check():
    w = dict(DEFAULT_WEIGHTS)

    # All present: plain weighted mean.
    sims = {"sim_title": 1.0, "sim_desc": 1.0, "sim_syllabus": 1.0}
    assert abs(weighted_score(sims, w) - 1.0) < 1e-9

    # A missing feature must not drag the score down - it renormalizes instead.
    assert abs(weighted_score(dict(sims, sim_syllabus=None), w) - 1.0) < 1e-9, "missing feature must not act as 0"

    # Whereas an actual zero does lower it.
    assert abs(weighted_score(dict(sims, sim_syllabus=0.0), w) - 0.80) < 1e-9

    # Nothing comparable at all -> 0, not a ZeroDivisionError.
    assert weighted_score({k: None for k in SIM_TO_WEIGHT}, w) == 0.0

    # Syllabus is the sparse feature: a pair with no sections on either side must
    # score on title+desc alone, not be penalised for what its source never published.
    engine = MultiLevelSimilarityEngine()
    a = engine.precompute({"id": "a", "title_norm": "Linear Algebra", "description": "vectors matrices eigenvalues"})
    b = engine.precompute({"id": "b", "title_norm": "Linear Algebra", "description": "vectors matrices eigenvalues"})
    res = engine.evaluate_pair(a, b)
    assert res["sim_syllabus"] is None and res["final_score"] == 1.0, res

    print("similarity self-check passed")


if __name__ == "__main__":
    _self_check()
