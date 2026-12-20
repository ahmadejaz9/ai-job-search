"""
Google Jobs adapter via SerpAPI.
Free tier: 100 searches/month. Register at https://serpapi.com/users/sign_up

Set SERPAPI_KEY in .env.

Google Jobs aggregates listings from LinkedIn, Indeed, Glassdoor, company sites
and many other sources — it's one of the most comprehensive sources available.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.request
import urllib.parse
from datetime import datetime, timezone, timedelta

from .base import JobListing, PlatformAdapter

logger = logging.getLogger(__name__)

API_URL = "https://serpapi.com/search.json"


class GoogleJobsAdapter(PlatformAdapter):
    name = "google_jobs"
    rate_limit_per_minute = 10

    def __init__(self, config: dict):
        super().__init__(config)
        self.api_key = os.environ.get("SERPAPI_KEY", "")
        self.country = config.get("country", "us")
        self.language = config.get("language", "en")

    def is_available(self) -> bool:
        if not self.api_key:
            logger.warning(
                "Google Jobs: SERPAPI_KEY not set in .env — skipping.\n"
                "  Get a free key (100 searches/month) at https://serpapi.com/users/sign_up\n"
                "  Then add:  SERPAPI_KEY=your_key  to .env"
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
        search_locations = locations or ([""] if remote else [""])

        for role in roles:
            for loc in search_locations:
                self._throttle()
                # Build query — Google Jobs understands natural language
                query = role
                if loc:
                    query += f" {loc}"
                if remote and not loc:
                    query += " remote"

                jobs = self._fetch(query, days=days)
                for job in jobs:
                    url = job.get("apply_link", "") or job.get("job_link", "")
                    # Use job_id as fallback key
                    if not url:
                        job_id = job.get("job_id", "")
                        url = f"https://www.google.com/search?q={urllib.parse.quote(role)}&job_id={job_id}"
                    url = url.strip()
                    if not url or url in seen_urls:
                        continue
                    seen_urls.add(url)

                    # Extract apply link from extensions
                    apply_options = job.get("apply_options", [])
                    if apply_options and isinstance(apply_options, list):
                        direct = next(
                            (o.get("link") for o in apply_options if o.get("link")),
                            None
                        )
                        if direct:
                            url = direct

                    date_posted = self._parse_posted_at(job.get("detected_extensions", {}).get("posted_at", ""))

                    description = job.get("description", "")
                    extensions = job.get("detected_extensions", {})
                    schedule = extensions.get("schedule_type", "")
                    salary_from = extensions.get("salary", "")

                    listing = JobListing(
                        title=job.get("title", "").strip(),
                        company=job.get("company_name", "").strip(),
                        location=job.get("location", loc).strip(),
                        url=url,
                        description=description,
                        salary=salary_from,
                        date_posted=date_posted,
                        source=self.name,
                        remote=(
                            "remote" in job.get("location", "").lower()
                            or "remote" in job.get("title", "").lower()
                        ),
                        employment_type=self.parse_employment_type(schedule),
                        raw=job,
                    )
                    listing.required_skills = self.extract_skills(description)
                    results.append(listing)

                if len(results) >= limit:
                    return results

        return results

    def _fetch(self, query: str, days: int = 14) -> list[dict]:
        params = {
            "engine": "google_jobs",
            "q": query,
            "api_key": self.api_key,
            "gl": self.country,
            "hl": self.language,
        }
        # Date filter chip
        if days <= 3:
            params["chips"] = "date_posted:today"
        elif days <= 7:
            params["chips"] = "date_posted:week"
        elif days <= 30:
            params["chips"] = "date_posted:month"

        url = f"{API_URL}?{urllib.parse.urlencode(params)}"
        try:
            req = urllib.request.Request(
                url,
                headers={"Accept": "application/json", "User-Agent": "job-search-standalone/1.0"},
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode())
                return data.get("jobs_results", [])
        except Exception as exc:
            logger.warning("Google Jobs fetch failed for %r: %s", query, exc)
            return []

    @staticmethod
    def _parse_posted_at(text: str) -> str | None:
        """Convert '3 days ago', '1 week ago' etc. to YYYY-MM-DD."""
        if not text:
            return None
        text = text.lower().strip()
        now = datetime.now(timezone.utc)
        try:
            if "today" in text or "just posted" in text or "hour" in text:
                return now.strftime("%Y-%m-%d")
            if "yesterday" in text:
                return (now - timedelta(days=1)).strftime("%Y-%m-%d")
            if "day" in text:
                n = int(''.join(filter(str.isdigit, text)) or "1")
                return (now - timedelta(days=n)).strftime("%Y-%m-%d")
            if "week" in text:
                n = int(''.join(filter(str.isdigit, text)) or "1")
                return (now - timedelta(weeks=n)).strftime("%Y-%m-%d")
            if "month" in text:
                n = int(''.join(filter(str.isdigit, text)) or "1")
                return (now - timedelta(days=n * 30)).strftime("%Y-%m-%d")
        except Exception:
            pass
        return None
