import os

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = os.getenv("MONGO_DB", "syllabus")

# Medallion layers. All three live in MongoDB today; GOLD_BACKEND is the one
# knob to flip if the Gold layer later moves to DuckDB or another store.
RAW_COLLECTION = "raw_courses"          # Bronze
BRONZE_COLLECTION = RAW_COLLECTION
SILVER_COLLECTION = "integrated_data"   # Silver
GOLD_COLLECTION = "evaluation_data"     # Gold
GOLD_BACKEND = os.getenv("GOLD_BACKEND", "mongo")

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
}

DEFAULT_QUERIES = [
    "computer science", "machine learning", "algorithms", "economics",
    "electrical engineering", "mechanical engineering", "mathematics",
    "statistics", "physics", "biology", "data science", "artificial intelligence",
    "deep learning", "chemistry", "psychology", "finance", "accounting",
    "marketing", "business management", "civil engineering", "chemical engineering",
    "robotics", "cybersecurity", "web development", "database systems",
    "networking", "operating systems", "software engineering", "linear algebra",
    "calculus", "probability", "philosophy", "history", "sociology",
    "political science", "environmental science", "biotechnology", "neuroscience",
    "artificial neural networks", "cloud computing", "blockchain", "design"
]

STANFORD_DEPARTMENTS = [
    "CS", "EE", "ECON", "MATH", "ME", "STATS", "MS&E", "PSYCH", "BIO",
    "CHEM", "PHYSICS", "CEE", "HISTORY", "PHIL", "SOC", "POLISCI", "BIOE"
]

HARVARD_SUBJECTS = [
    "art-design", "business", "computer-science", "data-science",
    "education-teaching", "health-medicine", "humanities", "mathematics",
    "programming", "science", "social-sciences", "theology"
]
