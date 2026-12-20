"""
RemoteOK adapter — https://remoteok.com/api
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

API_URL = "https://remoteok.com/api"


class RemoteOKAdapter(PlatformAdapter):
    name = "remoteok"
    rate_limit_per_minute = 5

    def is_available(self) -> bool:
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
        self._throttle()
        all_jobs = self._fetch_all()
        results: list[JobListing] = []
        seen_urls: set[str] = set()

        role_keywords = [r.lower() for r in roles]

        for job in all_jobs:
            if not isinstance(job, dict) or not job.get("position"):
                continue

            # Filter by role relevance
            title = job.get("position", "")
            tags = " ".join(job.get("tags", []))
            combined = (title + " " + tags).lower()
            if not any(kw.lower() in combined for kw in role_keywords):
                continue

            url = job.get("url", "").strip()
            if not url:
                url = f"https://remoteok.com/remote-jobs/{job.get('id', '')}"
            if url in seen_urls:
                continue
            seen_urls.add(url)

            date_posted = self._parse_epoch(job.get("epoch", 0))
            if days and date_posted and not self._within_days(date_posted, days):
                continue

            description = job.get("description", "")
            listing = JobListing(
                title=title,
                company=job.get("company", "").strip(),
                location="Remote",
                url=url,
                description=description,
                salary=job.get("salary", ""),
                date_posted=date_posted,
                source=self.name,
                remote=True,
                employment_type="full_time",
                raw=job,
            )
            listing.required_skills = self.extract_skills(description + " " + tags)
            results.append(listing)

            if len(results) >= limit:
                break

        return results

    def _fetch_all(self) -> list[dict]:
        try:
            req = urllib.request.Request(
                API_URL,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "job-search-standalone/1.0",
                },
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode())
                # First element is metadata
                return data[1:] if isinstance(data, list) else []
        except Exception as exc:
            logger.warning("RemoteOK fetch failed: %s", exc)
            return []

    @staticmethod
    def _parse_epoch(epoch) -> str | None:
        try:
            return datetime.fromtimestamp(int(epoch), tz=timezone.utc).strftime("%Y-%m-%d")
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
