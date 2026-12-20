"""
Remotive adapter — https://remotive.com/api
Free public API, no key required. Remote jobs only.
"""

from __future__ import annotations

import json
import logging
import urllib.request
import urllib.parse
from datetime import datetime, timezone, timedelta

from .base import JobListing, PlatformAdapter

logger = logging.getLogger(__name__)

API_BASE = "https://remotive.com/api/remote-jobs"


class RemotiveAdapter(PlatformAdapter):
    name = "remotive"
    rate_limit_per_minute = 10

    def is_available(self) -> bool:
        return True  # No credentials needed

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

        for role in roles:
            self._throttle()
            jobs = self._fetch(role, limit=limit)
            for job in jobs:
                url = job.get("url", "").strip()
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)

                date_posted = self._parse_date(job.get("publication_date", ""))
                if days and date_posted and not self._within_days(date_posted, days):
                    continue

                listing = JobListing(
                    title=job.get("title", "").strip(),
                    company=job.get("company_name", "").strip(),
                    location=job.get("candidate_required_location", "Worldwide").strip(),
                    url=url,
                    description=job.get("description", ""),
                    salary=job.get("salary", ""),
                    date_posted=date_posted,
                    source=self.name,
                    remote=True,
                    employment_type=self.parse_employment_type(job.get("job_type", "")),
                    raw=job,
                )
                listing.required_skills = self.extract_skills(listing.description)
                results.append(listing)

        return results

    def _fetch(self, query: str, limit: int = 50) -> list[dict]:
        params = urllib.parse.urlencode({"search": query, "limit": min(limit, 100)})
        url = f"{API_BASE}?{params}"
        try:
            req = urllib.request.Request(
                url,
                headers={"Accept": "application/json", "User-Agent": "job-search-standalone/1.0"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())
                return data.get("jobs", [])
        except Exception as exc:
            logger.warning("Remotive fetch failed for %r: %s", query, exc)
            return []

    @staticmethod
    def _parse_date(s: str) -> str | None:
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(s[:19], fmt).strftime("%Y-%m-%d")
            except (ValueError, TypeError):
                continue
        return None

    @staticmethod
    def _within_days(date_str: str, days: int) -> bool:
        try:
            posted = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            return posted >= cutoff
        except Exception:
            return True  # include if date unknown
