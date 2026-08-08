import re
import os
import html
import json
import math
from collections import Counter

# Common English & Vietnamese Stopwords for course syllabus processing
ENGLISH_STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and", "any", "are", "aren't",
    "as", "at", "be", "because", "been", "before", "being", "below", "between", "both", "but", "by",
    "can", "cannot", "could", "couldn't", "did", "didn't", "do", "does", "doesn't", "doing", "don't",
    "down", "during", "each", "few", "for", "from", "further", "had", "hadn't", "has", "hasn't", "have",
    "haven't", "having", "he", "he'd", "he'll", "he's", "her", "here", "here's", "hers", "herself", "him",
    "himself", "his", "how", "how's", "i", "i'd", "i'll", "i'm", "i've", "if", "in", "into", "is", "isn't",
    "it", "it's", "its", "itself", "let's", "me", "more", "most", "mustn't", "my", "myself", "no", "nor",
    "not", "of", "off", "on", "once", "only", "or", "other", "ought", "our", "ours", "ourselves", "out",
    "over", "own", "same", "shan't", "she", "she'd", "she'll", "she's", "should", "shouldn't", "so", "some",
    "such", "than", "that", "that's", "the", "their", "theirs", "them", "themselves", "then", "there", "there's",
    "these", "they", "they'd", "they'll", "they're", "they've", "this", "those", "through", "to", "too",
    "under", "until", "up", "very", "was", "wasn't", "we", "we'd", "we'll", "we're", "we've", "were",
    "weren't", "what", "what's", "when", "when's", "where", "where's", "which", "while", "who", "who's",
    "whom", "why", "why's", "with", "won't", "would", "wouldn't", "you", "you'd", "you'll", "you're",
    "you've", "your", "yours", "yourself", "yourselves", "course", "learn", "students", "will", "module",
    "unit", "session", "lecture", "overview", "introduction", "part", "section", "flexible"
}

VIETNAMESE_STOPWORDS = {
    "và", "của", "là", "trong", "với", "cho", "được", "các", "những", "thì", "mà", "bằng", "về", "đã",
    "này", "khi", "tại", "từ", "nếu", "để", "ra", "đến", "theo", "sau", "đó", "như", "nhưng", "cũng",
    "rất", "nhiều", "hơn", "hoặc", "vì", "nên", "môn", "học", "bài", "giảng"
}

STOPWORDS = ENGLISH_STOPWORDS.union(VIETNAMESE_STOPWORDS)

class TextPreprocessor:
    def __init__(self, remove_stopwords: bool = True):
        self.remove_stopwords = remove_stopwords

    def sanitize_text(self, text: str) -> str:
        """HTML/URL cleanup only, casing and punctuation preserved. Used at
        crawl time on raw source text (source markup varies per site), before
        it becomes the display-facing title/description stored in Silver."""
        if not text or not isinstance(text, str):
            return ""

        text = html.unescape(text)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"https?://\S+|www\.\S+", " ", text)
        text = re.sub(r"\s+", " ", text).strip()

        return text

    def clean_text(self, text: str) -> str:
        """Full normalization for similarity matching: lowercase, punctuation
        stripped. Not for display - use sanitize_text() to keep text readable."""
        text = self.sanitize_text(text)
        if not text:
            return ""

        text = text.lower()
        text = re.sub(r"[^\w\s]", " ", text)
        text = re.sub(r"\s+", " ", text).strip()

        return text

    def tokenize(self, text: str) -> list:
        cleaned = self.clean_text(text)
        if not cleaned:
            return []

        words = cleaned.split()
        if self.remove_stopwords:
            words = [w for w in words if w not in STOPWORDS and len(w) > 1]
        return words

IDF_PATH = "data/corpus_idf.json"


class CorpusIDF:
    """Frozen IDF weights over title+description+outcomes+subject_tags.

    Frozen, not recomputed per run: IDF is part of the scoring function, so
    letting it drift with the corpus silently rescores every pair. Gold labels
    collected against one IDF and a threshold calibrated against another are
    not comparable, which makes the whole evaluation unreproducible. Crawl more
    courses and the old weights still apply - pass rebuild=True to move to a new
    frozen version deliberately, and re-run the evaluation when you do.
    """

    def __init__(self, weights: dict, total_docs: int):
        self.weights = weights
        # An unseen word appeared in no document, so it is the rarest thing there
        # is and takes the df=0 weight. Defaulting to 1.0 (the floor, i.e. a word
        # in *every* document) treated new vocabulary as the most common of all.
        self.oov = math.log(1.0 + total_docs) + 1.0

    def __getitem__(self, word: str) -> float:
        return self.weights.get(word, self.oov)

    def __len__(self) -> int:
        return len(self.weights)

    @classmethod
    def build(cls, preprocessor: "TextPreprocessor", courses: list) -> "CorpusIDF":
        df = Counter()
        for c in courses:
            text = " ".join(str(c.get(f) or "") for f in ("title_norm", "description", "outcomes", "subject_tags"))
            for tok in set(preprocessor.tokenize(text)):
                df[tok] += 1
        n = len(courses)
        return cls({w: math.log((1.0 + n) / (1.0 + freq)) + 1.0 for w, freq in df.items()}, n)

    @classmethod
    def load_or_build(cls, preprocessor: "TextPreprocessor", courses: list,
                      path: str = IDF_PATH, rebuild: bool = False) -> "CorpusIDF":
        if not rebuild and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                blob = json.load(f)
            return cls(blob["weights"], blob["total_docs"])

        idf = cls.build(preprocessor, courses)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"total_docs": len(courses), "weights": idf.weights}, f)
        return idf


def _self_check():
    prep = TextPreprocessor()
    sample = "<h1>Introduction to Algorithms</h1><p>Learn <b>sorting</b> &amp; graph search in Python!</p>"
    assert prep.tokenize(sample) == ["algorithms", "sorting", "graph", "search", "python"]

    idf = CorpusIDF.build(prep, [{"title_norm": "Linear Algebra", "description": "matrices everywhere"},
                                 {"title_norm": "Graph Theory", "description": "graphs everywhere"}])
    # A word in every document sits at the floor; a rarer one scores higher...
    assert idf["everywhere"] < idf["matrices"]
    # ...and a word in no document is rarer still, so it must beat both.
    assert idf["quantum"] > idf["matrices"], (idf["quantum"], idf["matrices"])

    print("text preprocessor self-check passed")


if __name__ == "__main__":
    _self_check()
