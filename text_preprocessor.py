import re
import html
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

    def preprocess_pipeline(self, text: str) -> str:
        """Returns cleaned, stopword-filtered string for TF-IDF vectorization."""
        tokens = self.tokenize(text)
        return " ".join(tokens)

def build_corpus_idfs(preprocessor: "TextPreprocessor", courses: list) -> dict:
    """IDF over title+description+topics+outcomes, shared by the Gold run (main.py)
    and the evaluation harness (evaluation.py) so both score pairs the same way."""
    total_docs = len(courses)
    if total_docs == 0:
        return {}

    df = Counter()
    for c in courses:
        text = f"{c.get('title', '')} {c.get('description', '')} {c.get('topics', '')} {c.get('outcomes', '')}"
        for tok in set(preprocessor.tokenize(text)):
            df[tok] += 1

    return {word: math.log((1.0 + total_docs) / (1.0 + freq)) + 1.0 for word, freq in df.items()}


if __name__ == "__main__":
    prep = TextPreprocessor()
    sample = "<h1>Introduction to Algorithms</h1><p>Learn <b>sorting</b> &amp; graph search in Python!</p>"
    print("Cleaned:", prep.clean_text(sample))
    print("Tokens:", prep.tokenize(sample))
    print("Pipeline:", prep.preprocess_pipeline(sample))
