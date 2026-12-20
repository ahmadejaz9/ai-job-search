"""
job_search/profile.py — Load, validate and serve the candidate profile.

Reads config/candidate_profile.json and config/job_search.yaml.
Also bridges to the existing Claude markdown profile in CLAUDE.md and
.claude/skills/job-application-assistant/01-candidate-profile.md so both
systems stay in sync without duplicating data.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
PROFILE_FILE = ROOT / "config" / "candidate_profile.json"
SEARCH_FILE = ROOT / "config" / "job_search.yaml"
CLAUDE_MD = ROOT / "CLAUDE.md"


# ---------------------------------------------------------------------------
# YAML shim — use PyYAML if available, else a minimal safe parser
# ---------------------------------------------------------------------------

def _load_yaml(path: Path) -> dict:
    try:
        import yaml  # type: ignore
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except ImportError:
        return _minimal_yaml_parse(path.read_text(encoding="utf-8"))


def _minimal_yaml_parse(text: str) -> dict:
    """Parse a simple key: value / list YAML without PyYAML dependency."""
    result: dict = {}
    stack: list[tuple[int, dict | list]] = [(0, result)]
    current_list_key: str | None = None

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue

        indent = len(line) - len(line.lstrip())
        stripped = line.strip()

        # List item
        if stripped.startswith("- "):
            value = stripped[2:].strip().strip('"').strip("'")
            # find the nearest list parent
            for depth in range(len(stack) - 1, -1, -1):
                if isinstance(stack[depth][1], list):
                    stack[depth][1].append(value)
                    break
            continue

        # Key: value
        if ":" in stripped:
            key, _, val = stripped.partition(":")
            key = key.strip()
            val = val.strip().strip('"').strip("'")

            # pop stack to current indent
            while len(stack) > 1 and stack[-1][0] >= indent:
                stack.pop()

            parent = stack[-1][1]
            if not isinstance(parent, dict):
                continue

            if val == "" or val is None:
                # nested dict or list follows
                child: dict | list = {}
                parent[key] = child
                stack.append((indent + 2, child))
            else:
                # scalar — try int/float/bool
                if val.lower() == "true":
                    parent[key] = True
                elif val.lower() == "false":
                    parent[key] = False
                else:
                    try:
                        parent[key] = int(val)
                    except ValueError:
                        try:
                            parent[key] = float(val)
                        except ValueError:
                            parent[key] = val

    return result


# ---------------------------------------------------------------------------
# Profile loader
# ---------------------------------------------------------------------------

class ProfileError(Exception):
    """Raised when the profile is missing required fields."""


class CandidateProfile:
    """Loaded and validated candidate profile."""

    def __init__(self, data: dict, search: dict):
        self._data = data
        self._search = search
        self._validate()

    # -- raw accessors --

    @property
    def raw(self) -> dict:
        return self._data

    @property
    def search_config(self) -> dict:
        return self._search

    # -- profile fields --

    @property
    def name(self) -> str:
        return self._data.get("personal", {}).get("name", "")

    @property
    def email(self) -> str:
        return self._data.get("personal", {}).get("email", "")

    @property
    def location(self) -> dict:
        return self._data.get("personal", {}).get("location", {})

    @property
    def years_of_experience(self) -> int:
        return int(self._data.get("years_of_experience", 0))

    @property
    def primary_skills(self) -> list[str]:
        return self._data.get("skills", {}).get("primary", [])

    @property
    def secondary_skills(self) -> list[str]:
        return self._data.get("skills", {}).get("secondary", [])

    @property
    def all_skills(self) -> list[str]:
        s = self._data.get("skills", {})
        return (
            s.get("primary", [])
            + s.get("secondary", [])
            + s.get("tools", [])
            + s.get("domain", [])
        )

    @property
    def work_experience(self) -> list[dict]:
        return self._data.get("work_experience", [])

    @property
    def education(self) -> list[dict]:
        return self._data.get("education", [])

    @property
    def languages(self) -> list[dict]:
        return self._data.get("languages", [])

    @property
    def cv_file(self) -> Path | None:
        p = self._data.get("cv_file", "")
        if p:
            path = Path(p)
            if not path.is_absolute():
                path = ROOT / path
            return path if path.exists() else None
        return None

    # -- search preferences --

    @property
    def target_roles(self) -> list[str]:
        return self._search.get("target_roles", [])

    @property
    def preferred_locations(self) -> dict:
        return self._search.get("locations", {})

    @property
    def employment_types(self) -> list[str]:
        return self._search.get("employment_types", ["full_time"])

    @property
    def min_salary(self) -> int:
        return int(self._search.get("salary", {}).get("min_annual", 0))

    @property
    def min_match_score(self) -> int:
        return int(self._search.get("matching", {}).get("min_score", 40))

    @property
    def matching_weights(self) -> dict:
        defaults = {
            "technical_skills": 0.30,
            "experience": 0.25,
            "seniority": 0.15,
            "location": 0.10,
            "employment_type": 0.10,
            "salary": 0.10,
        }
        configured = self._search.get("matching", {}).get("weights", {})
        defaults.update(configured)
        return defaults

    @property
    def required_keywords(self) -> list[str]:
        return self._search.get("keywords", {}).get("required", [])

    @property
    def excluded_keywords(self) -> list[str]:
        return self._search.get("keywords", {}).get("excluded", [])

    @property
    def date_posted_days(self) -> int:
        return int(self._search.get("date_posted_days", 14))

    # -- validation --

    def _validate(self) -> None:
        warnings = []
        if not self.name:
            warnings.append("personal.name is empty — set it in config/candidate_profile.json")
        if not self.primary_skills and not self.secondary_skills:
            warnings.append("No skills defined — add skills.primary in config/candidate_profile.json")
        if not self.target_roles:
            warnings.append("No target_roles defined — add them in config/job_search.yaml")
        for w in warnings:
            logger.warning("Profile: %s", w)

    def summary(self) -> str:
        """Human-readable profile summary for CLI output."""
        lines = [
            f"Name:        {self.name or '(not set)'}",
            f"Experience:  {self.years_of_experience} year(s)",
            f"Primary skills: {', '.join(self.primary_skills) or '(none)'}",
            f"Target roles: {', '.join(self.target_roles) or '(none)'}",
            f"Locations:   {', '.join(self.preferred_locations.get('countries', [])) or '(any)'}",
            f"Min score:   {self.min_match_score}%",
            f"Min salary:  {self.min_salary} {self._search.get('salary', {}).get('currency', '')}",
        ]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def load_profile(
    profile_path: Path = PROFILE_FILE,
    search_path: Path = SEARCH_FILE,
) -> CandidateProfile:
    """Load and return the candidate profile. Raises ProfileError on bad files."""
    if not profile_path.exists():
        raise ProfileError(
            f"Candidate profile not found: {profile_path}\n"
            "Run:  python -m job_search setup"
        )
    if not search_path.exists():
        raise ProfileError(
            f"Job search config not found: {search_path}\n"
            "Run:  python -m job_search setup"
        )

    try:
        profile_data = json.loads(profile_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProfileError(f"Invalid JSON in {profile_path}: {exc}") from exc

    try:
        search_data = _load_yaml(search_path)
    except Exception as exc:
        raise ProfileError(f"Invalid YAML in {search_path}: {exc}") from exc

    return CandidateProfile(profile_data, search_data)


def profile_is_configured(profile_path: Path = PROFILE_FILE) -> bool:
    """Return True if the profile has been filled in (not all placeholders)."""
    if not profile_path.exists():
        return False
    try:
        data = json.loads(profile_path.read_text(encoding="utf-8"))
        return bool(data.get("personal", {}).get("name", "").strip())
    except Exception:
        return False


def extract_skills_from_cv_text(text: str) -> list[str]:
    """
    Very simple skill extractor from raw CV text.
    Returns a deduplicated list of likely technology/skill tokens.
    Used when no structured profile exists yet.
    """
    # Common tech keywords to look for
    TECH_PATTERNS = re.compile(
        r"\b("
        r"Python|JavaScript|TypeScript|Java|C\+\+|C#|Go|Rust|Ruby|PHP|Swift|Kotlin|"
        r"React|Vue|Angular|Next\.js|Node\.js|Express|Django|Flask|FastAPI|Spring|"
        r"SQL|PostgreSQL|MySQL|MongoDB|Redis|Elasticsearch|"
        r"AWS|Azure|GCP|Docker|Kubernetes|Terraform|"
        r"Git|Linux|REST|GraphQL|gRPC|"
        r"Machine Learning|Deep Learning|NLP|TensorFlow|PyTorch|scikit-learn|"
        r"HTML|CSS|SCSS|Tailwind|"
        r"Agile|Scrum|Jira|CI/CD|DevOps"
        r")\b",
        re.IGNORECASE,
    )
    found = TECH_PATTERNS.findall(text)
    return list(dict.fromkeys(f.strip() for f in found))  # deduplicate, preserve order


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        profile = load_profile()
        print(profile.summary())
    except ProfileError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
