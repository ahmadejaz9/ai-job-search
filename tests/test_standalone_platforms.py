"""Tests for platform adapters (unit-level, no network calls)."""

import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from job_search.platforms.adapters.base import PlatformAdapter, JobListing
from job_search.platforms.adapters.remotive import RemotiveAdapter
from job_search.platforms.adapters.remoteok import RemoteOKAdapter
from job_search.platforms.adapters.greenhouse import GreenhouseAdapter
from job_search.platforms.adapters.lever import LeverAdapter


# --- Base adapter tests ---

def test_extract_skills_python():
    skills = PlatformAdapter.extract_skills("We need Python and Django with PostgreSQL")
    assert "Python" in skills or "python" in [s.lower() for s in skills]


def test_extract_skills_deduplicates():
    skills = PlatformAdapter.extract_skills("Python Python Python React React")
    python_count = sum(1 for s in skills if s.lower() == "python")
    assert python_count == 1


def test_parse_employment_type():
    assert PlatformAdapter.parse_employment_type("Full-time") == "full_time"
    assert PlatformAdapter.parse_employment_type("Part Time") == "part_time"
    assert PlatformAdapter.parse_employment_type("Contract") == "contract"
    assert PlatformAdapter.parse_employment_type("Freelance") == "freelance"
    assert PlatformAdapter.parse_employment_type("") is None
    assert PlatformAdapter.parse_employment_type(None) is None


def test_job_listing_to_dict():
    listing = JobListing(
        title="Dev",
        company="Acme",
        location="London",
        url="https://example.com/1",
        source="test",
    )
    d = listing.to_dict()
    assert d["title"] == "Dev"
    assert d["company"] == "Acme"
    assert d["url"] == "https://example.com/1"
    assert d["source"] == "test"


# --- Remotive adapter ---

def test_remotive_is_available():
    adapter = RemotiveAdapter({})
    assert adapter.is_available() is True


def test_remotive_parse_date():
    assert RemotiveAdapter._parse_date("2024-05-01T10:00:00") == "2024-05-01"
    assert RemotiveAdapter._parse_date("2024-05-01") == "2024-05-01"
    assert RemotiveAdapter._parse_date("invalid") is None
    assert RemotiveAdapter._parse_date("") is None


def test_remotive_search_mocked():
    adapter = RemotiveAdapter({})
    mock_jobs = [
        {
            "title": "Python Developer",
            "company_name": "StartupCo",
            "candidate_required_location": "Worldwide",
            "url": "https://remotive.com/job/123",
            "description": "Python Django role",
            "salary": "70,000 USD",
            "publication_date": "2099-01-01",  # future = within days
            "job_type": "full_time",
        }
    ]
    with patch.object(adapter, "_fetch", return_value=mock_jobs):
        results = adapter.search(["Python Developer"], [])
    assert len(results) == 1
    assert results[0].title == "Python Developer"
    assert results[0].company == "StartupCo"
    assert results[0].remote is True


# --- RemoteOK adapter ---

def test_remoteok_is_available():
    adapter = RemoteOKAdapter({})
    assert adapter.is_available() is True


def test_remoteok_parse_epoch():
    result = RemoteOKAdapter._parse_epoch(1700000000)
    assert result is not None
    assert len(result) == 10  # YYYY-MM-DD


def test_remoteok_search_filters_by_role():
    adapter = RemoteOKAdapter({})
    mock_jobs = [
        {"position": "Python Developer", "company": "ACME", "url": "/job/1", "tags": ["python"], "epoch": 9999999999},
        {"position": "Java Developer", "company": "ACME2", "url": "/job/2", "tags": ["java"], "epoch": 9999999999},
    ]
    with patch.object(adapter, "_fetch_all", return_value=mock_jobs):
        results = adapter.search(["Python"], [])
    titles = [r.title for r in results]
    assert "Python Developer" in titles
    assert "Java Developer" not in titles


# --- Greenhouse adapter ---

def test_greenhouse_unavailable_without_slugs():
    adapter = GreenhouseAdapter({"company_slugs": []})
    assert adapter.is_available() is False


def test_greenhouse_available_with_slugs():
    adapter = GreenhouseAdapter({"company_slugs": ["stripe"]})
    assert adapter.is_available() is True


def test_greenhouse_search_mocked():
    adapter = GreenhouseAdapter({"company_slugs": ["acme"]})
    mock_jobs = [
        {
            "title": "Software Engineer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/123",
            "location": {"name": "Remote"},
            "updated_at": "2099-01-01T00:00:00Z",
            "content": "<p>Python Django job</p>",
        }
    ]
    with patch.object(adapter, "_fetch_jobs", return_value=mock_jobs):
        results = adapter.search(["Software Engineer"], [])
    assert len(results) == 1
    assert results[0].remote is True


# --- Lever adapter ---

def test_lever_unavailable_without_slugs():
    adapter = LeverAdapter({"company_slugs": []})
    assert adapter.is_available() is False


def test_lever_available_with_slugs():
    adapter = LeverAdapter({"company_slugs": ["netflix"]})
    assert adapter.is_available() is True


def test_lever_parse_epoch():
    result = LeverAdapter._parse_epoch(1700000000000)  # milliseconds
    assert result is not None


# --- Platform manager ---

def test_platform_manager_loads_config(tmp_path):
    from job_search.platforms.manager import PlatformManager

    config = tmp_path / "platforms.yaml"
    config.write_text("""
platforms:
  remotive:
    enabled: true
    type: api
  remoteok:
    enabled: false
    type: api
""", encoding="utf-8")

    manager = PlatformManager(config)
    enabled = manager.enabled_platforms()
    assert "remotive" in enabled
    assert "remoteok" not in enabled


def test_platform_manager_get_adapters(tmp_path):
    from job_search.platforms.manager import PlatformManager

    config = tmp_path / "platforms.yaml"
    config.write_text("""
platforms:
  remotive:
    enabled: true
    type: api
""", encoding="utf-8")

    manager = PlatformManager(config)
    adapters = manager.get_adapters()
    assert len(adapters) == 1
    assert adapters[0].name == "remotive"
