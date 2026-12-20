"""
job_search/search_engine.py — Orchestrates all enabled platform adapters.

Collects results, deduplicates against existing seen_jobs.json,
and returns normalized JobListing objects ready for matching.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from .platforms.adapters.base import JobListing
from .platforms.manager import PlatformManager
from .profile import CandidateProfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

logger = logging.getLogger(__name__)

STATE_FILE = ROOT / "job_scraper" / "seen_jobs.json"


def _load_seen_jobs() -> dict:
    """Load existing seen_jobs.json. Returns empty dict on missing file."""
    if not STATE_FILE.exists():
        return {}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return data.get("seen", {}) if isinstance(data, dict) else {}
    except Exception as exc:
        logger.warning("Could not load seen_jobs.json: %s", exc)
        return {}


def _make_key(company: str, title: str, url: str) -> str:
    """Use the existing job_key module for deterministic dedup keys."""
    try:
        from job_key import make_key
        return make_key(company, title, url)
    except Exception:
        # Fallback if tools/ not on path
        import re
        import unicodedata
        def slug(s):
            s = unicodedata.normalize("NFC", (s or "").lower())
            s = re.sub(r"[^\w\s-]", "", s)
            return re.sub(r"[\s_-]+", "-", s).strip("-")[:40]
        return f"{slug(company)}_{slug(title)}"


def _is_duplicate(listing: JobListing, seen: dict) -> bool:
    """Return True if this listing already exists in seen_jobs.json."""
    # Check by URL
    url = listing.url.rstrip("/")
    for entry in seen.values():
        if isinstance(entry, dict):
            existing_url = (entry.get("url") or "").rstrip("/")
            if existing_url and existing_url == url:
                return True
    # Check by key
    key = _make_key(listing.company, listing.title, listing.url)
    return key in seen


def _apply_excluded_keywords(listing: JobListing, excluded: list[str]) -> bool:
    """Return True if listing should be excluded due to keywords."""
    if not excluded:
        return False
    text = (listing.title + " " + listing.description).lower()
    return any(kw.lower() in text for kw in excluded)


def _apply_required_keywords(listing: JobListing, required: list[str]) -> bool:
    """Return True if listing passes required keyword filter (or no filter set)."""
    if not required:
        return True
    text = (listing.title + " " + listing.description).lower()
    return any(kw.lower() in text for kw in required)


class SearchEngine:
    """
    Runs job searches across all enabled platforms and deduplicates results.
    Does NOT require Claude Code or any LLM.
    """

    def __init__(
        self,
        profile: CandidateProfile,
        platform_manager: PlatformManager | None = None,
    ):
        self.profile = profile
        self.manager = platform_manager or PlatformManager()

    def run(
        self,
        roles: list[str] | None = None,
        locations: list[str] | None = None,
        limit_per_platform: int = 50,
        skip_dedup: bool = False,
    ) -> list[JobListing]:
        """
        Run search across all enabled platforms.

        Args:
            roles: Override target roles from profile config.
            locations: Override locations from profile config.
            limit_per_platform: Max results per platform.
            skip_dedup: If True, don't check against seen_jobs.json.

        Returns:
            Deduplicated list of new job listings.
        """
        roles = roles or self.profile.target_roles
        if not roles:
            logger.error("No target roles configured. Add them to config/job_search.yaml")
            return []

        loc_config = self.profile.preferred_locations
        if locations is None:
            locations = loc_config.get("countries", []) + loc_config.get("cities", [])
            locations = [l for l in locations if l]

        remote = loc_config.get("remote", True)
        days = self.profile.date_posted_days
        excluded = self.profile.excluded_keywords
        required = self.profile.required_keywords

        adapters = self.manager.get_adapters()
        if not adapters:
            logger.error(
                "No platforms are enabled or available. "
                "Check config/platforms.yaml and your .env credentials."
            )
            return []

        logger.info(
            "Searching %d platform(s) for %d role(s): %s",
            len(adapters),
            len(roles),
            ", ".join(roles),
        )

        # Collect from all platforms
        all_listings: list[JobListing] = []
        seen_urls: set[str] = set()

        for adapter in adapters:
            try:
                logger.info("Searching %s...", adapter.name)
                results = adapter.search(
                    roles=roles,
                    locations=locations,
                    remote=remote,
                    days=days,
                    limit=limit_per_platform,
                )
                new_count = 0
                for listing in results:
                    url = listing.url.rstrip("/")
                    if not url or url in seen_urls:
                        continue
                    seen_urls.add(url)
                    all_listings.append(listing)
                    new_count += 1
                logger.info("  %s: %d result(s)", adapter.name, new_count)
            except Exception as exc:
                logger.error("Platform %s failed: %s", adapter.name, exc)

        logger.info("Total collected before dedup: %d", len(all_listings))

        # Apply keyword filters
        filtered = []
        for listing in all_listings:
            if _apply_excluded_keywords(listing, excluded):
                logger.debug("Excluded by keyword: %s at %s", listing.title, listing.company)
                continue
            if not _apply_required_keywords(listing, required):
                logger.debug("Missing required keyword: %s at %s", listing.title, listing.company)
                continue
            filtered.append(listing)

        # Dedup against seen_jobs.json
        if skip_dedup:
            new_listings = filtered
        else:
            seen = _load_seen_jobs()
            new_listings = [l for l in filtered if not _is_duplicate(l, seen)]

        logger.info(
            "After dedup: %d new listing(s) (filtered %d duplicates)",
            len(new_listings),
            len(filtered) - len(new_listings),
        )
        return new_listings

    def save_to_seen_jobs(self, listings: list[JobListing]) -> int:
        """
        Save new listings to job_scraper/seen_jobs.json using the existing schema.
        Returns count of saved entries.
        """
        STATE_FILE.parent.mkdir(exist_ok=True)

        # Load existing
        if STATE_FILE.exists():
            try:
                data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                seen = data.get("seen", {}) if isinstance(data, dict) else {}
            except Exception:
                seen = {}
        else:
            seen = {}

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        saved = 0

        for listing in listings:
            key = _make_key(listing.company, listing.title, listing.url)
            if key in seen:
                continue
            seen[key] = {
                "title": listing.title,
                "company": listing.company,
                "url": listing.url,
                "location": listing.location,
                "first_seen": today,
                "posted_date": listing.date_posted,
                "employment_type": listing.employment_type,
                "fit": None,
                "status": "new",
                "portal": listing.source,
                "source": "standalone",
                "salary": listing.salary,
                "description_snippet": listing.description[:500] if listing.description else "",
            }
            saved += 1

        # Write atomically
        import tempfile
        import os
        payload = json.dumps({"seen": seen}, ensure_ascii=False, indent=2)
        fd, tmp = tempfile.mkstemp(dir=STATE_FILE.parent, suffix=".tmp")
        try:
            os.write(fd, payload.encode("utf-8"))
            os.close(fd)
            os.replace(tmp, STATE_FILE)
        except Exception:
            os.close(fd)
            try:
                os.unlink(tmp)
            except Exception:
                pass
            raise

        logger.info("Saved %d new listing(s) to %s", saved, STATE_FILE)
        return saved
