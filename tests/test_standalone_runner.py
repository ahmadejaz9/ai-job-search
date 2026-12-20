"""Tests for the standalone runner and local storage."""

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from job_search.platforms.adapters.base import JobListing
from job_search.runner import StandaloneRunner, RunSummary
from job_search.local_storage import LocalExporter, COLUMNS
from job_search.profile import CandidateProfile


# --- Fixtures ---

PROFILE_DATA = {
    "_version": "1.0.0",
    "personal": {"name": "Test User", "email": "t@t.com", "location": {"city": "London", "country": "UK", "timezone": ""}},
    "professional_summary": "Developer",
    "work_experience": [],
    "education": [],
    "skills": {"primary": ["Python", "React"], "secondary": ["Docker"], "tools": [], "domain": []},
    "certifications": [],
    "projects": [],
    "languages": [{"language": "English", "level": "Native"}],
    "years_of_experience": 3,
    "cv_file": "",
    "work_authorization": {},
}

SEARCH_DATA = {
    "target_roles": ["Software Engineer"],
    "locations": {"countries": ["UK"], "cities": [], "remote": True, "hybrid": True, "on_site": False},
    "employment_types": ["full_time"],
    "salary": {"min_annual": 0, "currency": "GBP", "include_unspecified": True},
    "matching": {"min_score": 0, "weights": {"technical_skills": 0.30, "experience": 0.25, "seniority": 0.15, "location": 0.10, "employment_type": 0.10, "salary": 0.10}},
    "date_posted_days": 14,
    "keywords": {"required": [], "preferred": [], "excluded": []},
}

SAMPLE_LISTING = JobListing(
    title="Software Engineer",
    company="Acme Corp",
    location="Remote",
    url="https://example.com/job/1",
    description="Python React developer needed. 2+ years experience. Full time.",
    required_skills=["Python", "React"],
    employment_type="full_time",
    salary="60000",
    date_posted="2026-12-01",
    source="remotive",
    remote=True,
)

SAMPLE_RESULT = {
    "title": "Software Engineer",
    "company": "Acme Corp",
    "location": "Remote",
    "url": "https://example.com/job/1",
    "source": "remotive",
    "description": "Python React developer needed.",
    "required_skills": ["Python", "React"],
    "matching_skills": ["Python", "React"],
    "missing_skills": [],
    "experience_required": "2+ years",
    "employment_type": "full_time",
    "salary": "60000",
    "match_percentage": 72,
    "verdict": "Good Fit",
    "match_explanation": "Strong match",
    "date_posted": "2026-12-01",
    "date_found": "2026-12-15",
    "application_status": "New",
}


# --- RunSummary tests ---

def test_run_summary_defaults():
    s = RunSummary()
    assert s.total_found == 0
    assert s.matched == 0
    assert s.saved_to_excel == 0
    assert s.errors == []
    assert s.top_matches == []


def test_run_summary_print(capsys):
    s = RunSummary(
        started_at="2026-12-15 10:00 UTC",
        platforms_used=["remotive"],
        total_found=5,
        after_dedup=4,
        matched=2,
        saved_to_excel=2,
        excel_file="job_listings.xlsx",
        top_matches=[SAMPLE_RESULT],
    )
    s.print()
    captured = capsys.readouterr()
    assert "remotive" in captured.out
    assert "5" in captured.out
    assert "2" in captured.out
    assert "Software Engineer" in captured.out


# --- StandaloneRunner tests ---

def test_runner_dry_run_no_save(tmp_path):
    """Dry run should not create any files."""
    profile = CandidateProfile(PROFILE_DATA, SEARCH_DATA)
    mock_manager = MagicMock()
    mock_adapter = MagicMock()
    mock_adapter.name = "test"
    mock_adapter.search.return_value = [SAMPLE_LISTING]
    mock_manager.get_adapters.return_value = [mock_adapter]

    runner = StandaloneRunner(profile=profile, platform_manager=mock_manager)
    summary = runner.run(dry_run=True, skip_dedup=True)

    assert summary.total_found == 1
    assert summary.matched >= 0
    assert summary.saved_to_excel == 0  # dry run — nothing saved
    seen_file = ROOT / "job_scraper" / "seen_jobs_test.json"
    assert not seen_file.exists()


def test_runner_profile_error():
    """Runner should handle missing profile gracefully."""
    from job_search.profile import ProfileError
    mock_profile_loader = MagicMock(side_effect=ProfileError("Profile not found"))

    runner = StandaloneRunner()
    with patch("job_search.runner.StandaloneRunner._get_profile", side_effect=ProfileError("Profile not found")):
        summary = runner.run()
    assert len(summary.errors) > 0


def test_runner_no_platforms():
    """Runner should handle no platforms gracefully."""
    profile = CandidateProfile(PROFILE_DATA, SEARCH_DATA)
    mock_manager = MagicMock()
    mock_manager.get_adapters.return_value = []

    runner = StandaloneRunner(profile=profile, platform_manager=mock_manager)
    summary = runner.run(dry_run=True, skip_dedup=True)

    assert summary.total_found == 0
    assert summary.matched == 0


def test_runner_platform_failure_continues():
    """A failing platform should not stop the whole run."""
    profile = CandidateProfile(PROFILE_DATA, SEARCH_DATA)

    mock_manager = MagicMock()
    good_adapter = MagicMock()
    good_adapter.name = "good"
    good_adapter.search.return_value = [SAMPLE_LISTING]

    bad_adapter = MagicMock()
    bad_adapter.name = "bad"
    bad_adapter.search.side_effect = Exception("Network error")

    mock_manager.get_adapters.return_value = [bad_adapter, good_adapter]

    runner = StandaloneRunner(profile=profile, platform_manager=mock_manager)
    summary = runner.run(dry_run=True, skip_dedup=True)

    # Good adapter results should still come through
    assert summary.total_found >= 1


# --- LocalExporter tests ---

def test_local_exporter_creates_file(tmp_path):
    exporter = LocalExporter(output_file=tmp_path / "jobs.xlsx")
    saved = exporter.export([SAMPLE_RESULT])
    assert saved == 1
    assert (tmp_path / "jobs.xlsx").exists()


def test_local_exporter_no_duplicates(tmp_path):
    exporter = LocalExporter(output_file=tmp_path / "jobs.xlsx")
    exporter.export([SAMPLE_RESULT])
    saved_again = exporter.export([SAMPLE_RESULT])  # same URL
    assert saved_again == 0  # already exists


def test_local_exporter_min_score_filter(tmp_path):
    exporter = LocalExporter(output_file=tmp_path / "jobs.xlsx")
    low_score = {**SAMPLE_RESULT, "url": "https://example.com/job/2", "match_percentage": 20}
    saved = exporter.export([low_score], min_score=50)
    assert saved == 0  # score 20 < min 50


def test_local_exporter_read_all(tmp_path):
    exporter = LocalExporter(output_file=tmp_path / "jobs.xlsx")
    exporter.export([SAMPLE_RESULT])
    rows = exporter.read_all()
    assert len(rows) == 1
    assert rows[0].get("Job Title") == "Software Engineer"
    assert rows[0].get("Company") == "Acme Corp"


def test_local_exporter_columns(tmp_path):
    exporter = LocalExporter(output_file=tmp_path / "jobs.xlsx")
    exporter.export([SAMPLE_RESULT])
    rows = exporter.read_all()
    for col in ["Job Title", "Company", "Job URL", "Match Percentage", "Application Status"]:
        assert col in rows[0], f"Missing column: {col}"


def test_local_exporter_url_is_saved(tmp_path):
    exporter = LocalExporter(output_file=tmp_path / "jobs.xlsx")
    exporter.export([SAMPLE_RESULT])
    rows = exporter.read_all()
    assert rows[0].get("Job URL") == "https://example.com/job/1"


def test_local_exporter_multiple_results(tmp_path):
    exporter = LocalExporter(output_file=tmp_path / "jobs.xlsx")
    results = [
        {**SAMPLE_RESULT, "url": f"https://example.com/job/{i}", "title": f"Job {i}"}
        for i in range(5)
    ]
    saved = exporter.export(results)
    assert saved == 5
    assert len(exporter.read_all()) == 5
