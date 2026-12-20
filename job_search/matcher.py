"""
job_search/matcher.py — Rule-based job matching engine.

Works entirely without an LLM. Scores each job against the candidate profile
and returns a structured MatchResult.

Scoring dimensions mirror the existing /rank framework in tools/rank_state.py:
  technical_skills  30%
  experience        25%
  seniority         15%
  location          10%
  employment_type   10%
  salary            10%

Score bands (same as rank_state.py BANDS):
  Strong Fit   75-100
  Good Fit     60-74
  Moderate Fit 45-59
  Weak Fit     30-44
  Poor Fit     0-29
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from .platforms.adapters.base import JobListing
from .profile import CandidateProfile

logger = logging.getLogger(__name__)

# Score bands from rank_state.py — keep in sync
BANDS = (
    (75, "Strong Fit"),
    (60, "Good Fit"),
    (45, "Moderate Fit"),
    (30, "Weak Fit"),
    (0,  "Poor Fit"),
)

# Seniority keywords for title/description parsing
SENIORITY_MAP = {
    "intern":     0,
    "internship": 0,
    "junior":     1,
    "jr":         1,
    "entry":      1,
    "associate":  1,
    "mid":        2,
    "mid-level":  2,
    "intermediate": 2,
    "senior":     3,
    "sr":         3,
    "lead":       4,
    "principal":  4,
    "staff":      4,
    "manager":    4,
    "director":   5,
    "head":       5,
    "vp":         6,
    "cto":        6,
}

EXPERIENCE_PATTERNS = [
    re.compile(r"(\d+)\+?\s+years?\s+of\s+experience", re.I),
    re.compile(r"(\d+)\+?\s+years?\s+experience", re.I),
    re.compile(r"minimum\s+(\d+)\s+years?", re.I),
    re.compile(r"at\s+least\s+(\d+)\s+years?", re.I),
    re.compile(r"(\d+)-(\d+)\s+years?", re.I),
]


@dataclass
class MatchResult:
    listing: JobListing
    score: int                      # 0-100
    verdict: str                    # "Strong Fit", "Good Fit", etc.
    match_percentage: int           # same as score, surfaced for display
    matching_skills: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)
    required_skills: list[str] = field(default_factory=list)
    experience_required: str = ""
    seniority_match: str = ""
    location_match: bool = True
    employment_type_match: bool = True
    salary_match: bool = True
    explanation: str = ""
    low_match_reasons: list[str] = field(default_factory=list)
    dimension_scores: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "title": self.listing.title,
            "company": self.listing.company,
            "location": self.listing.location,
            "url": self.listing.url,
            "source": self.listing.source,
            "description": self.listing.description[:1000] if self.listing.description else "",
            "required_skills": self.required_skills,
            "matching_skills": self.matching_skills,
            "missing_skills": self.missing_skills,
            "experience_required": self.experience_required,
            "employment_type": self.listing.employment_type,
            "salary": self.listing.salary,
            "match_percentage": self.match_percentage,
            "match_explanation": self.explanation,
            "verdict": self.verdict,
            "date_posted": self.listing.date_posted,
            "date_found": None,  # filled by runner
            "application_status": "New",
            "dimension_scores": self.dimension_scores,
            "low_match_reasons": self.low_match_reasons,
        }


class RuleBasedMatcher:
    """
    Deterministic rule-based job matcher.
    No API calls, no LLM, no external dependencies.
    """

    def __init__(self, profile: CandidateProfile):
        self.profile = profile
        self.weights = profile.matching_weights

    def match(self, listing: JobListing) -> MatchResult:
        """Score a single job listing against the candidate profile."""
        result = MatchResult(listing=listing, score=0, verdict="", match_percentage=0)
        text = (listing.title + " " + listing.description).lower()

        # 1. Technical skills
        tech_score, matching, missing, required = self._score_technical_skills(listing, text)
        result.matching_skills = matching
        result.missing_skills = missing
        result.required_skills = required

        # 2. Experience
        exp_score, exp_required = self._score_experience(text)
        result.experience_required = exp_required

        # 3. Seniority
        seniority_score, seniority_note = self._score_seniority(listing.title, text)
        result.seniority_match = seniority_note

        # 4. Location
        loc_score, loc_match = self._score_location(listing)
        result.location_match = loc_match

        # 5. Employment type
        etype_score, etype_match = self._score_employment_type(listing)
        result.employment_type_match = etype_match

        # 6. Salary
        salary_score, salary_match = self._score_salary(listing)
        result.salary_match = salary_match

        # Weighted total
        dimension_scores = {
            "technical_skills": tech_score,
            "experience": exp_score,
            "seniority": seniority_score,
            "location": loc_score,
            "employment_type": etype_score,
            "salary": salary_score,
        }
        result.dimension_scores = dimension_scores

        weights = self.weights
        weighted = (
            tech_score   * weights.get("technical_skills", 0.30)
            + exp_score  * weights.get("experience", 0.25)
            + seniority_score * weights.get("seniority", 0.15)
            + loc_score  * weights.get("location", 0.10)
            + etype_score * weights.get("employment_type", 0.10)
            + salary_score * weights.get("salary", 0.10)
        )
        result.score = max(0, min(100, round(weighted)))
        result.match_percentage = result.score
        result.verdict = _band(result.score)

        # Build explanation
        result.explanation, result.low_match_reasons = self._explain(result, listing)
        return result

    def match_all(
        self,
        listings: list[JobListing],
        min_score: int | None = None,
    ) -> list[MatchResult]:
        """Score all listings and return them sorted by score descending."""
        threshold = min_score if min_score is not None else self.profile.min_match_score
        results = []
        for listing in listings:
            try:
                r = self.match(listing)
                if r.score >= threshold:
                    results.append(r)
            except Exception as exc:
                logger.warning("Matching failed for %r: %s", listing.title, exc)
        results.sort(key=lambda r: r.score, reverse=True)
        return results

    # --- dimension scorers ---

    def _score_technical_skills(
        self, listing: JobListing, text: str
    ) -> tuple[int, list[str], list[str], list[str]]:
        """
        Returns (score 0-100, matching_skills, missing_skills, required_skills).
        Checks both the extracted skill list and raw description text.
        """
        profile_skills = {s.lower(): s for s in self.profile.all_skills}
        if not profile_skills:
            return 50, [], [], listing.required_skills  # neutral when no profile skills

        # Skills mentioned in the job
        job_skills_raw = listing.required_skills or self.profile.primary_skills.__class__.mro()
        job_skills_raw = listing.required_skills

        # Also scan description for skill mentions
        from .platforms.adapters.base import PlatformAdapter
        desc_skills = PlatformAdapter.extract_skills(listing.description or "")
        all_job_skills = list(dict.fromkeys(job_skills_raw + desc_skills))
        required = all_job_skills[:20]  # cap display

        matching = []
        missing = []
        for skill in all_job_skills:
            skill_low = skill.lower()
            # Fuzzy match: check if profile has this skill or a variant
            matched = False
            for prof_low, prof_orig in profile_skills.items():
                if (
                    skill_low == prof_low
                    or skill_low in prof_low
                    or prof_low in skill_low
                    or _acronym_match(skill_low, prof_low)
                ):
                    matching.append(prof_orig)
                    matched = True
                    break
            if not matched:
                missing.append(skill)

        # Score: ratio of matched to total job skills
        total = len(all_job_skills)
        if total == 0:
            # No skills in job description — use title keyword match
            title_match = any(
                s.lower() in listing.title.lower() for s in self.profile.primary_skills
            )
            return (65 if title_match else 40), [], [], []

        ratio = len(matching) / total
        # Bonus for primary skills
        primary_low = {s.lower() for s in self.profile.primary_skills}
        primary_matches = sum(1 for s in matching if s.lower() in primary_low)
        primary_bonus = min(10, primary_matches * 3)

        score = round(ratio * 85 + primary_bonus)
        return min(100, score), list(dict.fromkeys(matching)), missing[:10], required

    def _score_experience(self, text: str) -> tuple[int, str]:
        """
        Returns (score 0-100, human-readable requirement string).
        """
        candidate_years = self.profile.years_of_experience
        required_years: int | None = None
        req_str = "Not specified"

        for pattern in EXPERIENCE_PATTERNS:
            m = pattern.search(text)
            if m:
                try:
                    if pattern.groups and len(m.groups()) == 2:
                        # Range pattern: take the lower bound
                        required_years = int(m.group(1))
                        req_str = f"{m.group(1)}-{m.group(2)} years"
                    else:
                        required_years = int(m.group(1))
                        req_str = f"{required_years}+ years"
                    break
                except (ValueError, IndexError):
                    continue

        if required_years is None:
            return 70, req_str  # neutral when not specified

        gap = candidate_years - required_years
        if gap >= 0:
            # Meets requirement
            if gap > 10:
                return 60, req_str  # overqualified
            return 90, req_str
        elif gap == -1:
            return 65, req_str  # 1 year short
        elif gap == -2:
            return 45, req_str  # 2 years short
        else:
            return max(10, 40 + gap * 5), req_str  # increasingly short

    def _score_seniority(self, title: str, text: str) -> tuple[int, str]:
        """
        Returns (score 0-100, seniority note).
        Maps candidate experience years to a seniority level and compares.
        """
        years = self.profile.years_of_experience
        # Candidate level from years
        if years <= 1:
            candidate_level = 1  # junior
        elif years <= 3:
            candidate_level = 2  # mid
        elif years <= 7:
            candidate_level = 3  # senior
        elif years <= 12:
            candidate_level = 4  # lead/principal
        else:
            candidate_level = 5  # director+

        # Detect job seniority from title + text
        title_lower = title.lower()
        job_level = None
        for keyword, level in SENIORITY_MAP.items():
            if re.search(r"\b" + re.escape(keyword) + r"\b", title_lower):
                job_level = level
                break

        if job_level is None:
            return 70, "Not specified"  # neutral

        # Score based on match
        level_names = {0: "Intern", 1: "Junior", 2: "Mid-level", 3: "Senior",
                       4: "Lead/Principal", 5: "Director/Head", 6: "VP/C-level"}
        job_name = level_names.get(job_level, str(job_level))
        cand_name = level_names.get(candidate_level, str(candidate_level))

        diff = candidate_level - job_level
        if diff == 0:
            score, note = 95, f"Exact match ({job_name})"
        elif diff == 1:
            score, note = 85, f"Slightly overqualified ({cand_name} applying for {job_name})"
        elif diff == -1:
            score, note = 75, f"Slight stretch ({cand_name} applying for {job_name})"
        elif diff == 2:
            score, note = 60, f"Overqualified ({cand_name} vs {job_name})"
        elif diff == -2:
            score, note = 45, f"Significant stretch ({cand_name} applying for {job_name})"
        else:
            score, note = 20, f"Mismatch ({cand_name} vs {job_name})"
        return score, note

    def _score_location(self, listing: JobListing) -> tuple[int, bool]:
        """Returns (score 0-100, is_match)."""
        # Remote always passes
        if listing.remote or "remote" in listing.location.lower():
            pref_remote = self.profile.preferred_locations.get("remote", True)
            return (100, True) if pref_remote else (60, True)

        loc_lower = listing.location.lower()
        countries = [c.lower() for c in self.profile.preferred_locations.get("countries", [])]
        cities = [c.lower() for c in self.profile.preferred_locations.get("cities", []) if c]

        if not countries and not cities:
            return 70, True  # no preference set, neutral

        country_match = any(c in loc_lower for c in countries) if countries else False
        city_match = any(c in loc_lower for c in cities) if cities else False

        if city_match:
            return 100, True
        if country_match:
            return 85, True

        # Check hybrid preference
        if "hybrid" in loc_lower:
            hybrid_ok = self.profile.preferred_locations.get("hybrid", True)
            return (75, True) if hybrid_ok else (40, False)

        return 30, False

    def _score_employment_type(self, listing: JobListing) -> tuple[int, bool]:
        """Returns (score 0-100, is_match)."""
        pref_types = self.profile.employment_types
        job_type = listing.employment_type

        if not job_type or not pref_types:
            return 70, True  # neutral when unspecified

        if job_type in pref_types:
            return 100, True
        # Partial — full_time and contract often interchangeable
        if job_type == "contract" and "full_time" in pref_types:
            return 60, False
        return 20, False

    def _score_salary(self, listing: JobListing) -> tuple[int, bool]:
        """Returns (score 0-100, is_match)."""
        min_sal = self.profile.min_salary
        if min_sal == 0:
            return 70, True  # no salary filter

        salary_text = listing.salary or ""
        if not salary_text:
            # No salary listed
            include_unspecified = self.profile.search_config.get(
                "salary", {}
            ).get("include_unspecified", True)
            return (60, True) if include_unspecified else (20, False)

        # Try to extract a number from salary string
        numbers = re.findall(r"[\d,]+", salary_text.replace(",", ""))
        if numbers:
            try:
                top_number = max(int(n.replace(",", "")) for n in numbers if n)
                if top_number >= min_sal:
                    return 95, True
                elif top_number >= min_sal * 0.8:
                    return 50, False  # close
                return 10, False
            except ValueError:
                pass

        return 60, True  # unparseable salary, neutral

    def _explain(
        self, result: MatchResult, listing: JobListing
    ) -> tuple[str, list[str]]:
        """Generate explanation and low-match reasons."""
        parts = []
        reasons = []

        if result.matching_skills:
            parts.append(
                f"Matching skills: {', '.join(result.matching_skills[:5])}"
                + (" and more" if len(result.matching_skills) > 5 else "")
            )
        else:
            reasons.append("No direct skill overlap detected in job description")

        if result.missing_skills:
            top_missing = result.missing_skills[:4]
            reasons.append(f"Skills not in profile: {', '.join(top_missing)}")

        if result.experience_required and result.experience_required != "Not specified":
            parts.append(f"Requires {result.experience_required}")
            years = self.profile.years_of_experience
            m = re.search(r"(\d+)", result.experience_required)
            if m and years < int(m.group(1)):
                reasons.append(
                    f"Requires {m.group(1)} years, profile has {years}"
                )

        if result.seniority_match and result.seniority_match != "Not specified":
            parts.append(result.seniority_match)
            if "mismatch" in result.seniority_match.lower():
                reasons.append(result.seniority_match)

        if not result.location_match:
            reasons.append(f"Location may not match: {listing.location}")

        if not result.employment_type_match:
            reasons.append(
                f"Employment type {listing.employment_type} not in preferences"
            )

        if not result.salary_match and self.profile.min_salary > 0:
            reasons.append(
                f"Salary {listing.salary!r} may be below minimum {self.profile.min_salary}"
            )

        explanation = " | ".join(parts) if parts else f"{result.verdict} based on profile match"
        return explanation, reasons


# --- helpers ---

def _band(score: int) -> str:
    for threshold, label in BANDS:
        if score >= threshold:
            return label
    return "Poor Fit"


def _acronym_match(a: str, b: str) -> bool:
    """Check if 'a' is an acronym of 'b', e.g. 'ml' matches 'machine learning'."""
    words = b.split()
    if len(words) >= 2:
        acronym = "".join(w[0] for w in words if w)
        if a == acronym:
            return True
    return False
