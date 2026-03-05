import re
from pathlib import Path

import pdfplumber

SKILL_KEYWORDS: list[str] = [
    "project management",
    "program management",
    "stakeholder management",
    "event coordination",
    "event planning",
    "budgeting",
    "scheduling",
    "communication",
    "cross-functional collaboration",
    "data analysis",
    "reporting",
    "strategic planning",
    "process improvement",
    "change management",
    "risk management",
    "vendor management",
    "contract management",
    "grant writing",
    "fundraising",
    "community engagement",
    "volunteer coordination",
    "microsoft office",
    "microsoft excel",
    "google workspace",
    "google sheets",
    "asana",
    "trello",
    "jira",
    "slack",
    "salesforce",
    "excel",
    "powerpoint",
    "word",
    "outlook",
    "teams",
    "zoom",
    "confluence",
    "notion",
    "monday.com",
    "smartsheet",
    "power bi",
    "tableau",
    "sql",
    "python",
    "leadership",
    "teamwork",
    "problem-solving",
    "problem solving",
    "organization",
    "time management",
    "attention to detail",
    "critical thinking",
    "adaptability",
    "conflict resolution",
    "negotiation",
    "presentation",
    "public speaking",
    "writing",
    "editing",
    "research",
    "analytical skills",
    "interpersonal skills",
    "customer service",
    "client relations",
    "crm",
    "erp",
    "budget management",
    "financial analysis",
    "operations management",
    "logistics",
    "supply chain",
    "human resources",
    "onboarding",
    "recruitment",
    "training",
    "mentoring",
    "coaching",
    "facilitation",
    "agile",
    "scrum",
    "waterfall",
    "lean",
    "six sigma",
    "pmp",
    "capm",
]

SECTION_HEADERS = re.compile(
    r"(?i)^(?:skills|competencies|tools|technologies|technical skills|"
    r"core competencies|areas of expertise|proficiencies|qualifications)\s*:?\s*$"
)

EXPERIENCE_HEADERS = re.compile(
    r"(?i)^(?:experience|work experience|professional experience|"
    r"employment history|work history|relevant experience)\s*:?\s*$"
)

EDUCATION_HEADERS = re.compile(
    r"(?i)^(?:education|academic background|degrees|certifications|"
    r"certifications? & licenses|credentials)\s*:?\s*$"
)

TITLE_PATTERNS = re.compile(
    r"(?i)(?:coordinator|manager|associate|director|analyst|specialist|"
    r"administrator|assistant|officer|lead|supervisor|consultant|advisor|intern)"
)


class ResumeParser:
    def parse(self, pdf_path: str) -> dict:
        pdf_path = Path(pdf_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"Resume not found: {pdf_path}")
        if pdf_path.suffix.lower() != ".pdf":
            raise ValueError(f"Expected a PDF file, got: {pdf_path.suffix}")

        full_text = self._extract_text(pdf_path)
        skills = self._extract_skills(full_text)
        experience_summary = self._extract_experience_summary(full_text)
        job_titles = self._extract_job_titles(full_text)
        education = self._extract_education(full_text)

        return {
            "full_text": full_text,
            "skills": skills,
            "experience_summary": experience_summary,
            "job_titles": job_titles,
            "education": education,
        }

    def _extract_text(self, pdf_path: Path) -> str:
        pages: list[str] = []
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    pages.append(text)
        return "\n".join(pages)

    def _extract_skills(self, text: str) -> list[str]:
        found: set[str] = set()
        text_lower = text.lower()

        for skill in SKILL_KEYWORDS:
            if skill.lower() in text_lower:
                found.add(skill.title() if skill.islower() else skill)

        section_skills = self._extract_section_items(text, SECTION_HEADERS)
        for item in section_skills:
            cleaned = item.strip(" •·–-,")
            if cleaned and len(cleaned) > 1:
                found.add(cleaned)

        return sorted(found, key=str.lower)

    def _extract_experience_summary(self, text: str) -> str:
        lines = text.split("\n")
        capture = False
        captured: list[str] = []
        count = 0

        for line in lines:
            stripped = line.strip()
            if EXPERIENCE_HEADERS.match(stripped):
                capture = True
                continue
            if capture:
                if not stripped:
                    count += 1
                    if count > 1:
                        break
                    continue
                if self._is_section_header(stripped):
                    break
                captured.append(stripped)
                if len(captured) >= 15:
                    break

        if not captured:
            return ""

        return "\n".join(captured)

    def _extract_job_titles(self, text: str) -> list[str]:
        titles: list[str] = []
        seen: set[str] = set()

        for line in text.split("\n"):
            stripped = line.strip()
            if TITLE_PATTERNS.search(stripped) and len(stripped) < 80:
                parts = re.split(r"\s*[|,–—]\s*", stripped)
                candidate = parts[0].strip()
                if (
                    candidate
                    and candidate.lower() not in seen
                    and TITLE_PATTERNS.search(candidate)
                    and len(candidate) < 60
                ):
                    seen.add(candidate.lower())
                    titles.append(candidate)

        return titles

    def _extract_education(self, text: str) -> list[str]:
        items = self._extract_section_items(text, EDUCATION_HEADERS)
        education: list[str] = []
        for item in items:
            cleaned = item.strip(" •·–-")
            if cleaned and len(cleaned) > 3:
                education.append(cleaned)
        return education

    def _extract_section_items(self, text: str, header_pattern: re.Pattern) -> list[str]:
        lines = text.split("\n")
        capture = False
        items: list[str] = []

        for line in lines:
            stripped = line.strip()
            if header_pattern.match(stripped):
                capture = True
                continue
            if capture:
                if self._is_section_header(stripped):
                    break
                if stripped:
                    for part in re.split(r"[•·|,;]", stripped):
                        part = part.strip()
                        if part and len(part) > 1:
                            items.append(part)

        return items

    def _is_section_header(self, line: str) -> bool:
        if not line:
            return False
        if SECTION_HEADERS.match(line):
            return True
        if EXPERIENCE_HEADERS.match(line):
            return True
        if EDUCATION_HEADERS.match(line):
            return True
        common_headers = re.compile(
            r"(?i)^(?:summary|objective|profile|about|projects|"
            r"awards|honors|references|publications|languages|interests|"
            r"volunteer|activities|leadership)\s*:?\s*$"
        )
        return bool(common_headers.match(line))
