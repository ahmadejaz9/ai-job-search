"""
The Muse adapter — https://www.themuse.com/api/public/jobs
Free public API, no key required. Focused on company culture & tech jobs.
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

API_URL = "https://www.themuse.com/api/public/jobs"


class TheMuseAdapter(PlatformAdapter):
    name = "themuse"
    rate_limit_per_minute = 10

    def is_available(self) -> bool:
        return True  # free, no key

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

        # The Muse doesn't support free-text keyword search in the public API,
        # but supports category and level filters. Fetch 1 page and filter client-side.
        self._throttle()
        all_jobs = self._fetch_all(pages=1)

        role_keywords = [r.lower() for r in roles]
        loc_lower = [l.lower() for l in locations if l]

        for job in all_jobs:
            title = job.get("name", "")
            if not any(kw in title.lower() for kw in role_keywords):
                continue

            url = job.get("refs", {}).get("landing_page", "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)

            # Location filter
            job_locations = [
                loc.get("name", "") for loc in job.get("locations", [])
            ]
            job_loc_str = ", ".join(job_locations) if job_locations else "Flexible"
            is_remote = any("remote" in l.lower() or "flexible" in l.lower() for l in job_locations)

            if loc_lower and not is_remote:
                if not any(l in jl.lower() for l in loc_lower for jl in job_locations):
                    if not remote:
                        continue

            date_posted = self._parse_date(job.get("publication_date", ""))
            if days and date_posted and not self._within_days(date_posted, days):
                continue

            description = re.sub(r"<[^>]+>", " ", job.get("contents", "")).strip()
            levels = [lv.get("name", "") for lv in job.get("levels", [])]
            categories = [c.get("name", "") for c in job.get("categories", [])]

            listing = JobListing(
                title=title.strip(),
                company=job.get("company", {}).get("name", "").strip(),
                location=job_loc_str,
                url=url,
                description=description,
                salary="",
                date_posted=date_posted,
                source=self.name,
                remote=is_remote,
                employment_type="full_time",
                raw=job,
            )
            listing.required_skills = self.extract_skills(description + " " + " ".join(categories))
            results.append(listing)

            if len(results) >= limit:
                break

        return results

    def _fetch_all(self, pages: int = 3) -> list[dict]:
        all_jobs = []
        for page in range(pages):
            self._throttle()
            jobs = self._fetch_page(page)
            if not jobs:
                break
            all_jobs.extend(jobs)
        return all_jobs

    def _fetch_page(self, page: int = 0) -> list[dict]:
        params = {"page": page, "descending": "true"}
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
                return data.get("results", [])
        except Exception as exc:
            logger.warning("The Muse fetch failed (page %d): %s", page, exc)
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
