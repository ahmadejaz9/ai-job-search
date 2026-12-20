"""
Greenhouse ATS adapter.
Greenhouse exposes a public API for each company's job board.
No authentication needed. Requires company board tokens (slugs).

Usage: add company slugs to config/platforms.yaml under greenhouse.company_slugs
Example slugs: "stripe", "airbnb", "shopify", "discord"

API: https://boards-api.greenhouse.io/v1/boards/{company}/jobs
"""

from __future__ import annotations

import json
import logging
import urllib.request
import urllib.parse
from datetime import datetime, timezone, timedelta

from .base import JobListing, PlatformAdapter

logger = logging.getLogger(__name__)

API_BASE = "https://boards-api.greenhouse.io/v1/boards"


class GreenhouseAdapter(PlatformAdapter):
    name = "greenhouse"
    rate_limit_per_minute = 20

    def __init__(self, config: dict):
        super().__init__(config)
        self.company_slugs: list[str] = config.get("company_slugs", [])

    def is_available(self) -> bool:
        if not self.company_slugs:
            logger.info(
                "Greenhouse: no company_slugs configured in config/platforms.yaml — skipping. "
                "Add slugs like 'stripe', 'shopify', 'discord' to get job listings."
            )
            return False
        return True

    def search(
        self,
        roles: list[str],
        locations: list[str],
        *,
        remote: bool = True,
        days: int = 14,
        limit: int = 50,
    ) -> list[JobListing]:
        results: list[JobListing] = []
        seen_urls: set[str] = set()
        role_keywords = [r.lower() for r in roles]

        for slug in self.company_slugs:
            self._throttle()
            jobs = self._fetch_jobs(slug)
            for job in jobs:
                title = job.get("title", "")
                if not any(kw in title.lower() for kw in role_keywords):
                    # Also check if any location matches
                    pass

                url = job.get("absolute_url", "").strip()
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)

                job_location = job.get("location", {}).get("name", "")
                is_remote = "remote" in job_location.lower()

                # Location filter
                if locations and not is_remote:
                    loc_match = any(
                        loc.lower() in job_location.lower() for loc in locations if loc
                    )
                    if not loc_match and not remote:
                        continue

                date_posted = self._parse_date(job.get("updated_at", ""))
                if days and date_posted and not self._within_days(date_posted, days):
                    continue

                description = self._get_description(job)
                listing = JobListing(
                    title=title.strip(),
                    company=slug.replace("-", " ").title(),
                    location=job_location,
                    url=url,
                    description=description,
                    date_posted=date_posted,
                    source=self.name,
                    remote=is_remote,
                    employment_type="full_time",
                    raw=job,
                )
                listing.required_skills = self.extract_skills(description)
                results.append(listing)

                if len(results) >= limit:
                    return results

        return results

    def _fetch_jobs(self, slug: str) -> list[dict]:
        url = f"{API_BASE}/{slug}/jobs?content=true"
        try:
            req = urllib.request.Request(
                url,
                headers={"Accept": "application/json", "User-Agent": "job-search-standalone/1.0"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())
                return data.get("jobs", [])
        except Exception as exc:
            logger.warning("Greenhouse fetch failed for slug %r: %s", slug, exc)
            return []

    @staticmethod
    def _get_description(job: dict) -> str:
        """Extract text from Greenhouse job content."""
        content = job.get("content", "")
        if content:
            # Strip HTML tags simply
            import re
            return re.sub(r"<[^>]+>", " ", content).strip()
        return ""

    @staticmethod
    def _parse_date(s: str) -> str | None:
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00")).strftime("%Y-%m-%d")
        except Exception:
            return None

    @staticmethod
    def _within_days(date_str: str, days: int) -> bool:
        try:
            posted = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            return posted >= cutoff
        except Exception:
            return True
