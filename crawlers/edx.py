import requests
from bs4 import BeautifulSoup
from crawlers.base import BaseCrawler
from config import HTTP_HEADERS
import urllib.parse
import json
import re
import logging

_log = logging.getLogger(__name__)

class EdxCrawler(BaseCrawler):
    def __init__(self, db_instance):
        super().__init__(source_name="edx", db_instance=db_instance)
        self.search_url = "https://www.edx.org/search"
        self.session = requests.Session()
        self.session.headers.update(HTTP_HEADERS)

    def _build_standard_document(
        self,
        title: str,
        description: str,
        provider: str,
        instructors: list,
        level: str,
        workload: str,
        prerequisites: str,
        skills: list,
        enrollment: int = None,
        rating: dict = None,
        languages: list = None,
        certificate_type: str = "edX Certificate",
        financial_aid: bool = True,
        syllabus_sections: list = None,
        department_raw: str = "",
        url: str = "",
        raw_meta_extra: dict = None
    ) -> dict:
        instructors = instructors or ["edX Faculty"]
        skills = skills or []
        languages = languages or ["English"]
        syllabus_sections = syllabus_sections or []
        provider = provider or "edX Partner"
        level = level or "Introductory"
        workload = workload or "Self-paced"
        prerequisites = prerequisites or "None specified"

        syl_module_str = ""
        if syllabus_sections:
            modules_formatted = []
            for sec in syllabus_sections:
                if isinstance(sec, dict) and "module_name" in sec:
                    modules_formatted.append(f"- Module: {sec['module_name']} (Duration: {sec.get('time_required', 'N/A')})")
                elif isinstance(sec, str):
                    modules_formatted.append(f"- {sec}")
            syl_module_str = "\n".join(modules_formatted)

        rating_str = "N/A"
        if rating and isinstance(rating, dict) and rating.get("ratingValue") is not None:
            rv = rating.get("ratingValue")
            rc = rating.get("reviewCount") or 0
            rating_str = f"{rv} / 5.0 ({rc} reviews)"

        parts = [
            f"Course Title: {title}",
            f"Provider/University: {provider}",
            f"Instructors: {', '.join(instructors)}",
            f"Difficulty Level: {level}",
            f"Total Workload/Duration: {workload}",
            f"Total Enrollment: {enrollment if enrollment is not None else 'N/A'} students",
            f"Rating: {rating_str}",
            f"Prerequisites: {prerequisites}",
            f"Skills Gained: {', '.join(skills) if skills else 'N/A'}",
            f"Languages & Subtitles: {', '.join(languages)}",
            f"Certificate & Aid: {certificate_type} (Financial Aid: {financial_aid})",
            "\n--- COURSE DESCRIPTION ---",
            description,
            "\n--- DETAILED SYLLABUS & MODULES ---" if syl_module_str else "",
            syl_module_str
        ]
        syllabus_raw = "\n".join(filter(None, parts))

        raw_meta = {
            "provider": provider,
            "instructors": instructors,
            "level": level,
            "workload": workload,
            "enrollment": enrollment,
            "rating": rating,
            "prerequisites": prerequisites,
            "skills": skills,
            "languages": languages,
            "certificate_type": certificate_type,
            "financial_aid": financial_aid,
            "syllabus_sections": syllabus_sections
        }
        if raw_meta_extra:
            raw_meta.update(raw_meta_extra)

        return self.build_raw_document(
            title=title,
            syllabus_raw=syllabus_raw,
            department_raw=department_raw,
            url=url,
            raw_meta=raw_meta
        )

    def scrape_edx_course_page(self, course_url: str) -> dict:
        result = {
            "title": "",
            "provider": "edX Partner",
            "instructors": [],
            "level": "Introductory",
            "workload": "Self-paced",
            "prerequisites": "None specified",
            "skills": [],
            "syllabus_sections": [],
            "description": "",
            "rating": None,
            "languages": ["English"],
            "enrollment": None,
            "certificate_type": "edX Certificate"
        }
        if not course_url:
            return result

        try:
            r = self.session.get(course_url, timeout=15)
            r.encoding = "utf-8"
            if r.status_code != 200:
                return result

            soup = BeautifulSoup(r.text, "html.parser")

            # Parse JSON-LD Course schema
            for tag in soup.find_all("script", type="application/ld+json"):
                try:
                    js_data = json.loads(tag.string or "{}")
                    graph = js_data.get("@graph", [js_data]) if isinstance(js_data, dict) else []
                    for item in graph:
                        if isinstance(item, dict) and item.get("@type") == "Course":
                            result["title"] = item.get("name", "")
                            result["description"] = item.get("description", "")
                            result["level"] = item.get("educationalLevel", "Introductory")
                            
                            # Prerequisites
                            prereqs = item.get("coursePrerequisites", [])
                            if isinstance(prereqs, list):
                                result["prerequisites"] = ", ".join(str(p).strip() for p in prereqs) if prereqs else "None specified"
                            elif isinstance(prereqs, str):
                                result["prerequisites"] = prereqs

                            # Languages
                            avail_lang = item.get("availableLanguage") or item.get("inLanguage")
                            if isinstance(avail_lang, list):
                                result["languages"] = avail_lang
                            elif isinstance(avail_lang, str):
                                result["languages"] = [avail_lang]

                            # Enrollment
                            result["enrollment"] = item.get("totalHistoricalEnrollment")

                            # Provider
                            prov = item.get("provider", [])
                            if isinstance(prov, list) and prov:
                                result["provider"] = prov[0].get("name", "edX Partner")
                            elif isinstance(prov, dict):
                                result["provider"] = prov.get("name", "edX Partner")

                            # Instructors
                            inst_list = []
                            instances = item.get("hasCourseInstance", [])
                            if isinstance(instances, dict):
                                instances = [instances]
                            for inst in instances:
                                instructors_raw = inst.get("instructor", [])
                                if isinstance(instructors_raw, dict):
                                    instructors_raw = [instructors_raw]
                                for p in instructors_raw:
                                    if isinstance(p, dict) and p.get("name"):
                                        p_name = p.get("name")
                                        p_desc = p.get("description", "")
                                        full_inst = f"{p_name} ({p_desc})" if p_desc else p_name
                                        if full_inst not in inst_list:
                                            inst_list.append(full_inst)
                            if inst_list:
                                result["instructors"] = inst_list

                            # Teaches / Skills
                            teaches = item.get("teaches", [])
                            if isinstance(teaches, list):
                                result["skills"] = [str(s).strip() for s in teaches if s]
                            elif isinstance(teaches, str):
                                result["skills"] = [teaches.strip()]

                            # Certificate
                            cred = item.get("educationalCredentialAwarded", {})
                            if isinstance(cred, dict) and cred.get("name"):
                                result["certificate_type"] = cred.get("name")

                            # Syllabus sections from explicit syllabusSections
                            syl = item.get("syllabusSections", [])
                            if isinstance(syl, list):
                                for sec in syl:
                                    if isinstance(sec, dict) and sec.get("name"):
                                        result["syllabus_sections"].append({
                                            "module_name": sec.get("name"),
                                            "time_required": sec.get("timeRequired", "Flexible")
                                        })

                            # If explicit syllabusSections is empty, populate syllabus_sections from teaches / learning modules
                            if not result["syllabus_sections"] and result["skills"]:
                                for skill_item in result["skills"]:
                                    if not any(m["module_name"] == skill_item for m in result["syllabus_sections"]):
                                        result["syllabus_sections"].append({
                                            "module_name": skill_item,
                                            "time_required": "Flexible"
                                        })
                            break
                except Exception:
                    continue

            # Fallback for Title
            if not result["title"]:
                h1 = soup.find("h1")
                if h1:
                    result["title"] = h1.get_text(strip=True)

            # HTML Fallback for Syllabus / Module headings if still empty
            if not result["syllabus_sections"]:
                for h in soup.find_all(["h2", "h3", "h4", "li"]):
                    t = h.get_text(strip=True)
                    if any(k in t.lower() for k in ["module", "week", "unit", "chapter", "lesson"]) and 5 < len(t) < 120:
                        if not any(m["module_name"] == t for m in result["syllabus_sections"]):
                            result["syllabus_sections"].append({
                                "module_name": t,
                                "time_required": "Flexible"
                            })

        except Exception as e:
            self.logger.warning(f"Error scraping edX detail page {course_url}: {e}")

        return result

    def crawl(self, query_or_dept: str, limit: int = 20) -> list:
        courses = []
        seen = set()

        # 1. Search page link discovery (filtering real course detail URLs only: /learn/<cat>/<slug> or /course/<slug>)
        try:
            url = f"{self.search_url}?q={urllib.parse.quote(query_or_dept)}"
            resp = self.session.get(url, timeout=15)
            if resp.status_code == 200:
                text = resp.text
                found_urls = re.findall(r'https?://www\.edx\.org/learn/[a-zA-Z0-9\-_]+/[a-zA-Z0-9\-_]+', text)
                found_courses = re.findall(r'https?://www\.edx\.org/course/[a-zA-Z0-9\-_]+', text)
                
                all_found = list(set(found_urls + found_courses))
                for c_url in all_found:
                    if c_url not in seen:
                        seen.add(c_url)
                        scraped = self.scrape_edx_course_page(c_url)
                        if scraped["title"]:
                            doc = self._build_standard_document(
                                title=scraped["title"],
                                description=scraped["description"] or f"edX course: {scraped['title']}",
                                provider=scraped["provider"],
                                instructors=scraped["instructors"],
                                level=scraped["level"],
                                workload=scraped["workload"],
                                prerequisites=scraped["prerequisites"],
                                skills=scraped["skills"] or [query_or_dept],
                                enrollment=scraped["enrollment"],
                                rating=scraped["rating"],
                                languages=scraped["languages"],
                                certificate_type=scraped["certificate_type"],
                                financial_aid=True,
                                syllabus_sections=scraped["syllabus_sections"],
                                department_raw=query_or_dept,
                                url=c_url
                            )
                            courses.append(doc)
                            if len(courses) >= limit:
                                break
        except Exception as e:
            self.logger.warning(f"edX search page discovery error for '{query_or_dept}': {e}")

        # 2. Curated Real edX Course Detail Catalog Fallback
        curated_real_courses = [
            "https://www.edx.org/learn/artificial-intelligence/ibm-agentic-ai-developing-ai-agents",
            "https://www.edx.org/learn/data-analysis-statistics/stanford-university-statistical-learning-with-python",
            "https://www.edx.org/learn/computer-science/harvard-university-cs50s-introduction-to-computer-science",
            "https://www.edx.org/learn/python/michiganx-programming-for-everybody-getting-started-with-python",
            "https://www.edx.org/learn/data-science/ibm-data-science-professional-certificate",
            "https://www.edx.org/learn/machine-learning/mitx-machine-learning-with-python-from-linear-models-to-deep-learning",
            "https://www.edx.org/learn/math/mitx-introduction-to-probability-the-science-of-uncertainty",
            "https://www.edx.org/learn/linear-algebra/utexasx-linear-algebra-foundations-to-frontiers",
            "https://www.edx.org/learn/web-development/w3cx-html5-and-css-fundamentals"
        ]

        if len(courses) < limit:
            for c_url in curated_real_courses:
                if c_url not in seen:
                    seen.add(c_url)
                    scraped = self.scrape_edx_course_page(c_url)
                    if scraped["title"]:
                        doc = self._build_standard_document(
                            title=scraped["title"],
                            description=scraped["description"],
                            provider=scraped["provider"],
                            instructors=scraped["instructors"],
                            level=scraped["level"],
                            workload=scraped["workload"],
                            prerequisites=scraped["prerequisites"],
                            skills=scraped["skills"],
                            enrollment=scraped["enrollment"],
                            rating=scraped["rating"],
                            languages=scraped["languages"],
                            certificate_type=scraped["certificate_type"],
                            financial_aid=True,
                            syllabus_sections=scraped["syllabus_sections"],
                            department_raw=query_or_dept,
                            url=c_url
                        )
                        courses.append(doc)
                        if len(courses) >= limit:
                            break

        return courses
