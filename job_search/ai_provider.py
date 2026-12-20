"""
job_search/ai_provider.py — Optional AI enhancement layer.

AI is DISABLED by default. Set AI_ENABLED=true in .env to enable.
Supported providers: anthropic (Claude API).

When AI is disabled or unavailable, all calls fall back to the
rule-based matcher transparently — callers never need to check.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from .platforms.adapters.base import JobListing
from .profile import CandidateProfile

logger = logging.getLogger(__name__)


def _is_enabled() -> bool:
    return os.environ.get("AI_ENABLED", "false").lower() == "true"


def _get_provider() -> str:
    return os.environ.get("AI_PROVIDER", "none").lower()


class AIProvider:
    """
    Optional AI enhancement. Falls back to rule-based scoring when disabled.
    """

    def __init__(self, profile: CandidateProfile):
        self.profile = profile
        self.enabled = _is_enabled()
        self.provider = _get_provider()
        self._client = None

        if self.enabled:
            self._init_provider()

    def _init_provider(self) -> None:
        if self.provider == "anthropic":
            self._init_anthropic()
        elif self.provider in ("none", ""):
            logger.info("AI_ENABLED=true but AI_PROVIDER=none — using rule-based matching")
            self.enabled = False
        else:
            logger.warning("Unknown AI_PROVIDER %r — disabling AI", self.provider)
            self.enabled = False

    def _init_anthropic(self) -> None:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key:
            logger.warning(
                "AI_ENABLED=true and AI_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set. "
                "Falling back to rule-based matching."
            )
            self.enabled = False
            return
        try:
            import anthropic  # type: ignore
            self._client = anthropic.Anthropic(api_key=api_key)
            logger.info("Anthropic Claude API ready")
        except ImportError:
            logger.warning(
                "anthropic package not installed. Run: pip install anthropic\n"
                "Falling back to rule-based matching."
            )
            self.enabled = False

    def enhance_match(
        self,
        listing: JobListing,
        rule_based_result: "Any",
    ) -> dict[str, Any]:
        """
        If AI is enabled, return enhanced analysis.
        Otherwise return the rule-based result as-is.
        """
        if not self.enabled:
            return rule_based_result.to_dict()

        if self.provider == "anthropic":
            try:
                return self._anthropic_enhance(listing, rule_based_result)
            except Exception as exc:
                logger.warning("Claude API call failed (%s) — using rule-based result", exc)
                return rule_based_result.to_dict()

        return rule_based_result.to_dict()

    def _anthropic_enhance(self, listing: JobListing, rule_result: "Any") -> dict[str, Any]:
        """Call Claude API to semantically evaluate a job against the profile."""
        import anthropic  # type: ignore

        profile_summary = f"""
Candidate: {self.profile.name}
Years experience: {self.profile.years_of_experience}
Primary skills: {', '.join(self.profile.primary_skills)}
Secondary skills: {', '.join(self.profile.secondary_skills)}
Target roles: {', '.join(self.profile.target_roles)}
""".strip()

        prompt = f"""You are evaluating a job against a candidate profile.

CANDIDATE PROFILE:
{profile_summary}

JOB:
Title: {listing.title}
Company: {listing.company}
Location: {listing.location}
Description: {listing.description[:2000]}

RULE-BASED SCORE: {rule_result.score}/100 ({rule_result.verdict})
Matching skills: {', '.join(rule_result.matching_skills)}
Missing skills: {', '.join(rule_result.missing_skills)}

Provide a brief semantic analysis. Return ONLY valid JSON:
{{
  "semantic_score_adjustment": <integer -20 to +20>,
  "transferable_skills": ["skill1", "skill2"],
  "key_insight": "<one sentence insight>",
  "recommendation": "apply" | "consider" | "skip"
}}"""

        message = self._client.messages.create(
            model="claude-haiku-3-5-20241022",
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )

        try:
            ai_data = json.loads(message.content[0].text)
        except (json.JSONDecodeError, IndexError, KeyError):
            return rule_result.to_dict()

        # Merge AI analysis into the rule-based result
        result_dict = rule_result.to_dict()
        adjustment = max(-20, min(20, int(ai_data.get("semantic_score_adjustment", 0))))
        new_score = max(0, min(100, rule_result.score + adjustment))

        result_dict["match_percentage"] = new_score
        result_dict["ai_enhanced"] = True
        result_dict["ai_insight"] = ai_data.get("key_insight", "")
        result_dict["ai_recommendation"] = ai_data.get("recommendation", "")
        result_dict["transferable_skills"] = ai_data.get("transferable_skills", [])

        # Recompute verdict after adjustment
        from .matcher import _band
        result_dict["verdict"] = _band(new_score)

        return result_dict

    @staticmethod
    def status() -> str:
        enabled = _is_enabled()
        provider = _get_provider()
        if not enabled:
            return "AI: disabled (rule-based matching active)"
        return f"AI: enabled — provider={provider}"
