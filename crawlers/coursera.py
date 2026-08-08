import requests
import json
import re
import html
from bs4 import BeautifulSoup
from crawlers.base import BaseCrawler
from config import HTTP_HEADERS
import urllib.parse
import time

_COURSE_HREF = re.compile(r"^/(learn|specializations|professional-certificates)/[^/?#]+$")
# Coursera's search results are embedded as escaped JSON inside the page (React props),
# not as real <a href> tags - e.g. `&quot;href&quot;:&quot;/learn/foo&quot;`.
_JSONLD_HREF = re.compile(r'&quot;href&quot;:&quot;(/[^&]+?)&quot;')

class CourseraCrawler(BaseCrawler):
    # Coursera stops honouring the query and serves only its promoted carousel
    # after roughly 20-30 searches at the default pace, so this one crawls slower.
    target_delay = 6.0

    def __init__(self, db_instance):
        super().__init__(source_name="coursera", db_instance=db_instance)
        self.base_url = "https://www.coursera.org"
        self.session = requests.Session()
        self.session.headers.update(HTTP_HEADERS)
        self._promoted = None  # URLs Coursera shows regardless of query - see _promoted_urls()

    def _promoted_urls(self) -> set:
        """URL set Coursera returns for a query that matches nothing.

        Under rate limiting Coursera stops honouring the query and serves the same
        promoted carousel for everything. Those are real course URLs, so nothing
        downstream can tell them apart from results - the crawler would silently
        store one source's ad block as if it were 40 queries' worth of courses.
        Probing once with a nonsense query calibrates what to ignore.
        """
        if self._promoted is None:
            self._promoted = set(self._search_page_urls("zzqqxx no such subject zz", limit=30))
            if self._promoted:
                self.logger.info(f"Coursera: ignoring {len(self._promoted)} query-independent promoted URLs.")
        return self._promoted

    def _search_page_urls(self, query: str, limit: int, max_pages: int = 3) -> list:
        """Course URLs on the search pages for `query`, promoted ones included."""
        urls = []
        for page in range(1, max_pages + 1):
            try:
                resp = self.session.get(f"{self.base_url}/search", params={"query": query, "page": page}, timeout=15)
                resp.encoding = "utf-8"
                if resp.status_code != 200:
                    continue

                # Primary: real <a href> tags. Coursera serves these as absolute
                # URLs (https://www.coursera.org/learn/...) - match on the path only.
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.select("a[href]"):
                    href = urllib.parse.urlparse(a["href"]).path.split("?")[0]
                    if _COURSE_HREF.match(href):
                        full_url = self.base_url + href
                        if full_url not in urls:
                            urls.append(full_url)

                # Fallback: search results embedded as escaped JSON (React props), no <a> tag.
                for raw_href in _JSONLD_HREF.findall(resp.text):
                    href = html.unescape(raw_href).split("?")[0]
                    if _COURSE_HREF.match(href):
                        full_url = self.base_url + href
                        if full_url not in urls:
                            urls.append(full_url)

                if len(urls) >= limit:
                    break
                time.sleep(0.5)
            except Exception as e:
                self.logger.warning(f"Coursera search query '{query}' page {page} error: {e}")
        return urls[:limit]

    def search_course_urls(self, query: str, limit: int = 20, max_pages: int = 3, retries: int = 2) -> list:
        # coursera.org/search serves query-specific results inconsistently - same request,
        # sometimes a generic nav-only page, sometimes only the promoted carousel. Retrying
        # the whole query a couple times is the only reliable way to get real results.
        # max_pages/retries kept low - bursting requests is what gets the session throttled.
        promoted = self._promoted_urls()
        for attempt in range(1, retries + 1):
            # Ask for extra so the promoted block doesn't eat the whole quota.
            urls = [u for u in self._search_page_urls(query, limit + len(promoted), max_pages)
                    if u not in promoted]
            if urls:
                return urls[:limit]
            self.logger.warning(f"Coursera search '{query}' attempt {attempt}/{retries} returned only promoted/no results, retrying...")
            time.sleep(2.0)
        # Everything this query returned was the query-independent promoted set: Coursera
        # is not honouring the query. Returning [] beats storing an ad block as courses.
        self.logger.warning(f"Coursera search '{query}': no query-specific results (likely rate-limited), skipping.")
        return []

    def parse_course_page(self, course_url: str) -> dict:
        result = {
            "title": "",
            "description": "",
            "provider": "",
            "instructors": [],
            "level": "",
            "workload": "",
            "prerequisites": "",
            "skills": [],
            "enrollment": None,
            "rating": None,
            "languages": [],
            "certificate_type": "",
            "financial_aid": False,
            "syllabus_sections": [],
            "syllabus_raw": "",
            "raw_meta": {}
        }
        try:
            resp = self.session.get(course_url, timeout=15)
            resp.encoding = "utf-8"
            if resp.status_code != 200:
                return result

            soup = BeautifulSoup(resp.text, "html.parser")
            raw_meta = {}

            # Parse JSON-LD schema (@type=Course)
            for tag in soup.find_all("script", type="application/ld+json"):
                try:
                    js_data = json.loads(tag.string or "{}")
                    if js_data.get("@type") == "Course":
                        raw_meta["json_ld"] = js_data
                        result["title"] = js_data.get("name", "")
                        result["description"] = self._preprocessor.sanitize_text(js_data.get("description", ""))
                        result["level"] = js_data.get("educationalLevel", "")
                        result["prerequisites"] = js_data.get("coursePrerequisites", "")
                        result["enrollment"] = js_data.get("totalHistoricalEnrollment")
                        result["languages"] = js_data.get("availableLanguage", [])
                        result["financial_aid"] = bool(js_data.get("financialAidEligible"))

                        # Certificate info
                        cred = js_data.get("educationalCredentialAwarded")
                        if isinstance(cred, dict):
                            result["certificate_type"] = cred.get("name", "Certificate")
                        elif isinstance(cred, str):
                            result["certificate_type"] = cred

                        # Provider / University
                        provider_obj = js_data.get("provider", {})
                        if isinstance(provider_obj, dict):
                            result["provider"] = provider_obj.get("name", "")
                        elif isinstance(provider_obj, list) and provider_obj:
                            result["provider"] = provider_obj[0].get("name", "")

                        # Teaches / Skills
                        teaches = js_data.get("teaches")
                        if isinstance(teaches, list):
                            result["skills"] = teaches
                        elif isinstance(teaches, str):
                            result["skills"] = [teaches]

                        # Rating
                        agg_rating = js_data.get("aggregateRating", {})
                        if isinstance(agg_rating, dict):
                            result["rating"] = {
                                "ratingValue": agg_rating.get("ratingValue"),
                                "reviewCount": agg_rating.get("reviewCount")
                            }

                        # Syllabus Sections
                        syl_sections = js_data.get("syllabusSections", [])
                        if isinstance(syl_sections, list):
                            for sec in syl_sections:
                                if isinstance(sec, dict):
                                    result["syllabus_sections"].append({
                                        "module_name": sec.get("name"),
                                        "time_required": sec.get("timeRequired")
                                    })

                        # Course Instance -> Instructors & Workload
                        instances = js_data.get("hasCourseInstance", [])
                        if isinstance(instances, dict):
                            instances = [instances]
                        for inst in instances:
                            if isinstance(inst, dict):
                                result["workload"] = inst.get("courseWorkload", "")
                                inst_info = inst.get("instructor", [])
                                if isinstance(inst_info, dict):
                                    inst_info = [inst_info]
                                for p in inst_info:
                                    if isinstance(p, dict) and p.get("name"):
                                        p_name = p.get("name")
                                        p_desc = p.get("description", "")
                                        full_inst = f"{p_name} ({p_desc})" if p_desc else p_name
                                        if full_inst not in result["instructors"]:
                                            result["instructors"].append(full_inst)
                        break
                except Exception:
                    continue

            # /specializations/ and /professional-certificates/ pages carry no
            # @type=Course JSON-LD, so their description has to come from the meta tag.
            if not result["description"]:
                meta_desc = soup.find("meta", attrs={"name": "description"})
                if meta_desc and meta_desc.get("content"):
                    result["description"] = self._preprocessor.sanitize_text(meta_desc["content"])

            # Fallback for HTML element titles & modules
            if not result["title"]:
                h1 = soup.find("h1")
                result["title"] = h1.get_text(strip=True) if h1 else course_url.strip("/").split("/")[-1].replace("-", " ").title()

            cml_viewers = soup.select("[data-testid=cml-viewer]")
            cml_texts = [v.get_text(separator="\n", strip=True) for v in cml_viewers]

            # Build comprehensive syllabus_raw text
            syl_module_str = ""
            if result["syllabus_sections"]:
                syl_module_str = "\n".join(f"- Module: {sec['module_name']} (Duration: {sec.get('time_required', 'N/A')})" for sec in result["syllabus_sections"])
            elif cml_texts:
                syl_module_str = "\n".join(cml_texts)

            parts = [
                f"Course Title: {result['title']}",
                f"Provider/University: {result['provider'] or 'Coursera Partner'}",
                f"Instructors: {', '.join(result['instructors']) if result['instructors'] else 'Coursera Faculty'}",
                f"Difficulty Level: {result['level'] or 'All Levels'}",
                f"Total Workload/Duration: {result['workload'] or 'Flexible'}",
                f"Total Enrollment: {result['enrollment'] or 'N/A'} students",
                f"Rating: {result['rating']['ratingValue'] if result['rating'] else 'N/A'} / 5.0 ({result['rating']['reviewCount'] if result['rating'] else 0} reviews)",
                f"Prerequisites: {result['prerequisites'] or 'None specified'}",
                f"Skills Gained: {', '.join(result['skills']) if result['skills'] else 'N/A'}",
                f"Languages & Subtitles: {', '.join(result['languages']) if result['languages'] else 'English'}",
                f"Certificate & Aid: {result['certificate_type']} (Financial Aid: {result['financial_aid']})",
                "\n--- COURSE DESCRIPTION ---",
                result["description"],
                "\n--- DETAILED SYLLABUS & MODULES ---" if syl_module_str else "",
                syl_module_str
            ]
            result["syllabus_raw"] = "\n".join(filter(None, parts))

            raw_meta.update({
                # Without this, Silver falls back to syllabus_raw for the description -
                # which is a boilerplate header identical across every Coursera course.
                "description": result["description"],
                "provider": result["provider"],
                "instructors": result["instructors"],
                "level": result["level"],
                "workload": result["workload"],
                "enrollment": result["enrollment"],
                "rating": result["rating"],
                "prerequisites": result["prerequisites"],
                "skills": result["skills"],
                "languages": result["languages"],
                "certificate_type": result["certificate_type"],
                "financial_aid": result["financial_aid"],
                "syllabus_sections": result["syllabus_sections"]
            })
            result["raw_meta"] = raw_meta

        except Exception as e:
            self.logger.warning(f"Error parsing Coursera page {course_url}: {e}")

        return result

    def crawl(self, query_or_dept: str, limit: int = 20) -> list:
        courses = []
        urls = self.search_course_urls(query_or_dept, limit=limit)

        for url in urls:
            parsed = self.parse_course_page(url)
            title = parsed["title"] or url.strip("/").split("/")[-1].replace("-", " ").title()

            courses.append(self.build_raw_document(
                title=title,
                syllabus_raw=parsed["syllabus_raw"],
                department_raw=query_or_dept,
                url=url,
                raw_meta=parsed["raw_meta"]
            ))

        return courses
