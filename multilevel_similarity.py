import math
import json
from collections import Counter
from text_preprocessor import TextPreprocessor

MAX_SECTIONS_COMPARED = 6


class MultiLevelSimilarityEngine:
    """S_content similarity engine using 3 features:
    1. sim_title (0.35): IDF-weighted token overlap
    2. sim_desc (0.45): TF-IDF cosine with sublinear TF + bigrams
    3. sim_syllabus (0.20): Monge-Elkan on syllabus sections (name + desc)
    """

    def __init__(self, weights: dict = None):
        self.preprocessor = TextPreprocessor()
        self.weights = weights or {
            "w_title": 0.35,
            "w_desc": 0.45,
            "w_syllabus": 0.20
        }

    def _title_sim_idf(self, tok1: set, tok2: set, clean1: str, clean2: str, corpus_idfs: dict = None) -> float:
        """IDF-weighted token overlap: sum(idf(w) for w in intersection) / sum(idf(w) for w in union)."""
        if not clean1 and not clean2:
            return 1.0
        if not clean1 or not clean2:
            return 0.0
        if clean1 == clean2:
            return 1.0

        intersection = tok1 & tok2
        union = tok1 | tok2
        if not union:
            return 0.0

        if not corpus_idfs:
            return float(len(intersection) / len(union))

        num_idf = sum(corpus_idfs.get(w, 1.0) for w in intersection)
        den_idf = sum(corpus_idfs.get(w, 1.0) for w in union)
        return float(num_idf / den_idf) if den_idf > 0 else 0.0

    def _cosine_tfidf_sublinear(self, tf1: Counter, tf2: Counter, corpus_idfs: dict = None) -> float:
        """TF-IDF Cosine similarity with sublinear term frequency: tf_sub = 1 + log(tf).
        Evaluated on unigrams and bigrams."""
        if not tf1 or not tf2:
            return 0.0

        dot = mag1 = mag2 = 0.0
        for word in tf1.keys() | tf2.keys():
            idf = corpus_idfs.get(word, 1.0) if corpus_idfs else 1.0
            count1 = tf1.get(word, 0)
            count2 = tf2.get(word, 0)

            v1 = (1.0 + math.log(count1)) * idf if count1 > 0 else 0.0
            v2 = (1.0 + math.log(count2)) * idf if count2 > 0 else 0.0

            dot += v1 * v2
            mag1 += v1 * v1
            mag2 += v2 * v2

        if mag1 == 0 or mag2 == 0:
            return 0.0
        return float(dot / math.sqrt(mag1 * mag2))

    def _section_pair_sim(self, sec1: dict, sec2: dict, corpus_idfs: dict = None) -> float:
        """Pairwise section similarity combining section name and description."""
        has_name = bool(sec1["name_clean"] or sec2["name_clean"])
        has_desc = sec1["desc_len"] > 0 and sec2["desc_len"] > 0

        sim_name = self._title_sim_idf(sec1["name_tokens"], sec2["name_tokens"], sec1["name_clean"], sec2["name_clean"], corpus_idfs) if has_name else 0.0
        sim_desc = self._cosine_tfidf_sublinear(sec1["desc_tf_bigrams"], sec2["desc_tf_bigrams"], corpus_idfs) if has_desc else sim_name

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
        best2 = [max(self._section_pair_sim(m2, m1, corpus_idfs) for m1 in secs1) for m2 in secs1]

        avg1 = sum(best1) / len(best1)
        avg2 = sum(best2) / len(best2)
        return float(0.5 * avg1 + 0.5 * avg2)

    def precompute(self, course: dict) -> dict:
        """Tokenize unigrams and bigrams for title, description, topics, and syllabus sections."""
        title = course.get("title", "") or ""
        desc = course.get("description", "") or ""
        topics = course.get("topics", "") or ""
        outcomes = course.get("outcomes", "") or ""

        title_clean = self.preprocessor.clean_text(title)
        title_tokens_list = self.preprocessor.tokenize_bigrams(title)
        title_tokens = set(title_tokens_list)

        desc_toks_bigrams = self.preprocessor.tokenize_bigrams(desc)

        topics_clean = self.preprocessor.clean_text(topics)
        topics_tokens = set(self.preprocessor.tokenize_bigrams(topics))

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
            sdesc_toks_bigrams = self.preprocessor.tokenize_bigrams(sdesc)
            sections.append({
                "name_clean": self.preprocessor.clean_text(name),
                "name_tokens": set(self.preprocessor.tokenize_bigrams(name)),
                "desc_tf_bigrams": Counter(sdesc_toks_bigrams),
                "desc_len": len(sdesc_toks_bigrams),
            })

        return {
            "raw": course,
            "title_clean": title_clean,
            "title_tokens": title_tokens,
            "desc_tf_bigrams": Counter(desc_toks_bigrams),
            "desc_len": len(desc_toks_bigrams),
            "topics_clean": topics_clean,
            "topics_tokens": topics_tokens,
            "sections": sections,
        }

    def evaluate_pair(self, f1: dict, f2: dict, corpus_idfs: dict = None) -> dict:
        c1, c2 = f1["raw"], f2["raw"]

        # Feature 1: sim_title (IDF-weighted token overlap)
        sim_title = self._title_sim_idf(f1["title_tokens"], f2["title_tokens"], f1["title_clean"], f2["title_clean"], corpus_idfs)

        # Feature 2: sim_desc (TF-IDF cosine with sublinear TF + bigrams)
        sim_desc = self._cosine_tfidf_sublinear(f1["desc_tf_bigrams"], f2["desc_tf_bigrams"], corpus_idfs)

        # Feature 3: sim_syllabus (Monge-Elkan on syllabus sections: name + desc)
        if f1["sections"] and f2["sections"]:
            sim_syllabus = self._sections_sim(f1["sections"], f2["sections"], corpus_idfs)
        else:
            sim_syllabus = self._title_sim_idf(f1["topics_tokens"], f2["topics_tokens"], f1["topics_clean"], f2["topics_clean"], corpus_idfs)

        # Weighted sum for S_content
        s_content = (
            self.weights["w_title"] * sim_title +
            self.weights["w_desc"] * sim_desc +
            self.weights["w_syllabus"] * sim_syllabus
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
            "sim_syllabus": round(sim_syllabus, 4),
            "final_score": round(s_content, 4)
        }
