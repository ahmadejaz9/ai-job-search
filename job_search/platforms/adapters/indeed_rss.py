"""
Indeed RSS adapter — uses Indeed's public RSS feed per search query.
No API key required. Rate limit aggressively — Indeed blocks bots.
RSS URL: https://www.indeed.com/rss?q={query}&l={location}&sort=date
"""

from __future__ import annotations

import logging
import re
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime

from .base import JobListing, PlatformAdapter

logger = logging.getLogger(__name__)


class IndeedRSSAdapter(PlatformAdapter):
    name = "indeed_rss"
    rate_limit_per_minute = 3  # Indeed blocks aggressively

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
        results: list[JobListing] = []
        seen_urls: set[str] = set()
        search_locations = locations or (["remote"] if remote else [""])

        for role in roles:
            for loc in search_locations:
                self._throttle()
                items = self._fetch_rss(role, loc)
                for item in items:
                    url = item.get("link", "").strip()
                    if not url or url in seen_urls:
                        continue
                    seen_urls.add(url)

                    date_posted = item.get("date_posted")
                    if days and date_posted and not self._within_days(date_posted, days):
                        continue

                    title = item.get("title", "")
                    description = item.get("description", "")
                    listing = JobListing(
                        title=title,
                        company=item.get("company", ""),
                        location=item.get("location", loc),
                        url=url,
                        description=description,
                        date_posted=date_posted,
                        source=self.name,
                        remote=remote or "remote" in (title + " " + description).lower(),
                        raw=item,
                    )
                    listing.required_skills = self.extract_skills(description)
                    results.append(listing)

                if len(results) >= limit:
                    return results

        return results

    def _fetch_rss(self, query: str, location: str) -> list[dict]:
        params = {"q": query, "sort": "date", "limit": "25"}
        if location:
            params["l"] = location
        url = f"https://www.indeed.com/rss?{urllib.parse.urlencode(params)}"

        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; job-search/1.0)",
                    "Accept": "application/rss+xml, application/xml, text/xml",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                content = resp.read().decode("utf-8", errors="replace")
            return self._parse_rss(content)
        except Exception as exc:
            logger.warning("Indeed RSS fetch failed for %r / %r: %s", query, location, exc)
            return []

    @staticmethod
    def _parse_rss(xml_text: str) -> list[dict]:
        items = []
        try:
            root = ET.fromstring(xml_text)
            ns = {"dc": "http://purl.org/dc/elements/1.1/"}
            for item in root.findall(".//item"):
                title = item.findtext("title") or ""
                link = item.findtext("link") or ""
                desc = item.findtext("description") or ""
                pub_date = item.findtext("pubDate") or ""

                # Strip HTML from description
                desc_clean = re.sub(r"<[^>]+>", " ", desc).strip()

                # Try to extract company from title (format: "Title - Company")
                company = ""
                if " - " in title:
                    parts = title.rsplit(" - ", 1)
                    title = parts[0].strip()
                    company = parts[1].strip()

                # Parse date
                date_posted = None
                try:
                    date_posted = parsedate_to_datetime(pub_date).strftime("%Y-%m-%d")
                except Exception:
                    pass

                items.append({
                    "title": title,
                    "company": company,
                    "link": link,
                    "description": desc_clean,
                    "date_posted": date_posted,
                    "location": "",
                })
        except ET.ParseError as exc:
            logger.warning("Indeed RSS parse error: %s", exc)
        return items

    @staticmethod
    def _within_days(date_str: str, days: int) -> bool:
        try:
            posted = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            return posted >= cutoff
        except Exception:
            return True
