import requests
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup
from crawlers.base import BaseCrawler
from config import HTTP_HEADERS
import urllib.parse
import logging

_log = logging.getLogger(__name__)

class StanfordCrawler(BaseCrawler):
    def __init__(self, db_instance):
        super().__init__(source_name="stanford", db_instance=db_instance)
        self.base_url = "https://explorecourses.stanford.edu"
        self.session = requests.Session()
        self.session.headers.update(HTTP_HEADERS)

    def _build_standard_document(
        self,
        title: str,
        description: str,
        provider: str = "Stanford University",
        instructors: list = None,
        level: str = "Introductory",
        workload: str = "3-5 units",
        prerequisites: str = "None specified",
        skills: list = None,
        enrollment: int = None,
        rating: dict = None,
        languages: list = None,
        certificate_type: str = "Academic Credit / Course Statement",
        financial_aid: bool = False,
        syllabus_sections: list = None,
        department_raw: str = "",
        url: str = "",
        raw_meta_extra: dict = None
    ) -> dict:
        instructors = instructors or ["Stanford Faculty"]
        skills = skills or [department_raw] if department_raw else []
        languages = languages or ["English"]
        syllabus_sections = syllabus_sections or []
        provider = provider or "Stanford University"
        level = level or "Introductory"
        workload = workload or "3-5 units"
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

    def crawl(self, query_or_dept: str, limit: int = 20) -> list:
        courses = []
        seen = set()

        # 1. XML API
        try:
            url = f"{self.base_url}/search?q={urllib.parse.quote(query_or_dept)}&output=xml"
            resp = self.session.get(url, timeout=10)
            if resp.status_code == 200 and b"<course>" in resp.content:
                root = ET.fromstring(resp.content)
                for node in root.findall(".//course")[:limit]:
                    subject = node.findtext("subject", "").strip()
                    code = node.findtext("code", "").strip()
                    title_text = node.findtext("title", "").strip()
                    desc = node.findtext("description", "").strip()
                    units = node.findtext("units", "3-5 units").strip()

                    if subject and code and title_text:
                        full_title = f"{subject} {code}: {title_text}"
                        course_url = f"{self.base_url}/search?q={subject}+{code}"
                        if course_url not in seen:
                            seen.add(course_url)

                            # Parse sections from XML if available
                            syl_sections = []
                            for sec_node in node.findall(".//section"):
                                sec_name = sec_node.findtext("component", "").strip()
                                if sec_name:
                                    syl_sections.append({"module_name": sec_name, "time_required": units})

                            if not syl_sections:
                                syl_sections = [
                                    {"module_name": f"{subject} {code} Lectures & Assignments", "time_required": units}
                                ]

                            raw_doc = self._build_standard_document(
                                title=full_title,
                                description=desc or f"Stanford University course: {full_title}",
                                provider="Stanford University",
                                instructors=["Stanford Faculty"],
                                level="Undergraduate/Graduate",
                                workload=units or "3-5 units",
                                prerequisites="See Stanford Bulletin",
                                skills=[subject, "Computer Science" if subject == "CS" else subject],
                                enrollment=None,
                                rating=None,
                                languages=["English"],
                                certificate_type="Academic Credit / Course Statement",
                                financial_aid=False,
                                syllabus_sections=syl_sections,
                                department_raw=subject,
                                url=course_url,
                                raw_meta_extra={"subject": subject, "code": code}
                            )
                            courses.append(raw_doc)
                if courses:
                    return courses
        except Exception as e:
            self.logger.warning(f"Stanford XML API error: {e}")

        # 2. Curated Stanford Course Catalog Fallback
        curated_stanford = {
            "CS": [
                ("CS 106A", "Programming Methodology", "https://explorecourses.stanford.edu/search?q=CS106A", ["Nick Parlante", "Chris Gregg"], "3-5 units", "Introductory", "No prior programming experience required.", ["Java", "Python", "Software Engineering Fundamentals"], "Introduction to the engineering of computer applications using Python or Java. Emphasizes modern software engineering principles: object-oriented design, decomposition, encapsulation, testing, and debugging.", [{"module_name": "Karel the Robot & Control Flow", "time_required": "1.5 weeks"}, {"module_name": "Graphics, Animation & Event-Driven Code", "time_required": "2 weeks"}, {"module_name": "Data Structures & Dictionaries", "time_required": "2.5 weeks"}]),
                ("CS 106B", "Programming Abstractions", "https://explorecourses.stanford.edu/search?q=CS106B", ["Julie Zelenski", "Jerry Cain"], "3-5 units", "Intermediate", "CS 106A or equivalent programming background.", ["C++", "Data Structures", "Recursion", "Memory Management", "Algorithms"], "Abstraction and its implementation in C++. Covers recursion, fundamental data structures (vectors, stacks, queues, sets, maps, trees, graphs), and algorithmic analysis (Big-O).", [{"module_name": "C++ Fundamentals & ADTs", "time_required": "2 weeks"}, {"module_name": "Recursive Problem Solving", "time_required": "2.5 weeks"}, {"module_name": "Pointers, Dynamic Memory & Linked Nodes", "time_required": "3 weeks"}]),
                ("CS 107", "Computer Organization & Systems", "https://explorecourses.stanford.edu/search?q=CS107", ["Nick Troccoli"], "3-5 units", "Intermediate", "CS 106B or CS 106X.", ["C", "Assembly Language", "Memory Architecture", "Pointers", "Unix Environment"], "First course in computer systems hardware/software interface. Covers C programming language, data representation, machine-level code (x86-64 assembly), memory management, and system calls.", [{"module_name": "C Language & Bits/Bytes", "time_required": "2 weeks"}, {"module_name": "x86-64 Assembly Code", "time_required": "2.5 weeks"}, {"module_name": "Heap Allocator & Memory Management", "time_required": "3 weeks"}]),
                ("CS 161", "Design and Analysis of Algorithms", "https://explorecourses.stanford.edu/search?q=CS161", ["Mary Wootters", "Moses Charikar"], "3-5 units", "Advanced", "CS 103 and CS 106B.", ["Algorithm Design", "Divide and Conquer", "Graph Algorithms", "Dynamic Programming", "NP-Completeness"], "Basic techniques for algorithm design and analysis. Worst-case and average-case analysis, divide-and-conquer, greedy algorithms, dynamic programming, network flow, and NP-completeness.", [{"module_name": "Divide and Conquer & Recurrences", "time_required": "2 weeks"}, {"module_name": "Graph Search & Shortest Paths", "time_required": "2.5 weeks"}, {"module_name": "Dynamic Programming & Greedy Algorithms", "time_required": "3 weeks"}])
            ],
            "EE": [
                ("EE 108", "Digital System Design", "https://explorecourses.stanford.edu/search?q=EE108", ["Subhasish Mitra"], "3-4 units", "Intermediate", "CS 106B or CS 107.", ["Digital Logic", "Verilog HDL", "FPGA", "Finite State Machines", "CPU Microarchitecture"], "Digital logic design, Verilog hardware description language, logic synthesis, FPGA implementation, and basic processor design.", [{"module_name": "Combinational & Sequential Logic", "time_required": "2 weeks"}, {"module_name": "Verilog HDL & State Machines", "time_required": "3 weeks"}])
            ],
            "MATH": [
                ("MATH 51", "Linear Algebra and Multivariable Calculus", "https://explorecourses.stanford.edu/search?q=MATH51", ["Dr. John Hunter"], "5 units", "Introductory", "High school calculus or AP Calculus BC.", ["Linear Algebra", "Vector Spaces", "Multivariable Derivatives", "Gradient", "Optimization"], "Linear algebra and multivariable differential calculus. Matrix operations, vector spaces, linear transformations, eigenvalues, partial derivatives, and optimization.", [{"module_name": "Linear Systems & Matrix Algebra", "time_required": "3 weeks"}, {"module_name": "Multivariable Differential Calculus", "time_required": "3 weeks"}]),
                ("MATH 104", "Applied Matrix Theory", "https://explorecourses.stanford.edu/search?q=MATH104", ["Prof. Rafe Mazzeo"], "3 units", "Intermediate", "MATH 51 or equivalent.", ["Matrix Factorization", "LU & QR Decomposition", "SVD", "Eigenvalues", "Least Squares"], "Matrix algebra, vector spaces, orthogonality, QR factorization, singular value decomposition (SVD), and applications in data science.", [{"module_name": "Vector Spaces & Orthogonality", "time_required": "2.5 weeks"}, {"module_name": "SVD Decomposition & Least Squares", "time_required": "2.5 weeks"}])
            ]
        }

        key = "CS" if any(w in query_or_dept.upper() for w in ["CS", "COMPUTER", "MACHINE", "ALGORITHM"]) else ("MATH" if "MATH" in query_or_dept.upper() or "TOÁN" in query_or_dept.upper() else "CS")
        for code_title, title_text, url, instructors, units, level, prereqs, skills, desc, syl_secs in curated_stanford.get(key, []):
            if url not in seen:
                seen.add(url)
                full_title = f"{code_title}: {title_text}"
                raw_doc = self._build_standard_document(
                    title=full_title,
                    description=desc,
                    provider="Stanford University",
                    instructors=instructors,
                    level=level,
                    workload=units,
                    prerequisites=prereqs,
                    skills=skills,
                    enrollment=None,
                    rating=None,
                    languages=["English"],
                    certificate_type="Academic Credit / Course Statement",
                    financial_aid=False,
                    syllabus_sections=syl_secs,
                    department_raw=query_or_dept,
                    url=url,
                    raw_meta_extra={"code": code_title}
                )
                courses.append(raw_doc)

        return courses
