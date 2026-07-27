import json
import logging
import sqlite3
import re

try:
    import duckdb
    HAS_DUCKDB = True
except ImportError:
    HAS_DUCKDB = False

from database import Database
from config import DB_NAME, RAW_COLLECTION

logger = logging.getLogger(__name__)

# Formal Datalog LAV View Specifications
DATALOG_LAV_RULES = """
% Formal Local-As-View (LAV) Rules for Course Catalog Integration

% Mediated Schema G:
% Course(ID, Title, Desc, Topics, Outcomes, Prereqs, Syllabus, SectionsJSON, Provider, Level, Workload, Rating, Enrollment, CertType, Aid, URL, Source)

% 1. Coursera Local View mapping rule:
Coursera_View(id, T, D, Top, Out, Pre, Syl, Sec, P, L, W, R, E, Cert, Aid, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, P, L, W, R, E, Cert, Aid, URL, 'coursera').

% 2. EdX Local View mapping rule:
EdX_View(id, T, D, Top, Out, Pre, Syl, Sec, P, L, W, R, E, Cert, Aid, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, P, L, W, R, E, Cert, Aid, URL, 'edx').

% 3. MIT OCW Local View mapping rule:
MIT_View(id, T, D, Top, Out, Pre, Syl, Sec, 'MIT OpenCourseWare', L, W, null, null, Cert, true, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, 'MIT OpenCourseWare', L, W, null, null, Cert, true, URL, 'mit').

% 4. Stanford Local View mapping rule:
Stanford_View(id, T, D, Top, Out, Pre, Syl, Sec, 'Stanford University', L, W, null, null, Cert, false, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, 'Stanford University', L, W, null, null, Cert, false, URL, 'stanford').

% 5. Udemy Local View mapping rule:
Udemy_View(id, T, D, Top, Out, Pre, Syl, Sec, 'Udemy', L, W, R, E, Cert, false, URL) :-
    Course(id, T, D, Top, Out, Pre, Syl, Sec, 'Udemy', L, W, R, E, Cert, false, URL, 'udemy').
"""

class LAVDataIntegrator:
    def __init__(self, db_path="data/course_catalog.duckdb"):
        self.db_path = db_path
        self.use_duckdb = HAS_DUCKDB
        self.conn = None
        self._init_storage()

    def _init_storage(self):
        if self.use_duckdb:
            logger.info(f"Initializing DuckDB storage at '{self.db_path}'...")
            self.conn = duckdb.connect(self.db_path)
        else:
            sqlite_path = self.db_path.replace(".duckdb", ".sqlite")
            logger.info(f"DuckDB not installed; using SQLite storage at '{sqlite_path}'...")
            self.conn = sqlite3.connect(sqlite_path)

        # Re-create Mediated Schema Table with dedicated 'syllabus' & 'sections_json' fields
        create_sql = """
        DROP TABLE IF EXISTS mediated_courses;
        CREATE TABLE mediated_courses (
            id VARCHAR PRIMARY KEY,
            title TEXT,
            description TEXT,
            topics TEXT,
            outcomes TEXT,
            prereqs TEXT,
            syllabus TEXT,
            sections_json TEXT,
            provider VARCHAR,
            level VARCHAR,
            workload VARCHAR,
            rating_score REAL,
            enrollment INTEGER,
            certificate_type VARCHAR,
            financial_aid BOOLEAN,
            url TEXT,
            source VARCHAR
        );
        """
        if self.use_duckdb:
            self.conn.execute("DROP TABLE IF EXISTS mediated_courses;")
            self.conn.execute("""
            CREATE TABLE mediated_courses (
                id VARCHAR PRIMARY KEY,
                title TEXT,
                description TEXT,
                topics TEXT,
                outcomes TEXT,
                prereqs TEXT,
                syllabus TEXT,
                sections_json TEXT,
                provider VARCHAR,
                level VARCHAR,
                workload VARCHAR,
                rating_score REAL,
                enrollment INTEGER,
                certificate_type VARCHAR,
                financial_aid BOOLEAN,
                url TEXT,
                source VARCHAR
            );
            """)
        else:
            with self.conn:
                self.conn.executescript(create_sql)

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
        logger.info("Reading raw course documents from MongoDB...")
        db = Database(db_name=DB_NAME)

        sources = ["coursera", "edx", "mit", "stanford", "udemy"]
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

        if self.use_duckdb:
            self.conn.execute("DELETE FROM mediated_courses;")
        else:
            with self.conn:
                self.conn.execute("DELETE FROM mediated_courses;")

        inserted_count = 0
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

            # JSON serialized syllabus_sections
            syl_secs = raw_meta.get("syllabus_sections", [])
            sections_json = json.dumps(syl_secs, ensure_ascii=False) if syl_secs else "[]"

            desc = doc.get("description") or raw_meta.get("description") or doc.get("syllabus_raw", "")

            provider = raw_meta.get("provider") or ("MIT OpenCourseWare" if source == "mit" else ("Stanford University" if source == "stanford" else ("Udemy" if source == "udemy" else "Online Partner")))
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
            fin_aid = bool(raw_meta.get("financial_aid", True if source in ["coursera", "edx", "mit"] else False))

            cid = f"{source}_{idx+1}"

            if self.use_duckdb:
                self.conn.execute(
                    """
                    INSERT INTO mediated_courses 
                    (id, title, description, topics, outcomes, prereqs, syllabus, sections_json, provider, level, workload, rating_score, enrollment, certificate_type, financial_aid, url, source)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (cid, title, desc, topics, outcomes, prereqs, syllabus, sections_json, provider, level, workload, rating_score, enrollment, cert_type, fin_aid, url, source)
                )
            else:
                with self.conn:
                    self.conn.execute(
                        """
                        INSERT INTO mediated_courses 
                        (id, title, description, topics, outcomes, prereqs, syllabus, sections_json, provider, level, workload, rating_score, enrollment, certificate_type, financial_aid, url, source)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (cid, title, desc, topics, outcomes, prereqs, syllabus, sections_json, provider, level, workload, rating_score, enrollment, cert_type, fin_aid, url, source)
                    )
            inserted_count += 1

        logger.info(f"Materialized {inserted_count} unified courses into DuckDB/SQLite table 'mediated_courses'.")
        return inserted_count

    def fetch_all_mediated_courses(self) -> list:
        if self.use_duckdb:
            cur = self.conn.execute("SELECT * FROM mediated_courses;")
            cols = [desc[0] for desc in cur.description]
            rows = cur.fetchall()
        else:
            cur = self.conn.cursor()
            cur.execute("SELECT * FROM mediated_courses;")
            cols = [desc[0] for desc in cur.description]
            rows = cur.fetchall()

        results = []
        for r in rows:
            results.append(dict(zip(cols, r)))
        return results

    def close(self):
        if self.conn:
            self.conn.close()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    integrator = LAVDataIntegrator()
    count = integrator.transform_and_materialize()
    print(f"LAV Integration completed: {count} courses materialized.")
    integrator.close()
