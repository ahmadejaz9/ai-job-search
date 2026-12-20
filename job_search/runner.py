"""
job_search/runner.py — Standalone end-to-end job search runner.

Runs without Claude Code or any LLM.

Steps:
  1. Load candidate profile
  2. Identify enabled platforms
  3. Run job searches
  4. Normalize + deduplicate results
  5. Run rule-based matching (optional AI enhancement)
  6. Save to seen_jobs.json (compatible with /scrape dedup)
  7. Save matching jobs to local Excel file (job_listings.xlsx)
  8. Return summary
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class RunSummary:
    started_at: str = ""
    finished_at: str = ""
    platforms_used: list[str] = field(default_factory=list)
    total_found: int = 0
    after_dedup: int = 0
    matched: int = 0
    saved_to_excel: int = 0
    errors: list[str] = field(default_factory=list)
    top_matches: list[dict] = field(default_factory=list)
    excel_file: str = ""

    def print(self) -> None:
        print(f"\n{'='*55}")
        print(f"  Job Search Run — {self.started_at}")
        print(f"{'='*55}")
        print(f"  Platforms:      {', '.join(self.platforms_used) or 'none'}")
        print(f"  Jobs found:     {self.total_found}")
        print(f"  After dedup:    {self.after_dedup}")
        print(f"  Matched:        {self.matched}")
        print(f"  Saved to Excel: {self.saved_to_excel}")
        if self.excel_file:
            print(f"  Excel file:     {self.excel_file}")
        if self.errors:
            print(f"  Errors:")
            for e in self.errors:
                print(f"    ⚠  {e}")
        print()
        if self.top_matches:
            print(f"  Top matches:")
            for i, m in enumerate(self.top_matches[:5], 1):
                print(
                    f"  {i}. [{m.get('match_percentage', 0):>3}%] "
                    f"{m.get('title', '')} @ {m.get('company', '')} — {m.get('verdict', '')}"
                )
                if m.get("url"):
                    print(f"       {m['url']}")
        print(f"{'='*55}\n")


class StandaloneRunner:
    """
    End-to-end standalone job search. No Claude, no LLM required.
    Saves results to job_listings.xlsx locally.
    """

    def __init__(
        self,
        profile=None,
        platform_manager=None,
        ai_provider=None,
    ):
        self._profile = profile
        self._platform_manager = platform_manager
        self._ai_provider = ai_provider

    def _get_profile(self):
        if self._profile is None:
            from .profile import load_profile
            self._profile = load_profile()
        return self._profile

    def _get_platform_manager(self):
        if self._platform_manager is None:
            from .platforms.manager import PlatformManager
            self._platform_manager = PlatformManager()
        return self._platform_manager

    def _get_ai(self):
        if self._ai_provider is None:
            from .ai_provider import AIProvider
            self._ai_provider = AIProvider(self._get_profile())
        return self._ai_provider

    def run(
        self,
        roles: list[str] | None = None,
        locations: list[str] | None = None,
        min_score: int | None = None,
        limit_per_platform: int = 50,
        skip_dedup: bool = False,
        dry_run: bool = False,
    ) -> RunSummary:
        """
        Execute a full job search run.

        Args:
            roles:               Override target roles (default: from job_search.yaml)
            locations:           Override locations (default: from job_search.yaml)
            min_score:           Minimum match % to save (default: from job_search.yaml)
            limit_per_platform:  Max results per platform per search
            skip_dedup:          Don't filter against seen_jobs.json
            dry_run:             Search and match but don't save anything

        Returns:
            RunSummary with stats and top matches
        """
        summary = RunSummary()
        summary.started_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

        # --- Load profile ---
        try:
            profile = self._get_profile()
        except Exception as exc:
            summary.errors.append(f"Profile load failed: {exc}")
            summary.finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            return summary

        # --- Search ---
        from .search_engine import SearchEngine
        manager = self._get_platform_manager()
        adapters = manager.get_adapters()
        summary.platforms_used = [a.name for a in adapters]
        engine = SearchEngine(profile, manager)

        try:
            listings = engine.run(
                roles=roles,
                locations=locations,
                limit_per_platform=limit_per_platform,
                skip_dedup=skip_dedup,
            )
        except Exception as exc:
            summary.errors.append(f"Search failed: {exc}")
            summary.finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            return summary

        summary.total_found = len(listings)
        summary.after_dedup = len(listings)

        if not listings:
            logger.info("No new jobs found after deduplication")
            summary.finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            return summary

        # --- Match ---
        from .matcher import RuleBasedMatcher
        matcher = RuleBasedMatcher(profile)
        effective_min_score = min_score if min_score is not None else profile.min_match_score
        match_results = matcher.match_all(listings, min_score=effective_min_score)
        summary.matched = len(match_results)

        # Optional AI enhancement
        ai = self._get_ai()
        result_dicts = []
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        for mr in match_results:
            d = ai.enhance_match(mr.listing, mr)
            d["date_found"] = today
            result_dicts.append(d)

        summary.top_matches = result_dicts

        if dry_run:
            logger.info("Dry run — skipping save")
            summary.finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            return summary

        # --- Save to seen_jobs.json ---
        try:
            engine.save_to_seen_jobs(listings)
        except Exception as exc:
            summary.errors.append(f"Could not save to seen_jobs.json: {exc}")

        # --- Save to local Excel ---
        try:
            from .local_storage import LocalExporter
            exporter = LocalExporter()
            saved = exporter.export(result_dicts, min_score=effective_min_score)
            summary.saved_to_excel = saved
            summary.excel_file = str(exporter.output_file)
        except Exception as exc:
            summary.errors.append(f"Excel save failed: {exc}")

        summary.finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        return summary
