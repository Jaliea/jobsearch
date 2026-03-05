import logging

logger = logging.getLogger(__name__)


class ResumeParser:
    """Parses resume files and extracts structured data."""

    def parse(self, file_path: str) -> dict:
        logger.info("Parsing resume from %s", file_path)
        with open(file_path) as f:
            raw_text = f.read()
        return {
            "raw_text": raw_text,
            "skills": [],
            "experience": [],
            "education": [],
        }
