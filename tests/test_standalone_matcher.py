"""Tests for the rule-based matcher."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from job_search.platforms.adapters.base import JobListing
from job_search.matcher import RuleBasedMatcher, _band, BANDS
from job_search.profile import CandidateProfile


PROFILE_DATA = {
    "_version": "1.0.0",
    "personal": {"name": "Jane Doe", "email": "j@e.com", "location": {"city": "London", "country": "UK", "timezone": "GMT"}},
    "professional_summary": "Python developer",
    "work_experience": [],
    "education": [],
    "skills": {
        "primary": ["Python", "Django", "PostgreSQL"],
        "secondary": ["Docker", "AWS", "React"],
        "tools": ["Git", "Linux"],
        "domain": [],
    },
    "certifications": [],
    "projects": [],
    "languages": [{"language": "English", "level": "Native"}],
    "years_of_experience": 4,
    "cv_file": "",
    "work_authorization": {},
}

SEARCH_DATA = {
    "target_roles": ["Python Developer"],
    "locations": {"countries": ["United Kingdom"], "cities": [], "remote": True, "hybrid": True, "on_site": False},
    "employment_types": ["full_time"],
    "salary": {"min_annual": 0, "currency": "GBP", "include_unspecified": True},
    "matching": {"min_score": 30, "weights": {"technical_skills": 0.30, "experience": 0.25, "seniority": 0.15, "location": 0.10, "employment_type": 0.10, "salary": 0.10}},
    "date_posted_days": 14,
    "keywords": {"required": [], "preferred": [], "excluded": []},
}


def make_profile():
    return CandidateProfile(PROFILE_DATA, SEARCH_DATA)


def make_listing(**kwargs):
    defaults = {
        "title": "Python Developer",
        "company": "Acme Corp",
        "location": "London, UK",
        "url": "https://example.com/job/1",
        "description": "We need a Python developer with Django and PostgreSQL skills. 3+ years experience.",
        "required_skills": ["Python", "Django", "PostgreSQL"],
        "employment_type": "full_time",
        "salary": "",
        "date_posted": None,
        "source": "test",
        "remote": False,
    }
    defaults.update(kwargs)
    return JobListing(**defaults)


def test_band_function():
    assert _band(80) == "Strong Fit"
    assert _band(75) == "Strong Fit"
    assert _band(74) == "Good Fit"
    assert _band(60) == "Good Fit"
    assert _band(59) == "Moderate Fit"
    assert _band(45) == "Moderate Fit"
    assert _band(44) == "Weak Fit"
    assert _band(30) == "Weak Fit"
    assert _band(29) == "Poor Fit"
    assert _band(0) == "Poor Fit"


def test_score_range():
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    listing = make_listing()
    result = matcher.match(listing)
    assert 0 <= result.score <= 100
    assert result.match_percentage == result.score
    assert result.verdict in {v for _, v in BANDS}


def test_strong_match():
    """Job matching primary skills should score high."""
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    listing = make_listing(
        description="Python developer with Django and PostgreSQL. 4 years experience. Full time.",
        required_skills=["Python", "Django", "PostgreSQL"],
        remote=True,
        employment_type="full_time",
    )
    result = matcher.match(listing)
    assert result.score >= 55, f"Expected high score, got {result.score}"
    assert "Python" in result.matching_skills or "Django" in result.matching_skills


def test_weak_match_unrelated_skills():
    """Job with no matching skills should score low."""
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    listing = make_listing(
        title="Java Spring Developer",
        description="Java Spring Boot microservices. Required: Java, Spring, Kubernetes.",
        required_skills=["Java", "Spring", "Kubernetes"],
    )
    result = matcher.match(listing)
    assert result.score < 70


def test_location_remote_passes():
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    listing = make_listing(location="Remote", remote=True)
    result = matcher.match(listing)
    assert result.location_match is True


def test_location_mismatch():
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    listing = make_listing(location="Tokyo, Japan", remote=False)
    result = matcher.match(listing)
    assert result.location_match is False


def test_employment_type_match():
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    listing = make_listing(employment_type="full_time")
    result = matcher.match(listing)
    assert result.employment_type_match is True


def test_employment_type_mismatch():
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    listing = make_listing(employment_type="part_time")
    result = matcher.match(listing)
    assert result.employment_type_match is False


def test_match_result_to_dict():
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    result = matcher.match(make_listing())
    d = result.to_dict()
    required_keys = [
        "title", "company", "url", "match_percentage", "verdict",
        "matching_skills", "missing_skills", "match_explanation", "application_status"
    ]
    for key in required_keys:
        assert key in d, f"Missing key: {key}"


def test_match_all_filters_by_min_score():
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    listings = [make_listing(), make_listing(title="Java Dev", description="Java Spring")]
    results = matcher.match_all(listings, min_score=0)
    assert len(results) > 0
    # All results should be above 0
    for r in results:
        assert r.score >= 0


def test_match_all_sorted_descending():
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    listings = [
        make_listing(title="Python Dev", description="Python Django PostgreSQL"),
        make_listing(title="Java Dev", description="Java Spring Hibernate"),
    ]
    results = matcher.match_all(listings, min_score=0)
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)


def test_experience_extraction():
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    listing = make_listing(description="Requires 5+ years of experience with Python")
    result = matcher.match(listing)
    assert "5" in result.experience_required or "years" in result.experience_required.lower()


def test_missing_skills_reported():
    profile = make_profile()
    matcher = RuleBasedMatcher(profile)
    listing = make_listing(
        required_skills=["Python", "Rust", "Haskell"],
        description="Python Rust Haskell developer needed",
    )
    result = matcher.match(listing)
    missing_lower = [s.lower() for s in result.missing_skills]
    assert "rust" in missing_lower or "haskell" in missing_lower
