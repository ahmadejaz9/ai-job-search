"""
Lever ATS adapter.
Lever exposes a public posting API per company slug. No auth needed.
Add company slugs to config/platforms.yaml under lever.company_slugs.

API: https://api.lever.co/v0/postings/{company}?mode=json
"""

from __future__ import annotations

import json
import logging
import re
import urllib.request
from datetime import datetime, timezone, timedelta

from .base import JobListing, PlatformAdapter

logger = logging.getLogger(__name__)

API_BASE = "https://api.lever.co/v0/postings"


class LeverAdapter(PlatformAdapter):
    name = "lever"
    rate_limit_per_minute = 20

    def __init__(self, config: dict):
        super().__init__(config)
        self.company_slugs: list[str] = config.get("company_slugs", [])

    def is_available(self) -> bool:
        if not self.company_slugs:
            logger.info(
                "Lever: no company_slugs configured in config/platforms.yaml — skipping. "
                "Add slugs like 'netflix', 'figma', 'notion' to search their job boards."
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
            jobs = self._fetch_postings(slug)
            for job in jobs:
                title = job.get("text", "").strip()
                if not any(kw in title.lower() for kw in role_keywords):
                    continue

                url = job.get("hostedUrl", "").strip()
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)

                job_location = job.get("categories", {}).get("location", "")
                is_remote = "remote" in job_location.lower() or "remote" in title.lower()

                if locations and not is_remote:
                    loc_match = any(
                        loc.lower() in job_location.lower() for loc in locations if loc
                    )
                    if not loc_match and not remote:
                        continue

                date_posted = self._parse_epoch(job.get("createdAt", 0))
                if days and date_posted and not self._within_days(date_posted, days):
                    continue

                description = self._extract_description(job)
                listing = JobListing(
                    title=title,
                    company=slug.replace("-", " ").title(),
                    location=job_location or "See posting",
                    url=url,
                    description=description,
                    date_posted=date_posted,
                    source=self.name,
                    remote=is_remote,
                    employment_type=self.parse_employment_type(
                        job.get("categories", {}).get("commitment", "")
                    ),
                    raw=job,
                )
                listing.required_skills = self.extract_skills(description)
                results.append(listing)

                if len(results) >= limit:
                    return results

        return results

    def _fetch_postings(self, slug: str) -> list[dict]:
        url = f"{API_BASE}/{slug}?mode=json&limit=250"
        try:
            req = urllib.request.Request(
                url,
                headers={"Accept": "application/json", "User-Agent": "job-search-standalone/1.0"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode())
        except Exception as exc:
            logger.warning("Lever fetch failed for slug %r: %s", slug, exc)
            return []

    @staticmethod
    def _extract_description(job: dict) -> str:
        parts = []
        for section in job.get("descriptionBody", {}).get("content", []):
            for item in section.get("content", []):
                text = item.get("text", "")
                if text:
                    parts.append(text)
        raw = job.get("descriptionPlain", "")
        return raw or " ".join(parts)

    @staticmethod
    def _parse_epoch(ms) -> str | None:
        try:
            return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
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
