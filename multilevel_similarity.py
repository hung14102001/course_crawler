import re
import math
import json
from collections import Counter
from rapidfuzz.distance import Levenshtein
from text_preprocessor import TextPreprocessor

# ponytail: section matching is O(len(secs1)*len(secs2)) per course pair; MIT
# lecture lists run 25 items (max 266). Capping bounds a single pair's cost -
# raise if section-level precision matters more than corpus-wide runtime.
MAX_SECTIONS_COMPARED = 12

# Every section name from one source opens the same way ("Lecture 01: ...",
# "Week 3: ..."), so the prefix is a per-source constant that makes any two of
# that source's courses look alike - the same problem Stanford's "CS 46: " title
# prefix caused. Stripped before the name is compared.
_SECTION_PREFIX = re.compile(
    r"^(lecture|lec|week|unit|module|session|chapter|part|topic|day)s?\s*\d+[a-z]?\s*[:.\-–]?\s*", re.I)

# Near-universal filler carrying no subject matter; two courses sharing them are
# not thereby similar. Matched against the cleaned name, so punctuation is gone.
_ADMIN_SECTIONS = {
    "introduction", "overview", "course overview", "syllabus", "grading", "welcome",
    "getting started", "conclusion", "summary", "course summary", "course wrap up",
    "wrap up", "final exam", "final project", "qualified assessment", "about the course",
}

# A section counts as "also taught over there" above this name similarity.
SECTION_MATCH_THRESHOLD = 0.5

# Below this many sections a syllabus is not a syllabus - a Coursera course whose
# single "module" repeats the course title would otherwise score 1.0 against any
# course containing one loosely similar chapter, since the coverage denominator is
# the shorter list. 5% of the courses that publish sections fall under this.
MIN_SECTIONS_COMPARED = 3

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

# Syllabus carries the most weight because what a course actually teaches is the
# strongest evidence of overlap: two courses can be titled and described quite
# differently and still cover the same chapters. It is also the sparsest feature
# (both sides publish a syllabus on 2.9% of cross-source pairs), but that costs
# the other pairs nothing - weighted_score() renormalizes over the features a pair
# actually has, so this weight only ever applies where the syllabus exists.
DEFAULT_WEIGHTS = {"w_title": 0.25, "w_desc": 0.30, "w_syllabus": 0.45}

# Two cuts, not one: three ordinal levels have two boundaries. Both were swept
# together against the gold set (evaluation.py --ablate) rather than solved as
# two separate binary problems, so the pair stays consistent.
#   score < 0.22          -> 0  no meaningful overlap
#   0.22 <= score < 0.38  -> 1  partial overlap, not a substitute
#   score >= 0.38         -> 2  duplicate
OVERLAP_CUTS = (0.22, 0.38)
OVERLAP_LEVELS = ("khác", "trùng một phần", "trùng lặp")


def overlap_level(score: float) -> int:
    """Which of the three overlap bands a score falls in."""
    return sum(score >= cut for cut in OVERLAP_CUTS)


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

    @staticmethod
    def _token_sim(clean1: str, tok1: set, clean2: str, tok2: set) -> float:
        """Similarity of two short names (course title, section heading)."""
        if clean1 == clean2:
            return 1.0
        lev_sim = Levenshtein.normalized_similarity(clean1, clean2)
        jaccard_sim = len(tok1 & tok2) / max(1, len(tok1 | tok2))
        return float(max(lev_sim, jaccard_sim))

    def _title_sim(self, clean1: str, tok1: set, clean2: str, tok2: set):
        if not clean1 or not clean2:
            return None
        return self._token_sim(clean1, tok1, clean2, tok2)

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

    @staticmethod
    def _name_overlap(tok1: set, tok2: set) -> float:
        """Token overlap of two section headings, no edit distance.

        Levenshtein is a typo measure, and on headings it fires on shared filler:
        "introduction to robotics on aws" vs "introduction and optimization
        problems" scores over 0.5 on characters alone while sharing no subject
        word at all. Containment sits alongside Jaccard so that a heading which is
        a subset of a longer one ("monte carlo" in "monte carlo simulation") still
        counts as taught in both.
        """
        if not tok1 or not tok2:
            return 0.0
        shared = len(tok1 & tok2)
        jaccard = shared / len(tok1 | tok2)
        containment = shared / min(len(tok1), len(tok2))
        return 0.5 * jaccard + 0.5 * containment

    def _sections_sim(self, secs1: list, secs2: list) -> float:
        """Share of the shorter syllabus whose sections also appear in the other one.

        Counting matched sections, not averaging match scores: "6 of these 10
        chapters are also taught over there" is what a partial overlap means, and
        an average is dragged down twice over - once by the 4 chapters that do
        differ, and again by any length gap (MIT publishes 25 lectures where
        Coursera publishes 5 modules, so most of MIT's find nothing to pair with).
        Dividing by the shorter syllabus keeps that length gap out of the score.
        """
        hits = [[self._name_overlap(a["tokens"], b["tokens"]) >= SECTION_MATCH_THRESHOLD
                 for b in secs2] for a in secs1]
        matched1 = sum(any(row) for row in hits)
        matched2 = sum(any(col) for col in zip(*hits))
        return min(matched1, matched2) / min(len(secs1), len(secs2))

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

        # No source publishes per-section descriptions (0 of 4406 sections carry
        # one), so a section is exactly its heading.
        names = []
        for sec in parsed_secs:
            if isinstance(sec, str):
                sec = {"name": sec}
            raw = sec.get("name") or sec.get("module_name", "") or ""
            name = self.preprocessor.clean_text(_SECTION_PREFIX.sub("", raw))
            if name and name not in _ADMIN_SECTIONS:
                names.append(name)

        # Sample across the whole syllabus rather than keeping the head: the first
        # lectures of any course are its introductory material, which looks alike
        # everywhere, and MIT's 25-lecture lists would be cut down to week one.
        if len(names) > MAX_SECTIONS_COMPARED:
            step = len(names) / MAX_SECTIONS_COMPARED
            names = [names[int(i * step)] for i in range(MAX_SECTIONS_COMPARED)]

        sections = [{"clean": n, "tokens": set(self.preprocessor.tokenize(n))} for n in names]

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
        has_secs = min(len(f1["sections"]), len(f2["sections"])) >= MIN_SECTIONS_COMPARED

        sims = {
            "sim_title": self._title_sim(f1["title_clean"], f1["title_tokens"],
                                         f2["title_clean"], f2["title_tokens"]),
            "sim_desc": self._cosine_tfidf(f1["desc_tf"], f1["desc_len"],
                                           f2["desc_tf"], f2["desc_len"], corpus_idfs) if has_desc else None,
            "sim_syllabus": self._sections_sim(f1["sections"], f2["sections"]) if has_secs else None,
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
        # The brief asks for the degree of overlap, so the Gold layer grades every
        # pair rather than only recording a score to be thresholded later.
        result["overlap_level"] = overlap_level(result["final_score"])
        result["overlap_label"] = OVERLAP_LEVELS[result["overlap_level"]]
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
    assert abs(weighted_score(dict(sims, sim_syllabus=0.0), w) - 0.55) < 1e-9

    # Nothing comparable at all -> 0, not a ZeroDivisionError.
    assert weighted_score({k: None for k in SIM_TO_WEIGHT}, w) == 0.0

    engine = MultiLevelSimilarityEngine()

    # Syllabus is the sparse feature: a pair with no sections on either side must
    # score on title+desc alone, not be penalised for what its source never published.
    a = engine.precompute({"id": "a", "title_norm": "Linear Algebra", "description": "vectors matrices eigenvalues"})
    b = engine.precompute({"id": "b", "title_norm": "Linear Algebra", "description": "vectors matrices eigenvalues"})
    res = engine.evaluate_pair(a, b)
    assert res["sim_syllabus"] is None and res["final_score"] == 1.0, res

    def secs(*names):
        return engine.precompute({"sections_json": json.dumps([{"module_name": n} for n in names])})["sections"]

    # Source-specific numbering must not survive into the comparison, and filler
    # headings must not count as shared content.
    assert secs("Lecture 01: Bit Hacks")[0]["clean"] == "bit hacks"
    assert secs("Week 3 - Bayesian Games")[0]["clean"] == "bayesian games"
    assert secs("Introduction", "Final Exam", "Course Wrap-Up") == []

    def raw_secs(*names):
        """Sections straight through, so aggregator behaviour is tested without
        MAX_SECTIONS_COMPARED thinning the list first."""
        return [{"clean": n, "tokens": set(engine.preprocessor.tokenize(n))} for n in names]

    shared = ["sorting algorithms", "graph traversal", "dynamic programming",
              "hash tables", "binary search trees", "shortest paths"]
    a_only = ["organic chemistry", "renaissance poetry", "fluid dynamics", "monetary policy"]
    b_only = ["photosynthesis", "macroeconomics", "jurisprudence", "cartography", "epidemiology",
              "linguistics", "astrophysics", "metallurgy", "phonology", "criminology",
              "bioinformatics", "ceramics", "seismology", "ornithology", "rhetoric",
              "genomics", "musicology", "paleontology", "immunology"]

    # 6 of a 10-chapter course are also taught in a 25-chapter one -> 0.6, the plain
    # reading of a partial overlap. A best-match average scores this ~0.47, docking
    # the longer syllabus for chapters the shorter one never had.
    short, long = raw_secs(*shared, *a_only), raw_secs(*shared, *b_only)
    assert abs(engine._sections_sim(short, long) - 0.6) < 1e-9, engine._sections_sim(short, long)

    # Identical syllabi of different lengths: everything the shorter one teaches is
    # covered, so the length gap alone must not lower the score.
    assert engine._sections_sim(raw_secs(*shared), raw_secs(*shared, "quantum field theory")) == 1.0

    # Nothing in common -> 0.
    assert engine._sections_sim(raw_secs(*a_only), raw_secs(*b_only)) == 0.0

    # Headings sharing only filler words are not a match, however close in characters.
    assert engine._name_overlap({"robotics", "aws"}, {"optimization", "problems"}) == 0.0

    # A one-module "syllabus" is not evidence: the feature drops out rather than
    # scoring 1.0 off its single entry.
    thin = engine.precompute({"sections_json": json.dumps([{"module_name": "Basics Economics"}])})
    thick = engine.precompute({"sections_json": json.dumps([{"module_name": n} for n in shared])})
    assert engine.evaluate_pair(thin, thick)["sim_syllabus"] is None

    # Over the cap, sections are sampled across the whole syllabus - a head-first
    # cut would keep only the introductory lectures every course shares.
    long_syllabus = secs(*[f"chapter on {w}" for w in b_only + b_only[:5]])
    assert len(long_syllabus) == MAX_SECTIONS_COMPARED
    assert long_syllabus[-1]["clean"] != f"chapter on {b_only[MAX_SECTIONS_COMPARED - 1]}"

    # Band boundaries are inclusive at the bottom, so a score sitting exactly on a
    # cut grades up - the same convention the gold-set sweep used.
    assert [overlap_level(s) for s in (0.0, 0.219, 0.22, 0.379, 0.38, 1.0)] == [0, 0, 1, 1, 2, 2]
    assert len(OVERLAP_LEVELS) == len(OVERLAP_CUTS) + 1

    graded = engine.evaluate_pair(a, b)
    assert graded["overlap_level"] == 2 and graded["overlap_label"] == "trùng lặp", graded

    print("similarity self-check passed")


if __name__ == "__main__":
    _self_check()
