"""
Adzuna adapter — https://developer.adzuna.com/
Free tier: 250 requests/month. Register at https://developer.adzuna.com/signup
Set ADZUNA_APP_ID and ADZUNA_APP_KEY in .env.
Set ADZUNA_COUNTRY in .env (default: gb). Supported: gb, us, de, fr, au, ca, nl, pl, nz, in, br, za, sg, ru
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

API_BASE = "https://api.adzuna.com/v1/api/jobs"


class AdzunaAdapter(PlatformAdapter):
    name = "adzuna"
    rate_limit_per_minute = 10

    def __init__(self, config: dict):
        super().__init__(config)
        self.app_id = os.environ.get("ADZUNA_APP_ID", "")
        self.app_key = os.environ.get("ADZUNA_APP_KEY", "")
        self.country = os.environ.get("ADZUNA_COUNTRY", "gb")

    def is_available(self) -> bool:
        if not self.app_id or not self.app_key:
            logger.warning(
                "Adzuna: ADZUNA_APP_ID and ADZUNA_APP_KEY not set in .env — skipping. "
                "Get a free key at https://developer.adzuna.com/signup"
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
        search_locations = locations or [""]

        for role in roles:
            for loc in search_locations:
                self._throttle()
                jobs = self._fetch(role, loc, days=days, limit=limit)
                for job in jobs:
                    url = job.get("redirect_url", "").strip()
                    if not url or url in seen_urls:
                        continue
                    seen_urls.add(url)

                    date_posted = self._parse_date(job.get("created", ""))
                    description = job.get("description", "")

                    listing = JobListing(
                        title=job.get("title", "").strip(),
                        company=job.get("company", {}).get("display_name", "").strip(),
                        location=job.get("location", {}).get("display_name", loc).strip(),
                        url=url,
                        description=description,
                        salary=self._format_salary(job),
                        date_posted=date_posted,
                        source=self.name,
                        remote=(remote and "remote" in description.lower()),
                        employment_type=self.parse_employment_type(
                            job.get("contract_type", "") or ""
                        ),
                        raw=job,
                    )
                    listing.required_skills = self.extract_skills(description)
                    results.append(listing)

        return results

    def _fetch(self, query: str, location: str, days: int, limit: int) -> list[dict]:
        params: dict = {
            "app_id": self.app_id,
            "app_key": self.app_key,
            "results_per_page": min(limit, 50),
            "what": query,
            "max_days_old": days or 30,
            "content-type": "application/json",
        }
        if location:
            params["where"] = location

        country = self.country.lower()
        url = f"{API_BASE}/{country}/search/1?{urllib.parse.urlencode(params)}"

        try:
            req = urllib.request.Request(
                url,
                headers={"Accept": "application/json", "User-Agent": "job-search-standalone/1.0"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())
                return data.get("results", [])
        except Exception as exc:
            logger.warning("Adzuna fetch failed for %r / %r: %s", query, location, exc)
            return []

    @staticmethod
    def _parse_date(s: str) -> str | None:
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00")).strftime("%Y-%m-%d")
        except Exception:
            return None

    @staticmethod
    def _format_salary(job: dict) -> str:
        lo = job.get("salary_min")
        hi = job.get("salary_max")
        if lo and hi:
            return f"{lo:,.0f} – {hi:,.0f}"
        if lo:
            return f"{lo:,.0f}+"
        return ""
