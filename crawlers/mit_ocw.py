import re
import requests
from bs4 import BeautifulSoup
from crawlers.base import BaseCrawler
from config import HTTP_HEADERS
import logging

_log = logging.getLogger(__name__)

# OCW publishes each offering of a course separately and the term lives only in the
# URL slug (.../2-086-numerical-computation-for-mechanical-engineers-spring-2013/).
# Without it, three offerings of 2.086 look like three distinct courses.
_TERM_IN_URL = re.compile(r"-(spring|summer|fall|winter|january-iap)-(\d{4})/?$", re.I)


def parse_term_from_url(url: str) -> tuple:
    """('Spring 2013', 2013) from an OCW course URL, or ('', None)."""
    m = _TERM_IN_URL.search(url or "")
    if not m:
        return "", None
    season = m.group(1).replace("-", " ").title()
    return f"{season} {m.group(2)}", int(m.group(2))


class MITOCWCrawler(BaseCrawler):
    def __init__(self, db_instance):
        super().__init__(source_name="mit", db_instance=db_instance)
        self.api_url = "https://api.learn.mit.edu/api/v1/learning_resources_search/"
        self.session = requests.Session()
        self.session.headers.update(HTTP_HEADERS)

    def search_api(self, query: str, limit: int = 40) -> list:
        results = []
        offset = 0
        while len(results) < limit:
            params = {
                "q": query,
                "platform": "ocw",
                "resource_type": "course",
                "limit": min(100, limit - len(results)),
                "offset": offset,
            }
            try:
                resp = self.session.get(self.api_url, params=params, timeout=15, headers={"Accept": "application/json"})
                if resp.status_code != 200:
                    break
                data = resp.json()
                items = data.get("results", [])
                if not items:
                    break
                results.extend(items)
                offset += len(items)
                if not data.get("next"):
                    break
            except Exception as e:
                self.logger.warning(f"MIT API search error for query '{query}': {e}")
                break
        return results[:limit]

    def fetch_syllabus_text(self, course_url: str) -> str:
        for url in (course_url.rstrip("/") + "/pages/syllabus/", course_url):
            try:
                r = self.session.get(url, timeout=15, allow_redirects=True)
            except Exception:
                continue
            if r.status_code != 200:
                continue
            r.encoding = "utf-8"
            soup = BeautifulSoup(r.text, "html.parser")
            for tag in soup(["script", "style", "nav", "header", "footer"]):
                tag.decompose()
            text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
            if len(text) > 200:
                return text
        return ""

    def crawl(self, query_or_dept: str, limit: int = 40) -> list:
        courses = []
        api_results = self.search_api(query_or_dept, limit=limit)

        for item in api_results:
            title = item.get("title", "")
            url = item.get("url", "")
            if not url or not title:
                continue

            syllabus_text = self.fetch_syllabus_text(url)
            api_desc = item.get("full_description") or item.get("description") or ""
            desc_clean = BeautifulSoup(api_desc, "html.parser").get_text(" ", strip=True)

            depts = item.get("departments") or []
            topics = [t.get("name") for t in (item.get("topics") or []) if t.get("name")]
            numbers = (item.get("course") or {}).get("course_numbers") or []
            codes = [n.get("value") for n in numbers if n.get("value")]
            lectures = [c.get("title", "").strip() for c in (item.get("children") or []) if (c.get("title") or "").strip()]
            runs = item.get("runs") or []
            level = [x.get("name") for x in ((runs[0].get("level") or []) if runs else [])]

            syllabus_raw = "\n".join(filter(None, [
                f"Course Title: {title}",
                f"Provider/University: MIT OpenCourseWare",
                f"Department(s): {', '.join(d.get('name', '') for d in depts)}",
                f"Difficulty Level: {', '.join(level) or 'Undergraduate/Graduate'}",
                "\n--- COURSE DESCRIPTION ---",
                desc_clean,
                "\n--- SYLLABUS ---" if syllabus_text else "",
                syllabus_text,
            ]))

            term, year = parse_term_from_url(url)

            raw_meta = {
                "provider": "MIT OpenCourseWare",
                "term": term,
                "year": year,
                "level": ", ".join(level) or "Undergraduate/Graduate",
                "workload": "Self-paced / Semester length",
                "prerequisites": "See course syllabus",
                "skills": topics,
                "syllabus_sections": [{"module_name": t} for t in lectures],
                "certificate_type": "Free Course / Open Access (No Certificate)",
                "financial_aid": True,
                "codes": codes,
                "departments": [d.get("name") for d in depts],
                "description": desc_clean,
            }

            courses.append(self.build_raw_document(
                title=title,
                syllabus_raw=syllabus_raw,
                department_raw=query_or_dept,
                url=url,
                raw_meta=raw_meta,
            ))

        return courses
