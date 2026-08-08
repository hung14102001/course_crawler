import re
import html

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

    def clean_text(self, text: str) -> str:
        if not text or not isinstance(text, str):
            return ""

        # 1. Unescape HTML entities (e.g. &amp;, &lt;)
        text = html.unescape(text)

        # 2. Remove HTML tags using regex
        text = re.sub(r"<[^>]+>", " ", text)

        # 3. Remove URLs
        text = re.sub(r"https?://\S+|www\.\S+", " ", text)

        # 4. Lowercase normalization
        text = text.lower()

        # 5. Remove special non-alphanumeric characters (keep unicode spaces & letters)
        text = re.sub(r"[^\w\s]", " ", text)

        # 6. Normalize multiple spaces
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

    def tokenize_bigrams(self, text: str) -> list:
        unigrams = self.tokenize(text)
        if len(unigrams) < 2:
            return unigrams
        bigrams = [f"{unigrams[i]}_{unigrams[i+1]}" for i in range(len(unigrams) - 1)]
        return unigrams + bigrams

    def preprocess_pipeline(self, text: str) -> str:
        """Returns cleaned, stopword-filtered string for TF-IDF vectorization."""
        tokens = self.tokenize(text)
        return " ".join(tokens)

if __name__ == "__main__":
    prep = TextPreprocessor()
    sample = "<h1>Introduction to Algorithms</h1><p>Learn <b>sorting</b> &amp; graph search in Python!</p>"
    print("Cleaned:", prep.clean_text(sample))
    print("Tokens:", prep.tokenize(sample))
    print("Pipeline:", prep.preprocess_pipeline(sample))
