import math
import re
import json
from collections import Counter
from text_preprocessor import TextPreprocessor

class MultiLevelSimilarityEngine:
    def __init__(self, weights: dict = None):
        self.preprocessor = TextPreprocessor()
        # Default Weights per User Requirement
        self.weights = weights or {
            "w_title": 0.15,
            "w_desc": 0.25,
            "w_topics": 0.20,
            "w_outcomes": 0.20,
            "w_prereqs": 0.10,
            "w_provider": 0.05,
            "w_level": 0.05
        }

    # -------------------------------------------------------------
    # 1. Title Distance (Levenshtein & Token Jaccard)
    # -------------------------------------------------------------
    @staticmethod
    def levenshtein_distance(s1: str, s2: str) -> int:
        if len(s1) < len(s2):
            return MultiLevelSimilarityEngine.levenshtein_distance(s2, s1)
        if len(s2) == 0:
            return len(s1)

        previous_row = range(len(s2) + 1)
        for i, c1 in enumerate(s1):
            current_row = [i + 1]
            for j, c2 in enumerate(s2):
                insertions = previous_row[j + 1] + 1
                deletions = current_row[j] + 1
                substitutions = previous_row[j] + (c1 != c2)
                current_row.append(min(insertions, deletions, substitutions))
            previous_row = current_row

        return previous_row[-1]

    def compute_title_similarity(self, title1: str, title2: str) -> float:
        t1 = self.preprocessor.clean_text(title1)
        t2 = self.preprocessor.clean_text(title2)
        if not t1 and not t2:
            return 1.0
        if not t1 or not t2:
            return 0.0
        if t1 == t2:
            return 1.0

        max_len = max(len(t1), len(t2))
        dist = self.levenshtein_distance(t1, t2)
        lev_sim = max(0.0, 1.0 - (dist / max_len))

        # Token set Jaccard fallback for titles with word reordering
        tok1 = set(self.preprocessor.tokenize(title1))
        tok2 = set(self.preprocessor.tokenize(title2))
        jaccard_sim = len(tok1.intersection(tok2)) / max(1, len(tok1.union(tok2)))

        return float(max(lev_sim, jaccard_sim))

    # -------------------------------------------------------------
    # 2. Description Similarity (TF-IDF & Cosine Similarity)
    # -------------------------------------------------------------
    def compute_cosine_tfidf(self, text1: str, text2: str, corpus_idfs: dict = None) -> float:
        toks1 = self.preprocessor.tokenize(text1)
        toks2 = self.preprocessor.tokenize(text2)

        if not toks1 or not toks2:
            return 0.0

        tf1 = Counter(toks1)
        tf2 = Counter(toks2)

        all_words = set(tf1.keys()).union(set(tf2.keys()))

        vec1 = []
        vec2 = []

        for word in all_words:
            idf = corpus_idfs.get(word, 1.0) if corpus_idfs else 1.0
            vec1.append((tf1[word] / len(toks1)) * idf)
            vec2.append((tf2[word] / len(toks2)) * idf)

        dot_prod = sum(v1 * v2 for v1, v2 in zip(vec1, vec2))
        mag1 = math.sqrt(sum(v1 * v1 for v1 in vec1))
        mag2 = math.sqrt(sum(v2 * v2 for v2 in vec2))

        if mag1 == 0 or mag2 == 0:
            return 0.0

        return float(dot_prod / (mag1 * mag2))

    # -------------------------------------------------------------
    # 3. Monge-Elkan Syllabus Sections Matching (Name + Description)
    # -------------------------------------------------------------
    def compute_syllabus_sections_similarity(self, secs1: list, secs2: list, corpus_idfs: dict = None) -> float:
        """
        Monge-Elkan Best-Match Average algorithm over syllabusSections:
        Compares module Name (Levenshtein/Jaccard) and Description (TF-IDF Cosine).
        Ignores timeRequired.
        """
        if not secs1 or not secs2:
            return 0.0

        def module_pair_sim(m1: dict, m2: dict) -> float:
            if isinstance(m1, str):
                m1 = {"name": m1}
            if isinstance(m2, str):
                m2 = {"name": m2}

            name1 = m1.get("name") or m1.get("module_name", "")
            name2 = m2.get("name") or m2.get("module_name", "")
            desc1 = m1.get("description", "")
            desc2 = m2.get("description", "")

            sim_name = self.compute_title_similarity(name1, name2) if (name1 or name2) else 0.0
            sim_desc = self.compute_cosine_tfidf(desc1, desc2, corpus_idfs) if (desc1 and desc2) else sim_name

            if desc1 and desc2 and name1 and name2:
                return 0.4 * sim_name + 0.6 * sim_desc
            elif name1 and name2:
                return sim_name
            elif desc1 and desc2:
                return sim_desc
            return 0.0

        # Best match 1-way: secs1 -> secs2
        best1 = []
        for m1 in secs1:
            best_sim = max([module_pair_sim(m1, m2) for m2 in secs2]) if secs2 else 0.0
            best1.append(best_sim)

        # Best match 2-way: secs2 -> secs1
        best2 = []
        for m2 in secs2:
            best_sim = max([module_pair_sim(m2, m1) for m1 in secs1]) if secs1 else 0.0
            best2.append(best_sim)

        avg1 = sum(best1) / len(best1) if best1 else 0.0
        avg2 = sum(best2) / len(best2) if best2 else 0.0

        return float(0.5 * avg1 + 0.5 * avg2)

    def compute_topic_matching(self, topics1: str, topics2: str) -> float:
        t1_set = set(self.preprocessor.tokenize(topics1))
        t2_set = set(self.preprocessor.tokenize(topics2))

        if not t1_set or not t2_set:
            return 0.0

        intersection = len(t1_set.intersection(t2_set))
        union = len(t1_set.union(t2_set))
        min_len = min(len(t1_set), len(t2_set))

        jaccard = intersection / max(1, union)
        overlap = intersection / max(1, min_len)

        return float(0.5 * jaccard + 0.5 * overlap)

    # -------------------------------------------------------------
    # 4. Outcomes Similarity (Soft TF-IDF / Jaccard on Skills)
    # -------------------------------------------------------------
    def compute_outcomes_similarity(self, out1: str, out2: str) -> float:
        o1_set = set(self.preprocessor.tokenize(out1))
        o2_set = set(self.preprocessor.tokenize(out2))

        if not o1_set or not o2_set:
            return 0.0

        intersection = len(o1_set.intersection(o2_set))
        union = len(o1_set.union(o2_set))

        return float(intersection / max(1, union))

    # -------------------------------------------------------------
    # 5. Prerequisites Similarity (Exact Match / Overlap)
    # -------------------------------------------------------------
    def compute_prereqs_similarity(self, pre1: str, pre2: str) -> float:
        p1 = self.preprocessor.clean_text(pre1)
        p2 = self.preprocessor.clean_text(pre2)

        if "none" in p1 and "none" in p2:
            return 1.0
        if not p1 or not p2:
            return 0.0

        toks1 = set(self.preprocessor.tokenize(pre1))
        toks2 = set(self.preprocessor.tokenize(pre2))

        if not toks1 or not toks2:
            return 0.0

        return float(len(toks1.intersection(toks2)) / max(1, len(toks1.union(toks2))))

    # -------------------------------------------------------------
    # 6. Extra Metadata Similarities (Provider & Level)
    # -------------------------------------------------------------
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

    # -------------------------------------------------------------
    # 7. Aggregate Score Calculation
    # -------------------------------------------------------------
    def evaluate_pair_similarity(self, course1: dict, course2: dict, corpus_idfs: dict = None) -> dict:
        sim_title = self.compute_title_similarity(course1.get("title", ""), course2.get("title", ""))
        sim_desc = self.compute_cosine_tfidf(course1.get("desc", ""), course2.get("desc", ""), corpus_idfs)
        
        # Parse sections_json if available for Monge-Elkan module comparison
        secs1 = []
        secs2 = []
        try:
            raw_s1 = course1.get("sections_json")
            if raw_s1:
                secs1 = json.loads(raw_s1) if isinstance(raw_s1, str) else raw_s1
        except Exception:
            pass

        try:
            raw_s2 = course2.get("sections_json")
            if raw_s2:
                secs2 = json.loads(raw_s2) if isinstance(raw_s2, str) else raw_s2
        except Exception:
            pass

        if secs1 and secs2:
            sim_topics = self.compute_syllabus_sections_similarity(secs1, secs2, corpus_idfs)
        else:
            sim_topics = self.compute_topic_matching(course1.get("topics", ""), course2.get("topics", ""))

        sim_outcomes = self.compute_outcomes_similarity(course1.get("outcomes", ""), course2.get("outcomes", ""))
        sim_prereqs = self.compute_prereqs_similarity(course1.get("prereqs", ""), course2.get("prereqs", ""))
        sim_provider = self.compute_provider_similarity(course1.get("provider", ""), course2.get("provider", ""))
        sim_level = self.compute_level_similarity(course1.get("level", ""), course2.get("level", ""))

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
            "course_id_1": course1.get("id"),
            "course_title_1": course1.get("title"),
            "source_1": course1.get("source"),
            "course_id_2": course2.get("id"),
            "course_title_2": course2.get("title"),
            "source_2": course2.get("source"),
            "sim_title": round(sim_title, 4),
            "sim_desc": round(sim_desc, 4),
            "sim_topics": round(sim_topics, 4),
            "sim_outcomes": round(sim_outcomes, 4),
            "sim_prereqs": round(sim_prereqs, 4),
            "sim_provider": round(sim_provider, 4),
            "sim_level": round(sim_level, 4),
            "final_score": round(final_score, 4)
        }
