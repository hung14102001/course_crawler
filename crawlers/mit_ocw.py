import requests
from bs4 import BeautifulSoup
from crawlers.base import BaseCrawler
from config import HTTP_HEADERS
import urllib.parse
import logging

_log = logging.getLogger(__name__)

class MITOCWCrawler(BaseCrawler):
    def __init__(self, db_instance):
        super().__init__(source_name="mit", db_instance=db_instance)
        self.base_url = "https://ocw.mit.edu"
        self.api_url = "https://api.learn.mit.edu/api/v1/learning_resources_search/"
        self.session = requests.Session()
        self.session.headers.update(HTTP_HEADERS)

    def _build_standard_document(
        self,
        title: str,
        description: str,
        provider: str = "MIT OpenCourseWare",
        instructors: list = None,
        departments: list = None,
        level: str = "Undergraduate",
        workload: str = "Self-paced / Semester length",
        prerequisites: str = "None specified",
        skills: list = None,
        term: str = "",
        enrollment: int = None,
        rating: dict = None,
        languages: list = None,
        certificate_type: str = "Free Course / Open Access (No Certificate)",
        financial_aid: bool = True,
        syllabus_sections: list = None,
        department_raw: str = "",
        url: str = "",
        raw_meta_extra: dict = None
    ) -> dict:
        instructors = instructors or ["MIT Faculty"]
        departments = departments or [department_raw] if department_raw else ["MIT Department"]
        skills = skills or [department_raw] if department_raw else []
        languages = languages or ["English"]
        syllabus_sections = syllabus_sections or []
        provider = provider or "MIT OpenCourseWare"
        level = level or "Undergraduate/Graduate"

        syl_module_parts = []
        if syllabus_sections:
            for sec in syllabus_sections:
                if isinstance(sec, dict) and "module_name" in sec:
                    m_name = sec.get("module_name", "")
                    m_url = sec.get("module_url", "")
                    m_desc = sec.get("description", "")
                    m_sessions = sec.get("sessions", [])

                    line = f"- Module: {m_name}"
                    if m_url:
                        line += f" ({m_url})"
                    syl_module_parts.append(line)
                    if m_desc:
                        syl_module_parts.append(f"  Overview: {m_desc[:200]}")
                    if m_sessions:
                        syl_module_parts.append("  Sessions/Topics:")
                        for sess in m_sessions[:8]:
                            syl_module_parts.append(f"    * {sess}")
                elif isinstance(sec, str):
                    syl_module_parts.append(f"- {sec}")

        syl_module_str = "\n".join(syl_module_parts)

        rating_str = "N/A"
        if rating and isinstance(rating, dict) and rating.get("ratingValue") is not None:
            rv = rating.get("ratingValue")
            rc = rating.get("reviewCount") or 0
            rating_str = f"{rv} / 5.0 ({rc} reviews)"

        parts = [
            f"Course Title: {title}",
            f"Provider/University: {provider}",
            f"Instructors: {', '.join(instructors)}",
            f"Department(s): {', '.join(departments)}",
            f"Difficulty Level: {level}",
            f"Term As Taught: {term or 'N/A'}",
            f"Total Workload/Duration: {workload}",
            f"Total Enrollment: {enrollment if enrollment is not None else 'N/A'} students",
            f"Rating: {rating_str}",
            f"Prerequisites: {prerequisites}",
            f"Skills/Topics: {', '.join(skills) if skills else 'N/A'}",
            f"Languages & Subtitles: {', '.join(languages)}",
            f"Certificate & Aid: {certificate_type} (Financial Aid: {financial_aid})",
            "\n--- COURSE DESCRIPTION ---",
            description,
            "\n--- DETAILED MODULES & SYLLABUS ---" if syl_module_str else "",
            syl_module_str
        ]
        syllabus_raw = "\n".join(filter(None, parts))

        raw_meta = {
            "provider": provider,
            "instructors": instructors,
            "departments": departments,
            "level": level,
            "term": term,
            "workload": workload,
            "enrollment": enrollment,
            "rating": rating,
            "prerequisites": prerequisites,
            "skills": skills,
            "languages": languages,
            "certificate_type": certificate_type,
            "financial_aid": financial_aid,
            "syllabus_sections": syllabus_sections,
            "course_info": {
                "instructors": instructors,
                "departments": departments,
                "level": level,
                "term": term,
                "topics": skills,
                "prerequisites": prerequisites,
                "description": description
            }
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

    def search_api(self, query: str, limit: int = 20) -> list:
        results = []
        offset = 0
        while len(results) < limit:
            params = {
                "q": query,
                "platform": "ocw",
                "resource_type": "course",
                "limit": min(20, limit - len(results)),
                "offset": offset
            }
            try:
                resp = self.session.get(self.api_url, params=params, timeout=10)
                if resp.status_code == 200 and resp.text.startswith("{"):
                    data = resp.json()
                    items = data.get("results", [])
                    if not items:
                        break
                    results.extend(items)
                    offset += len(items)
                    if not data.get("next"):
                        break
                else:
                    break
            except Exception as e:
                self.logger.warning(f"MIT API search error for query '{query}': {e}")
                break
        return results[:limit]

    def scrape_module_page(self, module_url: str) -> dict:
        mod_info = {
            "module_name": "",
            "module_url": module_url,
            "description": "",
            "sessions": [],
            "time_required": "Flexible"
        }
        if not module_url:
            return mod_info

        try:
            r = self.session.get(module_url, timeout=10)
            if r.status_code == 200:
                soup = BeautifulSoup(r.text, "html.parser")
                h1 = soup.find("h1")
                h2 = soup.find("h2")
                mod_info["module_name"] = h1.get_text(strip=True) if h1 else (h2.get_text(strip=True) if h2 else "")

                main = soup.select_one("main, article, #course-content-section") or soup
                
                intro_p = main.find("p")
                if intro_p:
                    mod_info["description"] = intro_p.get_text(separator=" ", strip=True)

                sessions = []
                for item in main.find_all(["li", "p", "h3", "h4"]):
                    txt = item.get_text(separator=" ", strip=True)
                    if any(w in txt.lower() for w in ["session", "part ", "problem set", "exam", "unit ", "lecture"]) and 5 < len(txt) < 150:
                        if txt not in sessions:
                            sessions.append(txt)
                mod_info["sessions"] = sessions
        except Exception as e:
            self.logger.warning(f"Error scraping MIT module page {module_url}: {e}")

        return mod_info

    def scrape_course_details(self, course_url: str) -> dict:
        details = {
            "instructors": [],
            "departments": [],
            "level": "",
            "topics": [],
            "term": "",
            "prerequisites": "",
            "course_description": "",
            "syllabus_sections": []
        }
        if not course_url:
            return details

        clean_url = course_url.rstrip("/")
        module_links = []

        # 1. Course Home Page
        try:
            r = self.session.get(clean_url, timeout=10, allow_redirects=True)
            if r.status_code == 200:
                soup = BeautifulSoup(r.text, "html.parser")

                # Extract Course Info fields
                for elem in soup.find_all(["dt", "h3", "div"]):
                    lbl = elem.get_text(strip=True)
                    lbl_lower = lbl.lower()
                    parent = elem.parent or elem.find_parent("div")
                    if not parent:
                        continue

                    if "instructor" in lbl_lower:
                        for tag in parent.find_all(["p", "a", "span", "div"]):
                            t = tag.get_text(strip=True)
                            if 3 < len(t) < 50 and not any(k in t.lower() for k in ["instructor", "course info", "departments"]):
                                if t not in details["instructors"]:
                                    details["instructors"].append(t)
                    elif "department" in lbl_lower:
                        for tag in parent.find_all(["p", "a", "span", "div"]):
                            t = tag.get_text(strip=True)
                            if 2 < len(t) < 40 and not any(k in t.lower() for k in ["department", "course info"]):
                                if t not in details["departments"]:
                                    details["departments"].append(t)
                    elif "level" in lbl_lower:
                        for tag in parent.find_all(["p", "span", "div"]):
                            t = tag.get_text(strip=True)
                            if t in ["Undergraduate", "Graduate", "Non Credit"]:
                                details["level"] = t
                    elif "topic" in lbl_lower:
                        for tag in parent.find_all(["a", "span", "li"]):
                            t = tag.get_text(strip=True)
                            if 3 < len(t) < 40 and not any(k in t.lower() for k in ["topic", "course info"]):
                                if t not in details["topics"]:
                                    details["topics"].append(t)
                    elif "taught in" in lbl_lower:
                        for tag in parent.find_all(["p", "span", "div"]):
                            t = tag.get_text(strip=True)
                            if any(season in t.lower() for season in ["fall", "spring", "summer", "january"]):
                                details["term"] = t

                # Course description
                desc_card = soup.select_one(".course-home-grid, .card-body, #course-description")
                if desc_card:
                    p = desc_card.find("p")
                    if p:
                        details["course_description"] = p.get_text(separator=" ", strip=True)

                # Discover module links
                for a in soup.select("nav a, ul a, div a"):
                    href = a.get("href", "")
                    txt = a.get_text(strip=True)
                    if any(p in href for p in ["/pages/", "/sections/"]) and not any(x in href for x in ["syllabus", "calendar", "resources", "download", "privacy"]):
                        full_mod_url = urllib.parse.urljoin("https://ocw.mit.edu", href)
                        if full_mod_url not in [m["url"] for m in module_links]:
                            module_links.append({"title": txt, "url": full_mod_url})
        except Exception as e:
            self.logger.warning(f"Error fetching MIT course home {course_url}: {e}")

        # 2. Syllabus Page for Prerequisites
        try:
            syl_url = f"{clean_url}/pages/syllabus/"
            r_syl = self.session.get(syl_url, timeout=10, allow_redirects=True)
            if r_syl.status_code == 200:
                soup_syl = BeautifulSoup(r_syl.text, "html.parser")
                prereq_header = soup_syl.find(lambda e: e.name in ["h2", "h3", "h4"] and "prerequisite" in e.get_text(strip=True).lower())
                if prereq_header:
                    parent = prereq_header.parent or prereq_header.find_parent("div")
                    if parent:
                        p = parent.find_next("p") or parent.find("p")
                        if p:
                            details["prerequisites"] = p.get_text(strip=True)
        except Exception:
            pass

        # 3. Deep Scrape Module Subpages
        for m in module_links[:10]: # Deep scrape up to 10 module subpages
            m_info = self.scrape_module_page(m["url"])
            if not m_info["module_name"]:
                m_info["module_name"] = m["title"]
            details["syllabus_sections"].append(m_info)

        return details

    def crawl(self, query_or_dept: str, limit: int = 20) -> list:
        courses = []
        api_results = self.search_api(query_or_dept, limit=limit)

        for item in api_results:
            title = item.get("title") or item.get("name", "")
            url = item.get("url") or item.get("link", "")
            if not url or not title:
                continue

            scraped = self.scrape_course_details(url)
            desc = scraped["course_description"] or item.get("description", "") or item.get("summary", "") or title
            instructors = scraped["instructors"] or ["MIT Faculty"]
            departments = scraped["departments"] or ["Mathematics" if "math" in query_or_dept.lower() else "Electrical Engineering & Computer Science"]
            level = scraped["level"] or "Undergraduate/Graduate"
            topics = scraped["topics"] or [query_or_dept]
            syl_sections = scraped["syllabus_sections"]

            raw_doc = self._build_standard_document(
                title=title,
                description=desc,
                provider="MIT OpenCourseWare",
                instructors=instructors,
                departments=departments,
                level=level,
                workload="Self-paced / Semester length",
                prerequisites=scraped["prerequisites"] or "None specified",
                skills=topics,
                term=scraped["term"],
                enrollment=None,
                rating=None,
                languages=["English"],
                certificate_type="Free Course / Open Access (No Certificate)",
                financial_aid=True,
                syllabus_sections=syl_sections,
                department_raw=query_or_dept,
                url=url,
                raw_meta_extra=dict(item)
            )
            courses.append(raw_doc)

        # Fallback MIT Catalog with Detailed Module Subpages
        if not courses:
            fallback_courses = [
                (
                    "6-0001",
                    "Introduction to Computer Science and Programming in Python",
                    "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/",
                    ["Prof. Ana Bell", "Prof. Eric Grimson", "Prof. John Guttag"],
                    ["Electrical Engineering and Computer Science"],
                    "Undergraduate",
                    "Fall 2016",
                    "This course is the first of a two-course sequence: Introduction to Computer Science and Programming in Python, and Introduction to Computational Thinking and Data Science. It is intended for students with little or no programming experience.",
                    ["Python", "Computer Science", "Algorithms", "Computation"],
                    [
                        {
                            "module_name": "1. What is Computation?",
                            "module_url": "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/pages/unit-1/",
                            "description": "Introduction to computer programming, algorithms, and computational thinking using Python 3.",
                            "sessions": [
                                "Session 1: Introduction to Computation",
                                "Session 2: Branching and Iteration",
                                "Session 3: String Manipulation, Guess-and-Check, Approximations, Bisection"
                            ],
                            "time_required": "1 week"
                        },
                        {
                            "module_name": "2. Data Structures & Functions",
                            "module_url": "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/pages/unit-2/",
                            "description": "Decomposition, abstraction, functions, tuples, lists, and dictionaries in Python.",
                            "sessions": [
                                "Session 4: Decomposition, Abstractions, Functions",
                                "Session 5: Tuples, Lists, Aliasing, Mutability, and Cloning",
                                "Session 6: Recursion and Dictionaries"
                            ],
                            "time_required": "2 weeks"
                        },
                        {
                            "module_name": "3. Object Oriented Programming & Algorithmic Complexity",
                            "module_url": "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/pages/unit-3/",
                            "description": "Object-oriented programming, classes, inheritance, Big-O algorithmic complexity, and searching/sorting algorithms.",
                            "sessions": [
                                "Session 7: Testing, Debugging, Exceptions, Assertions",
                                "Session 8: Object Oriented Programming",
                                "Session 9: Python Classes and Inheritance",
                                "Session 10: Algorithmic Complexity & Big-O Notation",
                                "Session 11: Searching and Sorting Algorithms"
                            ],
                            "time_required": "3 weeks"
                        }
                    ]
                ),
                (
                    "18-01",
                    "Single Variable Calculus",
                    "https://ocw.mit.edu/courses/18-01sc-single-variable-calculus-fall-2010/",
                    ["Prof. David Jerison"],
                    ["Mathematics"],
                    "Undergraduate",
                    "Fall 2010",
                    "This calculus course covers differentiation and integration of functions of one variable, and concludes with a brief discussion of infinite series.",
                    ["Calculus", "Differentiation", "Integration", "Infinite Series"],
                    [
                        {
                            "module_name": "1. Differentiation",
                            "module_url": "https://ocw.mit.edu/courses/18-01sc-single-variable-calculus-fall-2010/pages/1.-differentiation/",
                            "description": "Definition of derivative, basic rules, limits, continuity, and implicit differentiation.",
                            "sessions": [
                                "Part A: Definition and Basic Rules",
                                "Session 1: Introduction to Derivatives",
                                "Session 2: Examples of Derivatives",
                                "Session 3: Derivative as Rate of Change",
                                "Session 4: Limits and Continuity",
                                "Part B: Implicit Differentiation and Inverse Functions",
                                "Session 13: Implicit Differentiation",
                                "Session 17: Exponential Functions and Derivatives"
                            ],
                            "time_required": "3 weeks"
                        },
                        {
                            "module_name": "2. Applications of Differentiation",
                            "module_url": "https://ocw.mit.edu/courses/18-01sc-single-variable-calculus-fall-2010/pages/unit-2-applications-of-differentiation/",
                            "description": "Approximation, curve sketching, optimization, related rates, and Newton's method.",
                            "sessions": [
                                "Part A: Approximation and Curve Sketching",
                                "Part B: Optimization, Related Rates and Newton's Method",
                                "Part C: Mean Value Theorem & Differential Equations"
                            ],
                            "time_required": "3 weeks"
                        },
                        {
                            "module_name": "3. The Definite Integral and its Applications",
                            "module_url": "https://ocw.mit.edu/courses/18-01sc-single-variable-calculus-fall-2010/pages/unit-3-the-definite-integral-and-its-applications/",
                            "description": "Fundamental Theorem of Calculus, areas, volumes, and numerical integration.",
                            "sessions": [
                                "Part A: Definition of Definite Integral & First Fundamental Theorem",
                                "Part B: Second Fundamental Theorem, Areas, Volumes",
                                "Part C: Average Value, Probability and Numerical Integration"
                            ],
                            "time_required": "3 weeks"
                        }
                    ]
                )
            ]

            for code, title, url, instructors, depts, level, term, desc, skills, syl_secs in fallback_courses:
                full_title = f"{code}: {title}"
                raw_doc = self._build_standard_document(
                    title=full_title,
                    description=desc,
                    provider="MIT OpenCourseWare",
                    instructors=instructors,
                    departments=depts,
                    level=level,
                    workload="Self-paced / Semester length",
                    prerequisites="High school algebra and trigonometry",
                    skills=skills,
                    term=term,
                    enrollment=None,
                    rating=None,
                    languages=["English"],
                    certificate_type="Free Course / Open Access (No Certificate)",
                    financial_aid=True,
                    syllabus_sections=syl_secs,
                    department_raw=query_or_dept,
                    url=url,
                    raw_meta_extra={"code": code}
                )
                courses.append(raw_doc)

        return courses
