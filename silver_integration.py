import logging
import re

from database import get_client
from config import BRONZE_DB, SILVER_DB, SOURCES, SILVER_COLLECTION
from storage import LayerStorage

logger = logging.getLogger(__name__)

_DESC_MARKER = "--- COURSE DESCRIPTION ---"


def description_from_syllabus(syllabus: str) -> str:
    """The description section of syllabus_raw, without the boilerplate header.

    Every crawler builds syllabus_raw as a header (title, provider, instructors,
    workload...) followed by marked sections. That header is near-identical across
    one source's courses, so using the whole blob as the description makes every
    pair from that source look alike. Returns "" when there is no description
    section - an honest gap the similarity engine skips, unlike fake shared text.
    """
    if not syllabus or _DESC_MARKER not in syllabus:
        return ""
    tail = syllabus.split(_DESC_MARKER, 1)[1]
    return re.split(r"\s---\s", tail)[0].strip()


# Stanford builds its title as "{subject} {code}: {title}" and cross-lists a second
# code in a trailing "(BIO 141)"; MIT/Harvard/Coursera carry no code in the title at
# all. Left in, that prefix is a per-source constant that skews every cross-source
# title comparison, so `title_norm` (matching) drops it while `title` (display and
# dedup keying) keeps it.
_TITLE_CODE_PREFIX = re.compile(r"^([A-Z][A-Z&]{0,8}\s?\d+[A-Z]*)\s*:\s*")
_TITLE_CODE_SUFFIX = re.compile(r"\s*\(\s*[A-Z][A-Z&]{0,8}\s?\d+[A-Z]*\s*\)\s*$")


def split_title_code(title: str) -> tuple:
    """('CS 46: Working with Data (BIO 4)') -> ('CS 46', 'Working with Data')."""
    title = (title or "").strip()
    code = ""
    m = _TITLE_CODE_PREFIX.match(title)
    if m:
        code = m.group(1).strip()
        title = title[m.end():]
    title = _TITLE_CODE_SUFFIX.sub("", title)
    return code, title.strip()


def _join(values) -> str:
    if isinstance(values, str):
        return values.strip()
    if isinstance(values, list):
        return " | ".join(str(v).strip() for v in values if str(v or "").strip())
    return ""

# Formal Datalog LAV View Specifications
DATALOG_LAV_RULES = """
% Formal Local-As-View (LAV) Rules for Course Catalog Integration

% Mediated Schema G:
% Course(ID, Source, URL, Title, TitleNorm, Description, Outcomes, Sections,
%        Provider, CourseCode, Year)
%
% Eleven attributes, not the twenty-one this schema started with: everything the
% Gold layer never reads and that no two sources report on the same scale was
% measured out (rating/enrollment - Coursera only; workload/certificate_type/
% financial_aid/department_raw - per-source constants that just re-encode Source;
% academic_level/difficulty/term/subject_tags - filled by one source cluster only).
% See README "T7 - Cắt mediated schema".
%
% Outcomes  holds learning outcomes only; a source that publishes none leaves it empty.
% Sections  holds actual course structure only (MIT lectures, Coursera modules), as a
%           plain list of headings - see extract_mediated_content().
% Stanford/Harvard duplicate their outcomes into syllabus_sections at the source, so
% their Sections is empty by rule - see SOURCE_VIEWS.
% CourseCode/Year are not comparison features; they are the dedup keys.

% Each view fixes the attributes its source cannot fill, so what a rule leaves as a
% variable is exactly what that crawler really publishes.

% 1. Coursera Local View mapping rule (no course code, no offering year):
Coursera_View(id, URL, T, Tn, D, Out, Sec, P) :-
    Course(id, 'coursera', URL, T, Tn, D, Out, Sec, P, '', null).

% 2. MIT OCW Local View mapping rule (publishes no learning outcomes):
MIT_View(id, URL, T, Tn, D, Sec, Code, Y) :-
    Course(id, 'mit', URL, T, Tn, D, '', Sec, 'MIT OpenCourseWare', Code, Y).

% 3. Stanford Local View mapping rule (objectives -> Out; no real section structure):
Stanford_View(id, URL, T, Tn, D, Out, Code, Y) :-
    Course(id, 'stanford', URL, T, Tn, D, Out, [], 'Stanford University', Code, Y).

% 4. Harvard Local View mapping rule (sections are a copy of the outcomes; kept once):
Harvard_View(id, URL, T, Tn, D, Out) :-
    Course(id, 'harvard', URL, T, Tn, D, Out, [], 'Harvard University', '', null).
"""

# The whole per-source part of the mapping, in one table - nothing source-specific
# hides further down the file. Columns:
#   provider          default when raw_meta has none (only Coursera really carries one)
#   outcomes_key      which raw key holds actual learning outcomes, None if the source
#                     publishes none
#   sections_are_real whether syllabus_sections holds course structure or something else
#
# It has to be a table because every crawler wrote the same two keys (`skills`,
# `syllabus_sections`) with a different meaning behind each, and mapping them straight
# through put four kinds of text in one column:
#
#   source    skills                        syllabus_sections
#   mit       subject taxonomy              lecture list          (real structure)
#   stanford  degree-requirement codes      learning objectives   (real outcomes)
#   harvard   learning outcomes             copy of the outcomes
#   coursera  learning outcomes (teaches)   modules               (real structure)
#
# So `outcomes` only ever holds real outcomes and `sections` only real structure. The
# two `skills` variants that are neither - MIT's taxonomy, Stanford's "alluniversity"/
# "WAY-SI" requirement codes - are dropped, not remapped: one source filling a column
# nobody else can fill is not a comparable attribute. An empty field is an honest gap
# the similarity engine skips, unlike text of the wrong kind.
SOURCE_VIEWS = {
    #             provider                outcomes_key  sections_are_real
    "mit":       ("MIT OpenCourseWare",   None,         True),
    "coursera":  ("Online Partner",       "skills",     True),
    "stanford":  ("Stanford University",  "objectives", False),
    "harvard":   ("Harvard University",   "skills",     False),
}


class SilverLayerBuilder:
    """Bronze db (per-source collections) -> Silver db (one unified mediated-schema collection)."""

    def __init__(self, client=None):
        self.client = client or get_client()
        self.bronze_db = self.client[BRONZE_DB]
        self.silver_db = self.client[SILVER_DB]
        self.storage = LayerStorage(self.silver_db, SILVER_COLLECTION)

    @staticmethod
    def extract_mediated_content(source: str, raw_meta: dict) -> dict:
        """Route one source's raw keys to the mediated fields they actually mean.

        The routing itself is the SOURCE_VIEWS table above; this only applies it.
        """
        _, outcomes_key, sections_are_real = SOURCE_VIEWS[source]
        sections = (raw_meta.get("syllabus_sections") or []) if sections_are_real else []
        return {
            "outcomes": _join(raw_meta.get(outcomes_key)) if outcomes_key else "",
            # A section is only ever its heading: no source publishes per-section text
            # (0 of 4406), and the one extra key any crawler carries - Coursera's
            # `time_required` - nothing reads. Flatten to names here so the Gold layer
            # never has to know the raw per-source dict shape.
            "sections": [n for n in (str(s.get("module_name") or "").strip() for s in sections) if n],
        }

    def transform_and_materialize(self) -> int:
        logger.info(f"Reading raw course documents from Bronze database '{self.bronze_db.name}'...")

        seen_urls = set()
        all_records = []

        for source in SOURCES:
            docs_raw = list(self.bronze_db[source].find({}))
            records = self._build_silver_records(source, docs_raw, seen_urls)
            all_records.extend(records)
            logger.info(f"[Silver] '{source}': {len(records)} courses mapped to mediated schema.")

        all_records = self._keep_newest_offering(all_records)
        self.storage.replace_all(all_records)
        logger.info(f"Materialized {len(all_records)} unified courses into Silver layer ('{SILVER_COLLECTION}').")
        return len(all_records)

    @staticmethod
    def _identity_keys(record: dict) -> list:
        """Every key under which this row is the same course as another row.

        Three duplicate shapes show up in practice, and no single key catches all:
          - MIT publishes one page per term, so 2.086 appears as spring-2013,
            fall-2012 and fall-2014 - the course number is stable across them.
          - MIT also renumbered its catalog (6.828 -> 6.1810, 6.042J -> 6.1200J),
            so the same course has two numbers and only the title survives.
          - Stanford cross-lists one course under several department codes
            (ECON 3 / CHEM 5) - different titles, but the same description.
        Provider is part of the title key because a title is only unique within
        one institution: Coursera carries several distinct "Machine Learning"
        courses from different universities.
        """
        source = record["source"]
        keys = []

        code = (record.get("course_code") or "").strip()
        if code:
            keys.append((source, "code", code.lower()))

        title = (record.get("title") or "").strip().lower()
        if title:
            keys.append((source, "title", (record.get("provider") or "").strip().lower(), title))

        desc = (record.get("description") or "").strip().lower()
        if desc:
            keys.append((source, "desc", desc))

        return keys or [(source, "url", record["url"])]

    @staticmethod
    def _keep_newest_offering(records: list) -> list:
        """Collapse re-offerings/cross-listings/renumberings, keeping the newest.

        ponytail: groups merge on the first key that matches an existing group,
        so A~B and B~C does not pull A and C together. Real transitive chains are
        rare here; swap in union-find if a source starts producing them.
        """
        groups = {}  # group id -> winning record
        index = {}   # identity key -> group id

        for r in records:
            keys = SilverLayerBuilder._identity_keys(r)
            gid = next((index[k] for k in keys if k in index), None)
            if gid is None:
                gid = len(groups)
                groups[gid] = r
            # No year (Coursera/Harvard) sorts oldest, so a dated offering wins.
            elif (r.get("year") or 0) > (groups[gid].get("year") or 0):
                groups[gid] = r
            for k in keys:
                index.setdefault(k, gid)

        dropped = len(records) - len(groups)
        if dropped:
            logger.info(f"[Silver] Collapsed {dropped} duplicate offerings/cross-listings (kept newest).")
        return list(groups.values())

    @staticmethod
    def _build_silver_records(source: str, docs_raw: list, seen_urls: set) -> list:
        silver_records = []

        for idx, doc in enumerate(docs_raw):
            url = doc.get("url", "")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)

            title = doc.get("title", "")
            if not title:
                continue

            raw_meta = doc.get("raw_meta", {})
            if not isinstance(raw_meta, dict):
                raw_meta = {}

            content = SilverLayerBuilder.extract_mediated_content(source, raw_meta)
            title_code, title_norm = split_title_code(title)

            codes = raw_meta.get("codes") or []
            codes = [str(c).strip() for c in codes if str(c).strip()] if isinstance(codes, list) else []

            # Eleven attributes, and every one of them is read downstream: the Gold
            # engine compares title_norm/description/sections, _identity_keys()
            # dedups on course_code/title/provider/description/year, and id/url/source
            # identify the row. Anything the crawlers also scraped (rating, enrollment,
            # workload, certificate_type, financial_aid, department_raw, term, level,
            # subject_tags) was dropped here - measured in README "T7", it was either
            # single-source or a per-source constant restating `source`.
            silver_records.append({
                "id": f"{source}_{idx + 1}",
                "source": source,
                "url": url,
                # `title` is the display/dedup form and keeps Stanford's "CS 46: "
                # prefix; `title_norm` is the matching form with it stripped.
                "title": title,
                "title_norm": title_norm,
                "description": (doc.get("description") or raw_meta.get("description")
                                or description_from_syllabus(doc.get("syllabus_raw", ""))),
                "outcomes": content["outcomes"],
                "sections": content["sections"],
                "provider": raw_meta.get("provider") or SOURCE_VIEWS[source][0],
                # Stanford has no `codes` in raw_meta - its code only exists in the title.
                "course_code": (codes[0] if codes else "") or title_code,
                "year": raw_meta.get("year"),
            })

        return silver_records

    def fetch_all_mediated_courses(self) -> list:
        return self.storage.fetch_all()


def _self_check():
    """Dedup rules, checked without touching Mongo."""
    keep = SilverLayerBuilder._keep_newest_offering

    def rec(**kw):
        base = {"source": "mit", "url": "u", "course_code": "", "title": "",
                "provider": "MIT OpenCourseWare", "description": "", "year": None}
        return {**base, **kw}

    # MIT: same course number, three terms -> newest survives.
    offerings = [rec(url="u1", course_code="2.086", title="Numerical Computation", year=2012),
                 rec(url="u2", course_code="2.086", title="Numerical Computation", year=2014),
                 rec(url="u3", course_code="2.086", title="Numerical Computation", year=2013)]
    kept = keep(offerings)
    assert len(kept) == 1 and kept[0]["year"] == 2014, kept

    # MIT renumbering: different course numbers, same title -> still one course.
    renumbered = [rec(url="a", course_code="6.828", title="Operating System Engineering", year=2012),
                  rec(url="b", course_code="6.1810", title="Operating System Engineering", year=2023)]
    kept = keep(renumbered)
    assert len(kept) == 1 and kept[0]["year"] == 2023, kept

    # Stanford cross-listing: different titles, identical description -> one row.
    cross = [rec(source="stanford", url="a", title="ECON 3: Big Ideas", description="Big Ideas"),
             rec(source="stanford", url="b", title="CHEM 5: Big Ideas", description="Big Ideas")]
    assert len(keep(cross)) == 1

    # Sequential courses must stay apart (MATH 19ACE vs MATH 20ACE).
    distinct = [rec(source="stanford", url="a", title="MATH 19ACE: Calculus, ACE", description="part one"),
                rec(source="stanford", url="b", title="MATH 20ACE: Calculus, ACE", description="part two")]
    assert len(keep(distinct)) == 2

    # Same title, different provider on one platform -> different courses.
    same_title = [rec(source="coursera", url="a", title="Machine Learning", provider="Stanford"),
                  rec(source="coursera", url="b", title="Machine Learning", provider="DeepLearning.AI")]
    assert len(keep(same_title)) == 2

    # Same course number in different sources is not the same course.
    assert len(keep([rec(url="a", course_code="6.006"),
                     rec(source="harvard", url="b", course_code="6.006")])) == 2

    # Nothing to key on: distinct URLs stay distinct.
    assert len(keep([rec(url="a"), rec(url="b")])) == 2

    # Stanford encodes the code in the title; the other three do not.
    assert split_title_code("CS 46: Working with Data") == ("CS 46", "Working with Data")
    assert split_title_code("STATS 141: Intro to Statistics (BIO 141)") == ("STATS 141", "Intro to Statistics")
    assert split_title_code("MS&E 140: Accounting") == ("MS&E 140", "Accounting")
    # A plain title must survive untouched - no false code stripping.
    assert split_title_code("Technology in History") == ("", "Technology in History")
    assert split_title_code("Introduction to Algorithms") == ("", "Introduction to Algorithms")

    # Content routing: each source's text lands in the field it actually means.
    route = SilverLayerBuilder.extract_mediated_content
    # MIT publishes no outcomes; its `skills` are a subject taxonomy, dropped not remapped.
    mit = route("mit", {"skills": ["Engineering", "Mathematics"],
                        "syllabus_sections": [{"module_name": "Lecture 1"}]})
    # Sections come out as bare headings, not the crawler's dicts.
    assert mit["outcomes"] == "" and mit["sections"] == ["Lecture 1"], mit

    # Stanford's skills are requirement codes, and its "sections" are really objectives.
    stan = route("stanford", {"skills": ["alluniversity", "WAY-SI"], "objectives": ["Analyze data"],
                              "syllabus_sections": [{"module_name": "Analyze data"}]})
    assert stan["outcomes"] == "Analyze data" and stan["sections"] == [], stan
    assert "alluniversity" not in stan["outcomes"], stan

    # Harvard duplicates its outcomes into sections - keep one copy, as outcomes.
    harv = route("harvard", {"skills": ["Identify causes"], "syllabus_sections": [{"module_name": "Identify causes"}]})
    assert harv["outcomes"] == "Identify causes" and harv["sections"] == [], harv

    # Coursera is the one source where both fields are already what they claim.
    cour = route("coursera", {"skills": ["Query with SQL"], "syllabus_sections": [{"module_name": "The Balance Sheet"}]})
    assert cour["outcomes"] == "Query with SQL" and len(cour["sections"]) == 1, cour

    # The Datalog block is documentation, so it drifts from the code silently unless
    # something ties the two together: the declared attributes must be the keys a
    # record actually gets.
    declared = re.search(r"% Course\((.*?)\)", DATALOG_LAV_RULES, re.S).group(1)
    declared = {a.strip().lower().replace("%", "").strip() for a in declared.split(",")}
    emitted = {k.replace("_", "") for k in SilverLayerBuilder._build_silver_records(
        "mit", [{"url": "u", "title": "T", "raw_meta": {}}], set())[0]}
    assert {d.replace("_", "") for d in declared} == emitted, (declared, emitted)

    print("silver dedup + mediated-schema routing + LAV-schema-drift self-check passed")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    _self_check()
    builder = SilverLayerBuilder()
    count = builder.transform_and_materialize()
    print(f"Silver layer build completed: {count} courses materialized.")
