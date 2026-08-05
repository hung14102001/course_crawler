import json
import re
import requests
from bs4 import BeautifulSoup
from crawlers.base import BaseCrawler
from config import HTTP_HEADERS
import logging

_log = logging.getLogger(__name__)


class HarvardCrawler(BaseCrawler):
    def __init__(self, db_instance):
        super().__init__(source_name="harvard", db_instance=db_instance)
        self.base_url = "https://pll.harvard.edu"
        self.session = requests.Session()
        self.session.headers.update(HTTP_HEADERS)

    def subject_course_urls(self, subject_slug: str, limit: int) -> list:
        urls = []
        page = 0
        while len(urls) < limit:
            try:
                r = self.session.get(f"{self.base_url}/subject/{subject_slug}", params={"page": page}, timeout=15)
            except Exception as e:
                self.logger.warning(f"Harvard subject '{subject_slug}' page {page} error: {e}")
                break
            if r.status_code != 200:
                break
            m = re.search(r'application/ld\+json">(\{.*?"ItemList".*?\})</script>', r.text, re.S)
            if not m:
                break
            try:
                data = json.loads(m.group(1))
                items = data["@graph"][0]["itemListElement"]
            except Exception:
                break
            if not items:
                break
            new_urls = [it["url"] for it in items if it.get("url")]
            if not new_urls or all(u in urls for u in new_urls):
                break
            urls.extend(u for u in new_urls if u not in urls)
            page += 1
        return urls[:limit]

    def parse_course(self, url: str, subject: str) -> dict:
        r = self.session.get(url, timeout=15)
        r.encoding = "utf-8"
        if r.status_code != 200:
            return None
        soup = BeautifulSoup(r.text, "html.parser")

        ld = {}
        for tag in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(tag.string or "{}")
            except Exception:
                continue
            if isinstance(data, dict) and data.get("@type") == "Course":
                ld = data
                break
        if not ld:
            return None

        title = ld.get("name", "")
        description = ld.get("description", "")
        provider = (ld.get("provider") or {}).get("name", "Harvard Online")
        offer = ld.get("offers") or {}
        price = offer.get("price")

        outcomes = []
        learn_h = soup.find(lambda t: t.name in ["h2", "h3"] and "what you'll learn" in t.get_text(strip=True).lower())
        if learn_h:
            container = learn_h.find_parent()
            for li in (container.find_all("li") if container else []):
                txt = li.get_text(strip=True)
                if txt:
                    outcomes.append(txt)

        syllabus_raw = "\n".join(filter(None, [
            f"Course Title: {title}",
            f"Provider/University: {provider}",
            f"Price: {price if price is not None else 'N/A'} {offer.get('priceCurrency', '')}",
            "\n--- COURSE DESCRIPTION ---",
            description,
            "\n--- LEARNING OUTCOMES ---" if outcomes else "",
            "\n".join(f"- {o}" for o in outcomes),
        ]))

        raw_meta = {
            "provider": provider,
            "level": "Introductory",
            "workload": (ld.get("hasCourseInstance") or {}).get("courseSchedule", {}).get("duration", "Self-paced"),
            "prerequisites": "None specified",
            "skills": outcomes,
            "syllabus_sections": [{"module_name": o} for o in outcomes],
            "certificate_type": "Certificate of Completion",
            "financial_aid": False,
            "description": description,
            "price": price,
        }

        return self.build_raw_document(
            title=title,
            syllabus_raw=syllabus_raw,
            department_raw=subject,
            url=url,
            raw_meta=raw_meta,
        )

    def crawl(self, query_or_dept: str, limit: int = 30) -> list:
        courses = []
        urls = self.subject_course_urls(query_or_dept, limit)

        for url in urls:
            try:
                doc = self.parse_course(url, query_or_dept)
            except Exception as e:
                self.logger.warning(f"Harvard course {url} failed: {e}")
                continue
            if doc:
                courses.append(doc)

        return courses
