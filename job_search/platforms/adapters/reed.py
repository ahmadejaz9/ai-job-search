"""
Reed.co.uk adapter — UK's largest job board.
Free API key from https://www.reed.co.uk/developers/jobseeker

Set REED_API_KEY in .env.

Excellent for UK-based job searches. Covers all industries.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import urllib.request
import urllib.parse
from datetime import datetime, timezone, timedelta

from .base import JobListing, PlatformAdapter

logger = logging.getLogger(__name__)

API_BASE = "https://www.reed.co.uk/api/1.0"


class ReedAdapter(PlatformAdapter):
    name = "reed"
    rate_limit_per_minute = 10

    def __init__(self, config: dict):
        super().__init__(config)
        self.api_key = os.environ.get("REED_API_KEY", "")

    def is_available(self) -> bool:
        if not self.api_key:
            logger.warning(
                "Reed.co.uk: REED_API_KEY not set in .env — skipping.\n"
                "  Get a free key at https://www.reed.co.uk/developers/jobseeker\n"
                "  Then add:  REED_API_KEY=your_key  to .env"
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
        search_locations = locations or ([""] if not remote else [""])

        for role in roles:
            for loc in search_locations:
                self._throttle()
                jobs = self._fetch(role, loc, limit=limit)
                for job in jobs:
                    job_id = job.get("jobId", "")
                    url = job.get("jobUrl", f"https://www.reed.co.uk/jobs/{job_id}").strip()
                    if not url or url in seen_urls:
                        continue
                    seen_urls.add(url)

                    date_posted = self._parse_date(job.get("date", ""))
                    if days and date_posted and not self._within_days(date_posted, days):
                        continue

                    description = job.get("jobDescription", "")
                    salary = self._format_salary(job)

                    listing = JobListing(
                        title=job.get("jobTitle", "").strip(),
                        company=job.get("employerName", "").strip(),
                        location=job.get("locationName", loc).strip(),
                        url=url,
                        description=description,
                        salary=salary,
                        date_posted=date_posted,
                        source=self.name,
                        remote=(
                            job.get("locationName", "").lower() == "remote"
                            or "remote" in job.get("jobTitle", "").lower()
                        ),
                        employment_type=self.parse_employment_type(
                            "full_time" if not job.get("partTime") else "part_time"
                        ),
                        raw=job,
                    )
                    listing.required_skills = self.extract_skills(description)
                    results.append(listing)

                if len(results) >= limit:
                    return results

        return results

    def _fetch(self, keywords: str, location: str, limit: int = 50) -> list[dict]:
        params: dict = {
            "keywords": keywords,
            "resultsToTake": min(limit, 100),
        }
        if location:
            params["locationName"] = location

        url = f"{API_BASE}/search?{urllib.parse.urlencode(params)}"

        # Reed uses HTTP Basic Auth with API key as username, empty password
        credentials = base64.b64encode(f"{self.api_key}:".encode()).decode()
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "Authorization": f"Basic {credentials}",
                    "Accept": "application/json",
                    "User-Agent": "job-search-standalone/1.0",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())
                return data.get("results", [])
        except Exception as exc:
            logger.warning("Reed fetch failed for %r / %r: %s", keywords, location, exc)
            return []

    @staticmethod
    def _parse_date(s: str) -> str | None:
        for fmt in ("%d/%m/%Y", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(s[:19], fmt).strftime("%Y-%m-%d")
            except (ValueError, TypeError):
                continue
        return None

    @staticmethod
    def _format_salary(job: dict) -> str:
        lo = job.get("minimumSalary")
        hi = job.get("maximumSalary")
        currency = "£"
        if lo and hi:
            return f"{currency}{lo:,.0f} – {currency}{hi:,.0f}"
        if lo:
            return f"{currency}{lo:,.0f}+"
        return ""

    @staticmethod
    def _within_days(date_str: str, days: int) -> bool:
        try:
            posted = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            return posted >= cutoff
        except Exception:
            return True
