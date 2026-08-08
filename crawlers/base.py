from abc import ABC, abstractmethod
from datetime import datetime, timezone
import logging
import time

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

class BaseCrawler(ABC):
    def __init__(self, source_name: str, db_instance):
        self.source_name = source_name
        self.db = db_instance
        self.logger = logging.getLogger(self.__class__.__name__)

    @abstractmethod
    def crawl(self, query_or_dept: str, limit: int = 50) -> list:
        """Crawl courses for a specific query or department"""
        pass

    def build_raw_document(self, title: str, syllabus_raw: str, department_raw: str, url: str, raw_meta: dict = None) -> dict:
        return {
            "source": self.source_name,
            "title": title.strip() if title else "",
            "syllabus_raw": syllabus_raw.strip() if syllabus_raw else "",
            "department_raw": str(department_raw).strip() if department_raw else "",
            "url": url.strip() if url else "",
            "crawled_at": datetime.now(timezone.utc).isoformat(),
            "raw_meta": raw_meta or {}
        }

    def run(self, targets: list, limit_per_target: int = 20, max_total: int = None):
        self.logger.info(f"Starting raw crawler for source: {self.source_name}")
        total_courses = []
        for target in targets:
            if max_total and len(total_courses) >= max_total:
                self.logger.info(f"Reached max total course count of {max_total} for {self.source_name}.")
                break
            needed = (max_total - len(total_courses)) if max_total else limit_per_target
            fetch_limit = min(limit_per_target, needed) if max_total else limit_per_target
            self.logger.info(f"Fetching '{target}' from {self.source_name} (limit: {fetch_limit})...")
            try:
                courses = self.crawl(target, limit=fetch_limit)
                self.logger.info(f"Retrieved {len(courses)} raw courses for target '{target}'")
                total_courses.extend(courses)
            except Exception as e:
                self.logger.error(f"Error crawling '{target}' on {self.source_name}: {e}", exc_info=True)
            if max_total and len(total_courses) >= max_total:
                self.logger.info(f"Reached max total course count of {max_total} for {self.source_name}.")
                break
            time.sleep(1.5)

        if max_total:
            total_courses = total_courses[:max_total]

        if total_courses:
            saved_count = self.db.upsert_raw(total_courses)
            self.logger.info(f"Saved/Upserted {saved_count} raw course records into database for source '{self.source_name}'.")
        return total_courses
