"""
Wellfound (AngelList Talent) adapter.
Wellfound requires login for full job details. This adapter accesses
their public search endpoint which returns limited data without authentication.

NOTE: Wellfound's public access is limited. If it starts returning empty results,
it means they've restricted public access further. Use with low rate limit.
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


class WellfoundAdapter(PlatformAdapter):
    name = "wellfound"
    rate_limit_per_minute = 3

    def is_available(self) -> bool:
        return True

    def search(
        self,
        roles: list[str],
        locations: list[str],
        *,
        remote: bool = True,
        days: int = 14,
        limit: int = 20,
    ) -> list[JobListing]:
        """
        Wellfound public search. Returns limited results without login.
        Results here come from their public job listing pages.
        """
        results: list[JobListing] = []
        seen_urls: set[str] = set()

        for role in roles:
            self._throttle()
            jobs = self._fetch(role, remote=remote)
            for job in jobs:
                url = job.get("url", "")
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)

                listing = JobListing(
                    title=job.get("title", ""),
                    company=job.get("company", ""),
                    location=job.get("location", "Remote" if remote else ""),
                    url=url,
                    description=job.get("description", ""),
                    salary=job.get("salary", ""),
                    date_posted=job.get("date_posted"),
                    source=self.name,
                    remote=remote,
                    raw=job,
                )
                listing.required_skills = self.extract_skills(listing.description)
                results.append(listing)

                if len(results) >= limit:
                    return results

        return results

    def _fetch(self, role: str, remote: bool = True) -> list[dict]:
        """
        Wellfound doesn't have a documented public API.
        This fetches their public job listings page and extracts data.
        Returns empty if Wellfound restricts access.
        """
        try:
            query = urllib.parse.quote(role)
            location_param = "remote" if remote else ""
            url = f"https://wellfound.com/jobs?role={query}"
            if location_param:
                url += f"&location={location_param}"

            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Accept": "text/html,application/xhtml+xml",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                html = resp.read().decode("utf-8", errors="replace")

            return self._parse_jobs_from_html(html)
        except Exception as exc:
            logger.warning("Wellfound fetch failed for %r: %s", role, exc)
            return []

    @staticmethod
    def _parse_jobs_from_html(html: str) -> list[dict]:
        """
        Parse job listings from Wellfound HTML.
        Wellfound renders jobs in JSON within script tags.
        """
        jobs = []

        # Try to find JSON data in script tags
        json_pattern = re.compile(
            r'<script[^>]*type=["\']application/json["\'][^>]*>(.*?)</script>',
            re.DOTALL,
        )
        for match in json_pattern.finditer(html):
            try:
                data = json.loads(match.group(1))
                # Navigate common Wellfound JSON structures
                if isinstance(data, dict):
                    postings = (
                        data.get("jobListings")
                        or data.get("jobs")
                        or data.get("results")
                        or []
                    )
                    for p in postings:
                        if isinstance(p, dict) and p.get("title"):
                            jobs.append({
                                "title": p.get("title", ""),
                                "company": p.get("company", {}).get("name", "") if isinstance(p.get("company"), dict) else p.get("company", ""),
                                "location": p.get("location", ""),
                                "url": f"https://wellfound.com{p.get('slug', '')}" if p.get("slug") else p.get("url", ""),
                                "description": p.get("description", ""),
                                "salary": p.get("compensation", ""),
                                "date_posted": None,
                            })
            except (json.JSONDecodeError, KeyError):
                continue

        return jobs
