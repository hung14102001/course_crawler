import os

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")

# One MongoDB, one database per medallion layer. Within each layer database,
# one collection per data source (coursera, mit, stanford, harvard).
BRONZE_DB = os.getenv("MONGO_BRONZE_DB", "bronze")
SILVER_DB = os.getenv("MONGO_SILVER_DB", "silver")
GOLD_DB = os.getenv("MONGO_GOLD_DB", "gold")

SOURCES = ["coursera", "mit", "stanford", "harvard"]  # Bronze collection names, raw schema differs per source
SILVER_COLLECTION = "integrated_data"  # LAV mediated schema, one unified collection ('source' is just a field)
GOLD_COLLECTION = "similarity_pairs"   # cross-source pairs, doesn't split by source

# Courses fetched per target. MIT/Coursera run 42 topic queries, Stanford 17
# departments and Harvard 12 subjects - one shared limit would hand MIT and
# Coursera 3x the corpus and skew every cross-source comparison toward them.
# These values aim at a comparable number of courses per source.
SOURCE_LIMITS = {
    "mit": 10,        # 42 queries
    "coursera": 10,   # 42 queries
    "stanford": 25,   # 17 departments
    "harvard": 35,    # 12 subjects
}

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
