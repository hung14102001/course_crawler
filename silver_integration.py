import json
import logging

from database import Database
from config import DB_NAME, RAW_COLLECTION, SILVER_COLLECTION
from storage import get_storage

logger = logging.getLogger(__name__)

# Formal Datalog LAV View Specifications
DATALOG_LAV_RULES = """
% Formal Local-As-View (LAV) Rules for Course Catalog Integration

% Mediated Schema G:
% Course(ID, Title, Desc, Topics, Outcomes, Prereqs, Syllabus, SectionsJSON, Provider, Level, Workload, Rating, Enrollment, CertType, Aid, URL, Source)

% 1. Coursera Local View mapping rule:
Coursera_View(id, T, D, Top, Out, Pre, Syl, Sec, P, L, W, R, E, Cert, Aid, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, P, L, W, R, E, Cert, Aid, URL, 'coursera').

% 2. MIT OCW Local View mapping rule:
MIT_View(id, T, D, Top, Out, Pre, Syl, Sec, 'MIT OpenCourseWare', L, W, null, null, Cert, true, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, 'MIT OpenCourseWare', L, W, null, null, Cert, true, URL, 'mit').

% 3. Stanford Local View mapping rule:
Stanford_View(id, T, D, Top, Out, Pre, Syl, Sec, 'Stanford University', L, W, null, null, Cert, false, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, 'Stanford University', L, W, null, null, Cert, false, URL, 'stanford').

% 4. Harvard Local View mapping rule:
Harvard_View(id, T, D, Top, Out, Pre, Syl, Sec, 'Harvard University', L, W, null, null, Cert, false, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, 'Harvard University', L, W, null, null, Cert, false, URL, 'harvard').
"""


class SilverLayerBuilder:
    """Bronze (raw_courses) -> Silver (integrated_data): LAV mediated-schema mapping."""

    def __init__(self, db=None):
        self.db = db if db is not None else Database(db_name=DB_NAME).db
        self.storage = get_storage(self.db, SILVER_COLLECTION)

    def extract_topics_string(self, raw_meta: dict) -> str:
        syl_sections = raw_meta.get("syllabus_sections", [])
        topics = []
        if isinstance(syl_sections, list):
            for sec in syl_sections:
                if isinstance(sec, dict) and sec.get("module_name"):
                    topics.append(sec.get("module_name"))
                elif isinstance(sec, dict) and sec.get("name"):
                    topics.append(sec.get("name"))
                elif isinstance(sec, str):
                    topics.append(sec)
        return " | ".join(topics) if topics else ""

    def extract_outcomes_string(self, raw_meta: dict) -> str:
        skills = raw_meta.get("skills", [])
        if isinstance(skills, list):
            return " | ".join(str(s) for s in skills if s)
        elif isinstance(skills, str):
            return skills
        return ""

    def extract_prereqs_string(self, raw_meta: dict) -> str:
        prereqs = raw_meta.get("prerequisites", "")
        if isinstance(prereqs, list):
            return " | ".join(str(p) for p in prereqs if p)
        return str(prereqs or "None specified")

    def transform_and_materialize(self) -> int:
        logger.info("Reading raw course documents from MongoDB (Bronze)...")
        db = Database(db_name=DB_NAME)

        sources = ["coursera", "mit", "stanford", "harvard"]
        all_docs = []

        raw_coll = db.get_collection(RAW_COLLECTION)
        docs_raw = list(raw_coll.find({}))
        if docs_raw:
            all_docs.extend(docs_raw)
        else:
            for src in sources:
                coll = db.get_collection(src)
                all_docs.extend(list(coll.find({})))

        logger.info(f"Retrieved total {len(all_docs)} raw documents from MongoDB.")

        silver_records = []
        seen_urls = set()

        for idx, doc in enumerate(all_docs):
            url = doc.get("url", "")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)

            source = str(doc.get("source", "unknown")).lower()
            title = doc.get("title", "")
            if not title:
                continue

            raw_meta = doc.get("raw_meta", {})
            if not isinstance(raw_meta, dict):
                raw_meta = {}

            topics = self.extract_topics_string(raw_meta)
            outcomes = self.extract_outcomes_string(raw_meta)
            prereqs = self.extract_prereqs_string(raw_meta)

            syllabus = doc.get("syllabus_raw") or topics
            syl_secs = raw_meta.get("syllabus_sections", [])
            desc = doc.get("description") or raw_meta.get("description") or doc.get("syllabus_raw", "")

            provider = raw_meta.get("provider") or (
                "MIT OpenCourseWare" if source == "mit" else
                ("Stanford University" if source == "stanford" else
                 ("Harvard University" if source == "harvard" else "Online Partner"))
            )
            level = raw_meta.get("level", "Introductory")
            workload = raw_meta.get("workload", "Self-paced")

            rating_obj = raw_meta.get("rating")
            rating_score = None
            if isinstance(rating_obj, dict):
                rating_score = rating_obj.get("ratingValue")
            elif isinstance(rating_obj, (int, float)):
                rating_score = float(rating_obj)

            enrollment = raw_meta.get("enrollment")
            if isinstance(enrollment, str) and enrollment.isdigit():
                enrollment = int(enrollment)
            elif not isinstance(enrollment, int):
                enrollment = None

            cert_type = raw_meta.get("certificate_type", "Certificate")
            fin_aid = bool(raw_meta.get("financial_aid", True if source in ["coursera", "mit"] else False))

            cid = f"{source}_{idx + 1}"

            silver_records.append({
                "id": cid,
                "title": title,
                "description": desc,
                "topics": topics,
                "outcomes": outcomes,
                "prereqs": prereqs,
                "syllabus": syllabus,
                "sections_json": json.dumps(syl_secs, ensure_ascii=False) if syl_secs else "[]",
                "provider": provider,
                "level": level,
                "workload": workload,
                "rating_score": rating_score,
                "enrollment": enrollment,
                "certificate_type": cert_type,
                "financial_aid": fin_aid,
                "url": url,
                "source": source,
                "department_raw": str(doc.get("department_raw", "")),
            })

        self.storage.replace_all(silver_records)
        logger.info(f"Materialized {len(silver_records)} unified courses into Silver layer ('{SILVER_COLLECTION}').")
        return len(silver_records)

    def fetch_all_mediated_courses(self) -> list:
        return self.storage.fetch_all()

    def close(self):
        pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    builder = SilverLayerBuilder()
    count = builder.transform_and_materialize()
    print(f"Silver layer build completed: {count} courses materialized.")
