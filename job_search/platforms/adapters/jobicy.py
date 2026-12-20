"""
Jobicy adapter — https://jobicy.com/api
Completely free, no key required. Remote jobs focused.
API docs: https://jobi.cy/apidocs
"""

from __future__ import annotations

import json
import logging
import re
import urllib.request
import urllib.parse
from datetime import datetime, timezone, timedelta

from .base import JobListing, PlatformAdapter

logger = logging.getLogger(__name__)

API_URL = "https://jobicy.com/api/v2/remote-jobs"


class JobicyAdapter(PlatformAdapter):
    name = "jobicy"
    rate_limit_per_minute = 10

    def is_available(self) -> bool:
        return True  # completely free, no key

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

                date_posted = self._parse_date(job.get("pubDate", ""))
                if days and date_posted and not self._within_days(date_posted, days):
                    continue

                description = re.sub(r"<[^>]+>", " ", job.get("jobDescription", "")).strip()
                employment_type = self.parse_employment_type(
                    " ".join(job.get("jobType", []))
                )

                listing = JobListing(
                    title=job.get("jobTitle", "").strip(),
                    company=job.get("companyName", "").strip(),
                    location=job.get("jobGeo", "Worldwide"),
                    url=url,
                    description=description,
                    salary=job.get("annualSalaryMin", "") or "",
                    date_posted=date_posted,
                    source=self.name,
                    remote=True,
                    employment_type=employment_type,
                    raw=job,
                )
                listing.required_skills = self.extract_skills(description)
                results.append(listing)

            if len(results) >= limit:
                break

        return results

    def _fetch(self, query: str, limit: int = 50) -> list[dict]:
        # Try tag-based search first, fall back to general listing
        params = {
            "count": min(limit, 50),
            "tag": query.lower().replace(" ", "-"),
        }
        url = f"{API_URL}?{urllib.parse.urlencode(params)}"
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "job-search-standalone/1.0",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
                jobs = data.get("jobs", [])
                # If tag search returns nothing, try the unified endpoint
                if not jobs:
                    return self._fetch_unified(query, limit)
                return jobs
        except Exception as exc:
            logger.warning("Jobicy fetch failed for %r: %s", query, exc)
            return self._fetch_unified(query, limit)

    def _fetch_unified(self, query: str, limit: int = 50) -> list[dict]:
        """Fallback to Jobicy unified endpoint and filter client-side."""
        url = f"https://jobicy.com/api/jobs?count={min(limit, 50)}"
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "job-search-standalone/1.0",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
                jobs = data.get("jobs", [])
                # Filter by query keyword
                q = query.lower()
                return [
                    j for j in jobs
                    if q in j.get("jobTitle", "").lower()
                    or q in " ".join(j.get("jobIndustry", [])).lower()
                ]
        except Exception as exc:
            logger.warning("Jobicy unified fetch failed: %s", exc)
            return []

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
