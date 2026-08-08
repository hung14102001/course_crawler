from abc import ABC, abstractmethod
from datetime import datetime, timezone
import logging
import time

from text_preprocessor import TextPreprocessor

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

class BaseCrawler(ABC):
    # Seconds to wait between targets. Raise it per crawler for hosts that start
    # degrading under sustained crawling (see CourseraCrawler).
    target_delay = 1.5

    def __init__(self, source_name: str, db_instance):
        self.source_name = source_name
        self.db = db_instance
        self.logger = logging.getLogger(self.__class__.__name__)
        self._preprocessor = TextPreprocessor()

    @abstractmethod
    def crawl(self, query_or_dept: str, limit: int = 50) -> list:
        """Crawl courses for a specific query or department"""
        pass

    def build_raw_document(self, title: str, syllabus_raw: str, department_raw: str, url: str, raw_meta: dict = None) -> dict:
        return {
            "source": self.source_name,
            "title": self._preprocessor.sanitize_text(title),
            "syllabus_raw": self._preprocessor.sanitize_text(syllabus_raw),
            "department_raw": str(department_raw).strip() if department_raw else "",
            "url": url.strip() if url else "",
            "crawled_at": datetime.now(timezone.utc).isoformat(),
            "raw_meta": raw_meta or {}
        }

    def run(self, targets: list, limit_per_target: int = 20):
        self.logger.info(f"Starting raw crawler for source: {self.source_name}")
        total_courses = []
        for target in targets:
            self.logger.info(f"Fetching '{target}' from {self.source_name}...")
            try:
                courses = self.crawl(target, limit=limit_per_target)
                self.logger.info(f"Retrieved {len(courses)} raw courses for target '{target}'")
                total_courses.extend(courses)
            except Exception as e:
                self.logger.error(f"Error crawling '{target}' on {self.source_name}: {e}", exc_info=True)
            time.sleep(self.target_delay)

        if total_courses:
            saved_count = self.db.upsert_raw(total_courses)
            self.logger.info(f"Saved/Upserted {saved_count} raw course records into database for source '{self.source_name}'.")
        return total_courses
