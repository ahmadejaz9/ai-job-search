"""
job_search/platforms/adapters/base.py — Abstract base for all platform adapters.

Every platform adapter returns a list of JobListing dicts with these fields:
  title          str    — job title
  company        str    — company name
  location       str    — location string as given by the platform
  url            str    — canonical posting URL
  description    str    — full or partial job description text
  required_skills list  — skills extracted from description (may be empty)
  employment_type str   — "full_time" / "part_time" / "contract" / "freelance" / None
  salary         str    — salary string as given (may be empty)
  date_posted    str    — ISO date YYYY-MM-DD (may be None)
  source         str    — platform name (e.g. "remotive")
  remote         bool   — True if explicitly remote
"""

from __future__ import annotations

import abc
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class JobListing:
    title: str
    company: str
    location: str
    url: str
    description: str = ""
    required_skills: list[str] = field(default_factory=list)
    employment_type: str | None = None
    salary: str = ""
    date_posted: str | None = None
    source: str = ""
    remote: bool = False
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "url": self.url,
            "description": self.description,
            "required_skills": self.required_skills,
            "employment_type": self.employment_type,
            "salary": self.salary,
            "date_posted": self.date_posted,
            "source": self.source,
            "remote": self.remote,
        }


class PlatformAdapter(abc.ABC):
    """Base class for all job platform adapters."""

    name: str = "base"
    rate_limit_per_minute: int = 10

    def __init__(self, config: dict):
        self.config = config
        self._last_request_time: float = 0.0

    def _throttle(self) -> None:
        """Sleep if needed to respect rate limits."""
        min_interval = 60.0 / max(self.rate_limit_per_minute, 1)
        elapsed = time.time() - self._last_request_time
        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)
        self._last_request_time = time.time()

    @abc.abstractmethod
    def search(
        self,
        roles: list[str],
        locations: list[str],
        *,
        remote: bool = True,
        days: int = 14,
        limit: int = 50,
    ) -> list[JobListing]:
        """Search for jobs. Must return a list of JobListing."""

    @abc.abstractmethod
    def is_available(self) -> bool:
        """Return True if this adapter can run (credentials present, etc.)."""

    # -- shared utilities --

    @staticmethod
    def extract_skills(text: str) -> list[str]:
        """Extract skill keywords from job description text."""
        SKILLS = re.compile(
            r"\b("
            r"Python|JavaScript|TypeScript|Java|C\+\+|C#|Go|Rust|Ruby|PHP|Swift|Kotlin|Scala|"
            r"React|Vue\.?js|Angular|Next\.?js|Nuxt\.?js|Node\.?js|Express\.?js|"
            r"Django|Flask|FastAPI|Spring|Laravel|Rails|\.NET|ASP\.NET|"
            r"SQL|PostgreSQL|MySQL|MariaDB|SQLite|MongoDB|Redis|Cassandra|DynamoDB|Elasticsearch|"
            r"AWS|Azure|GCP|Google Cloud|Heroku|Vercel|Netlify|"
            r"Docker|Kubernetes|Terraform|Ansible|Jenkins|GitHub Actions|GitLab CI|CircleCI|"
            r"Git|Linux|Unix|Bash|PowerShell|"
            r"REST(?:ful)?|GraphQL|gRPC|WebSocket|OAuth|JWT|"
            r"Machine Learning|Deep Learning|NLP|Computer Vision|"
            r"TensorFlow|PyTorch|scikit-learn|Keras|Pandas|NumPy|"
            r"HTML5?|CSS3?|SCSS|Sass|Tailwind|Bootstrap|Material UI|"
            r"Agile|Scrum|Kanban|Jira|Confluence|"
            r"CI/CD|DevOps|MLOps|DataOps|"
            r"Microservices|Serverless|Event-driven"
            r")\b",
            re.IGNORECASE,
        )
        found = SKILLS.findall(text)
        # Normalize and deduplicate
        seen: dict[str, str] = {}
        for s in found:
            key = s.lower().replace(".", "").replace(" ", "")
            if key not in seen:
                seen[key] = s
        return list(seen.values())

    @staticmethod
    def parse_employment_type(text: str) -> str | None:
        """Normalize employment type strings to our vocabulary."""
        t = (text or "").lower()
        if any(x in t for x in ("full time", "full-time", "permanent", "fulltime")):
            return "full_time"
        if any(x in t for x in ("part time", "part-time", "parttime")):
            return "part_time"
        if any(x in t for x in ("contract", "contractor", "fixed term", "temporary", "temp")):
            return "contract"
        if any(x in t for x in ("freelance", "freelancer")):
            return "freelance"
        if any(x in t for x in ("intern", "internship", "graduate")):
            return "internship"
        return None
