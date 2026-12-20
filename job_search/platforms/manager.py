"""
job_search/platforms/manager.py — Platform registry and enable/disable control.

Reads config/platforms.yaml and returns only the adapters that are enabled
and available (credentials present, etc.).
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..platforms.adapters.base import PlatformAdapter

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent.parent
PLATFORMS_FILE = ROOT / "config" / "platforms.yaml"


def _load_yaml(path: Path) -> dict:
    try:
        import yaml
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except ImportError:
        # fall back to the same minimal parser from profile.py
        sys.path.insert(0, str(ROOT / "job_search"))
        from profile import _minimal_yaml_parse
        return _minimal_yaml_parse(path.read_text(encoding="utf-8"))


# Maps platform name → adapter class
_REGISTRY: dict[str, str] = {
    "remotive":    "job_search.platforms.adapters.remotive.RemotiveAdapter",
    "remoteok":    "job_search.platforms.adapters.remoteok.RemoteOKAdapter",
    "adzuna":      "job_search.platforms.adapters.adzuna.AdzunaAdapter",
    "greenhouse":  "job_search.platforms.adapters.greenhouse.GreenhouseAdapter",
    "lever":       "job_search.platforms.adapters.lever.LeverAdapter",
    "indeed_rss":  "job_search.platforms.adapters.indeed_rss.IndeedRSSAdapter",
    "wellfound":   "job_search.platforms.adapters.wellfound.WellfoundAdapter",
    "google_jobs": "job_search.platforms.adapters.google_jobs.GoogleJobsAdapter",
    "jobicy":      "job_search.platforms.adapters.jobicy.JobicyAdapter",
    "reed":        "job_search.platforms.adapters.reed.ReedAdapter",
    "themuse":     "job_search.platforms.adapters.themuse.TheMuseAdapter",
}


def _import_class(dotted: str):
    module_path, _, class_name = dotted.rpartition(".")
    import importlib
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


class PlatformManager:
    """Loads platform configuration and returns ready-to-use adapters."""

    def __init__(self, config_path: Path = PLATFORMS_FILE):
        self._config = _load_yaml(config_path).get("platforms", {})

    def enabled_platforms(self) -> list[str]:
        """Return names of all enabled platforms."""
        return [
            name
            for name, cfg in self._config.items()
            if isinstance(cfg, dict) and cfg.get("enabled", False)
        ]

    def get_adapters(self) -> list["PlatformAdapter"]:
        """Return instantiated, available adapters for all enabled platforms."""
        adapters = []
        for name in self.enabled_platforms():
            if name not in _REGISTRY:
                logger.warning("Platform %r has no adapter implementation — skipping.", name)
                continue
            cfg = self._config[name]
            try:
                cls = _import_class(_REGISTRY[name])
                adapter = cls(cfg)
                if adapter.is_available():
                    adapters.append(adapter)
                    logger.info("Platform enabled: %s", name)
                else:
                    logger.info("Platform skipped (not available): %s", name)
            except Exception as exc:
                logger.warning("Failed to load adapter for %r: %s", name, exc)
        return adapters

    def status_table(self) -> str:
        """Return a human-readable platform status table."""
        lines = [
            f"{'Platform':<20} {'Enabled':<10} {'Status'}",
            "-" * 55,
        ]
        for name, cfg in self._config.items():
            if not isinstance(cfg, dict):
                continue
            enabled = cfg.get("enabled", False)
            has_adapter = name in _REGISTRY
            if not has_adapter:
                status = "No adapter"
            elif enabled:
                try:
                    cls = _import_class(_REGISTRY[name])
                    adapter = cls(cfg)
                    if adapter.is_available():
                        status = "Ready"
                    else:
                        # Give a helpful reason instead of "Missing credentials"
                        if name in ("greenhouse", "lever"):
                            status = "Need company_slugs in platforms.yaml"
                        elif name in ("adzuna",):
                            status = "Need ADZUNA_APP_ID + ADZUNA_APP_KEY in .env"
                        elif name == "google_jobs":
                            status = "Need SERPAPI_KEY in .env"
                        elif name == "reed":
                            status = "Need REED_API_KEY in .env"
                        else:
                            status = "Missing credentials"
                except Exception as exc:
                    status = f"Error: {exc}"
            else:
                status = "Disabled"
            lines.append(f"{name:<20} {'Yes' if enabled else 'No':<10} {status}")
        return "\n".join(lines)
