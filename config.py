import os

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = os.getenv("MONGO_DB", "syllabus")

RAW_COLLECTION = "raw_courses"
GLOBAL_COLLECTION = "global_courses"
MATCHES_COLLECTION = "match_results"

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
}

DEFAULT_QUERIES = [
    "computer science", "machine learning", "algorithms", "economics",
    "electrical engineering", "mechanical engineering", "mathematics",
    "statistics", "physics", "biology"
]

STANFORD_DEPARTMENTS = ["CS", "EE", "ECON", "MATH", "ME", "STATS", "MS&E", "PSYCH", "BIO"]
