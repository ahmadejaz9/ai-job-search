"""Tests for the standalone profile loader."""

import json
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from job_search.profile import (
    CandidateProfile,
    ProfileError,
    extract_skills_from_cv_text,
    load_profile,
    profile_is_configured,
)


MINIMAL_PROFILE = {
    "_version": "1.0.0",
    "personal": {"name": "Jane Doe", "email": "jane@example.com", "location": {"city": "London", "country": "UK", "timezone": "GMT"}},
    "professional_summary": "Software engineer",
    "work_experience": [],
    "education": [],
    "skills": {"primary": ["Python", "React"], "secondary": ["Docker"], "tools": [], "domain": []},
    "certifications": [],
    "projects": [],
    "languages": [{"language": "English", "level": "Native"}],
    "years_of_experience": 3,
    "cv_file": "",
    "work_authorization": {"countries": [], "requires_sponsorship": False, "notes": ""},
}

MINIMAL_SEARCH = """
target_roles:
  - "Software Engineer"
  - "React Developer"

keywords:
  required: []
  preferred: []
  excluded: []

locations:
  countries:
    - "United Kingdom"
  cities: []
  remote: true
  hybrid: true
  on_site: false

experience:
  min_years: 0
  max_years: 20

employment_types:
  - "full_time"

salary:
  min_annual: 0
  currency: "GBP"
  include_unspecified: true

matching:
  min_score: 40
  weights:
    technical_skills: 0.30
    experience: 0.25
    seniority: 0.15
    location: 0.10
    employment_type: 0.10
    salary: 0.10

date_posted_days: 14

dedup:
  reuse_seen_jobs: true
  recheck_days: 7
"""


def _make_profile_files(tmp_dir: Path):
    p = tmp_dir / "candidate_profile.json"
    s = tmp_dir / "job_search.yaml"
    p.write_text(json.dumps(MINIMAL_PROFILE), encoding="utf-8")
    s.write_text(MINIMAL_SEARCH, encoding="utf-8")
    return p, s


def test_load_profile_success(tmp_path):
    p, s = _make_profile_files(tmp_path)
    profile = load_profile(p, s)
    assert profile.name == "Jane Doe"
    assert "Python" in profile.primary_skills
    assert profile.years_of_experience == 3
    assert "Software Engineer" in profile.target_roles


def test_load_profile_missing_file(tmp_path):
    with pytest.raises(ProfileError):
        load_profile(tmp_path / "nonexistent.json", tmp_path / "nonexistent.yaml")


def test_load_profile_invalid_json(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("not json", encoding="utf-8")
    s = tmp_path / "search.yaml"
    s.write_text(MINIMAL_SEARCH, encoding="utf-8")
    with pytest.raises(ProfileError):
        load_profile(p, s)


def test_profile_skills(tmp_path):
    p, s = _make_profile_files(tmp_path)
    profile = load_profile(p, s)
    all_skills = profile.all_skills
    assert "Python" in all_skills
    assert "React" in all_skills
    assert "Docker" in all_skills


def test_profile_search_config(tmp_path):
    p, s = _make_profile_files(tmp_path)
    profile = load_profile(p, s)
    assert profile.min_match_score == 40
    assert profile.date_posted_days == 14
    assert "United Kingdom" in profile.preferred_locations.get("countries", [])


def test_profile_is_configured_false(tmp_path):
    p = tmp_path / "candidate_profile.json"
    p.write_text(json.dumps({"personal": {"name": ""}}), encoding="utf-8")
    assert not profile_is_configured(p)


def test_profile_is_configured_true(tmp_path):
    p = tmp_path / "candidate_profile.json"
    p.write_text(json.dumps(MINIMAL_PROFILE), encoding="utf-8")
    assert profile_is_configured(p)


def test_extract_skills_from_cv_text():
    text = "Experience with Python, React, and PostgreSQL. Familiar with Docker and AWS."
    skills = extract_skills_from_cv_text(text)
    assert "Python" in skills
    assert "React" in skills
    assert "PostgreSQL" in skills
    assert "Docker" in skills


def test_matching_weights_sum(tmp_path):
    p, s = _make_profile_files(tmp_path)
    profile = load_profile(p, s)
    weights = profile.matching_weights
    total = sum(weights.values())
    assert abs(total - 1.0) < 0.01, f"Weights should sum to 1.0, got {total}"
