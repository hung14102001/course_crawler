import math
import json
from collections import Counter
from rapidfuzz.distance import Levenshtein
from text_preprocessor import TextPreprocessor

# ponytail: Monge-Elkan section matching is O(len(secs1)*len(secs2)) per course
# pair; MIT lecture lists run 20-30 items. Capping bounds a single pair's cost;
# raise if section-level precision matters more than corpus-wide runtime.
MAX_SECTIONS_COMPARED = 6


class MultiLevelSimilarityEngine:
    def __init__(self, weights: dict = None):
        self.preprocessor = TextPreprocessor()
        self.weights = weights or {
            "w_title": 0.15,
            "w_desc": 0.25,
            "w_topics": 0.20,
            "w_outcomes": 0.20,
            "w_prereqs": 0.10,
            "w_provider": 0.05,
            "w_level": 0.05
        }

    def _title_sim(self, clean1: str, tok1: set, clean2: str, tok2: set) -> float:
        if not clean1 and not clean2:
            return 1.0
        if not clean1 or not clean2:
            return 0.0
        if clean1 == clean2:
            return 1.0

        lev_sim = Levenshtein.normalized_similarity(clean1, clean2)
        jaccard_sim = len(tok1 & tok2) / max(1, len(tok1 | tok2))
        return float(max(lev_sim, jaccard_sim))

    def _cosine_tfidf(self, tf1: Counter, len1: int, tf2: Counter, len2: int, corpus_idfs: dict = None) -> float:
        if not tf1 or not tf2:
            return 0.0

        dot = mag1 = mag2 = 0.0
        for word in tf1.keys() | tf2.keys():
            idf = corpus_idfs.get(word, 1.0) if corpus_idfs else 1.0
            v1 = (tf1.get(word, 0) / len1) * idf
            v2 = (tf2.get(word, 0) / len2) * idf
            dot += v1 * v2
            mag1 += v1 * v1
            mag2 += v2 * v2

        if mag1 == 0 or mag2 == 0:
            return 0.0
        return float(dot / math.sqrt(mag1 * mag2))

    def _topic_match(self, s1: set, s2: set) -> float:
        if not s1 or not s2:
            return 0.0
        intersection = len(s1 & s2)
        union = len(s1 | s2)
        min_len = min(len(s1), len(s2))
        return float(0.5 * (intersection / max(1, union)) + 0.5 * (intersection / max(1, min_len)))

    def _outcomes_sim(self, s1: set, s2: set) -> float:
        if not s1 or not s2:
            return 0.0
        return float(len(s1 & s2) / max(1, len(s1 | s2)))

    def _prereqs_sim(self, clean1: str, tok1: set, clean2: str, tok2: set) -> float:
        if "none" in clean1 and "none" in clean2:
            return 1.0
        if not clean1 or not clean2 or not tok1 or not tok2:
            return 0.0
        return float(len(tok1 & tok2) / max(1, len(tok1 | tok2)))

    def compute_provider_similarity(self, prov1: str, prov2: str) -> float:
        p1 = self.preprocessor.clean_text(prov1)
        p2 = self.preprocessor.clean_text(prov2)
        if not p1 or not p2:
            return 0.5
        if p1 == p2:
            return 1.0
        if any(univ in p1 for univ in ["mit", "stanford", "harvard", "ibm", "michigan"]) and \
           any(univ in p2 for univ in ["mit", "stanford", "harvard", "ibm", "michigan"]):
            return 0.7
        return 0.2

    def compute_level_similarity(self, lvl1: str, lvl2: str) -> float:
        l1 = self.preprocessor.clean_text(lvl1)
        l2 = self.preprocessor.clean_text(lvl2)
        if not l1 or not l2:
            return 0.5
        if l1 == l2:
            return 1.0
        beginner_group = {"introductory", "beginner", "intro", "all levels"}
        if l1 in beginner_group and l2 in beginner_group:
            return 0.8
        return 0.3

    def _section_pair_sim(self, sec1: dict, sec2: dict, corpus_idfs: dict = None) -> float:
        has_name = bool(sec1["name_clean"] or sec2["name_clean"])
        has_desc = sec1["desc_len"] > 0 and sec2["desc_len"] > 0

        sim_name = self._title_sim(sec1["name_clean"], sec1["name_tokens"], sec2["name_clean"], sec2["name_tokens"]) if has_name else 0.0
        sim_desc = self._cosine_tfidf(sec1["desc_tf"], sec1["desc_len"], sec2["desc_tf"], sec2["desc_len"], corpus_idfs) if has_desc else sim_name

        if has_desc and has_name:
            return 0.4 * sim_name + 0.6 * sim_desc
        elif has_name:
            return sim_name
        elif has_desc:
            return sim_desc
        return 0.0

    def _sections_sim(self, secs1: list, secs2: list, corpus_idfs: dict = None) -> float:
        """Monge-Elkan best-match average over precomputed syllabus sections (name + description)."""
        if not secs1 or not secs2:
            return 0.0

        best1 = [max(self._section_pair_sim(m1, m2, corpus_idfs) for m2 in secs2) for m1 in secs1]
        best2 = [max(self._section_pair_sim(m2, m1, corpus_idfs) for m1 in secs1) for m2 in secs2]

        avg1 = sum(best1) / len(best1)
        avg2 = sum(best2) / len(best2)
        return float(0.5 * avg1 + 0.5 * avg2)

    def precompute(self, course: dict) -> dict:
        """Tokenize/clean everything for one course once, so evaluate_pair() over
        O(n^2) pairs only does cheap set/Counter operations, not re-tokenization."""
        title = course.get("title", "") or ""
        desc = course.get("description", "") or ""
        topics = course.get("topics", "") or ""
        outcomes = course.get("outcomes", "") or ""
        prereqs = course.get("prereqs", "") or ""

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
            "topic_tokens": set(self.preprocessor.tokenize(topics)),
            "outcome_tokens": set(self.preprocessor.tokenize(outcomes)),
            "prereq_clean": self.preprocessor.clean_text(prereqs),
            "prereq_tokens": set(self.preprocessor.tokenize(prereqs)),
            "sections": sections,
        }

    def evaluate_pair(self, f1: dict, f2: dict, corpus_idfs: dict = None) -> dict:
        c1, c2 = f1["raw"], f2["raw"]

        sim_title = self._title_sim(f1["title_clean"], f1["title_tokens"], f2["title_clean"], f2["title_tokens"])
        sim_desc = self._cosine_tfidf(f1["desc_tf"], f1["desc_len"], f2["desc_tf"], f2["desc_len"], corpus_idfs)

        if f1["sections"] and f2["sections"]:
            sim_topics = self._sections_sim(f1["sections"], f2["sections"], corpus_idfs)
        else:
            sim_topics = self._topic_match(f1["topic_tokens"], f2["topic_tokens"])

        sim_outcomes = self._outcomes_sim(f1["outcome_tokens"], f2["outcome_tokens"])
        sim_prereqs = self._prereqs_sim(f1["prereq_clean"], f1["prereq_tokens"], f2["prereq_clean"], f2["prereq_tokens"])
        sim_provider = self.compute_provider_similarity(c1.get("provider", ""), c2.get("provider", ""))
        sim_level = self.compute_level_similarity(c1.get("level", ""), c2.get("level", ""))

        final_score = (
            self.weights["w_title"] * sim_title +
            self.weights["w_desc"] * sim_desc +
            self.weights["w_topics"] * sim_topics +
            self.weights["w_outcomes"] * sim_outcomes +
            self.weights["w_prereqs"] * sim_prereqs +
            self.weights["w_provider"] * sim_provider +
            self.weights["w_level"] * sim_level
        )

        return {
            "course_id_1": c1.get("id"),
            "course_title_1": c1.get("title"),
            "source_1": c1.get("source"),
            "course_id_2": c2.get("id"),
            "course_title_2": c2.get("title"),
            "source_2": c2.get("source"),
            "sim_title": round(sim_title, 4),
            "sim_desc": round(sim_desc, 4),
            "sim_topics": round(sim_topics, 4),
            "sim_outcomes": round(sim_outcomes, 4),
            "sim_prereqs": round(sim_prereqs, 4),
            "sim_provider": round(sim_provider, 4),
            "sim_level": round(sim_level, 4),
            "final_score": round(final_score, 4)
        }
