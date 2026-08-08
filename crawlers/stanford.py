import logging
from explorecourses import CourseConnection
from crawlers.base import BaseCrawler

_log = logging.getLogger(__name__)

DEFAULT_YEAR = "2025-2026"


class StanfordCrawler(BaseCrawler):
    def __init__(self, db_instance):
        super().__init__(source_name="stanford", db_instance=db_instance)
        self.conn = CourseConnection()

    def _build_standard_document(self, c, year: str) -> dict:
        objectives = [o.description.strip() for o in (c.objectives or []) if getattr(o, "description", None)]
        gers = [g.strip() for g in (c.gers or []) if g and g.strip()]
        tags = [t.name.strip() for t in (c.tags or []) if getattr(t, "name", None)]

        parts = [
            f"Course Title: {c.subject} {c.code}: {c.title}",
            f"Provider/University: Stanford University",
            f"Academic Career: {c.academic_career}",
            f"Units: {c.units_min}-{c.units_max}",
            f"Grading Basis: {c.grading_basis}",
            "\n--- COURSE DESCRIPTION ---",
            c.description or "",
        ]
        if objectives:
            parts.append("\n--- LEARNING OBJECTIVES ---")
            parts.append("\n".join(f"- {o}" for o in objectives))
        syllabus_raw = "\n".join(filter(None, parts))

        raw_meta = {
            "provider": "Stanford University",
            "term": year,
            "year": int(year.split("-")[0]) if year and year[:4].isdigit() else None,
            "level": c.academic_career or "Introductory",
            "workload": f"{c.units_min}-{c.units_max} units",
            "prerequisites": "See Stanford Bulletin",
            "skills": tags + gers,
            "syllabus_sections": [{"module_name": o} for o in objectives],
            "certificate_type": "Academic Credit / Course Statement",
            "financial_aid": False,
            "description": c.description or "",
            "objectives": objectives,
            "gers": gers,
            "tags": tags,
        }

        url = f"https://explorecourses.stanford.edu/search?q={c.subject}+{c.code}"
        return self.build_raw_document(
            title=f"{c.subject} {c.code}: {c.title}",
            syllabus_raw=syllabus_raw,
            department_raw=c.subject,
            url=url,
            raw_meta=raw_meta,
        )

    def crawl(self, query_or_dept: str, limit: int = 60) -> list:
        courses = []
        try:
            fetched = self.conn.get_courses_by_department(query_or_dept, year=DEFAULT_YEAR)
        except Exception as e:
            self.logger.warning(f"Stanford explorecourses error for dept '{query_or_dept}': {e}")
            return courses

        fetched = [c for c in fetched if (c.description or "").strip()][:limit]
        for c in fetched:
            courses.append(self._build_standard_document(c, DEFAULT_YEAR))

        return courses
