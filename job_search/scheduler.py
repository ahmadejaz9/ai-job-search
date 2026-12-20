"""
job_search/scheduler.py — Automated recurring job search scheduler.

Runs without Claude Code. Prevents overlapping runs via a lock file.
Recovers safely after crashes. Logs everything to logs/job_search.log.

Usage:
  python -m job_search schedule              # run once now
  python -m job_search schedule --daemon     # run continuously
  python -m job_search schedule --interval 6 # every 6 hours (daemon mode)

Windows: schedule with Task Scheduler
Linux:   schedule with cron
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
LOG_FILE = LOG_DIR / "job_search.log"
LOCK_FILE = ROOT / "job_scraper" / "scheduler.lock"
RUN_HISTORY_FILE = ROOT / "job_scraper" / "scheduler_history.json"

DEFAULT_INTERVAL_HOURS = 24

logger = logging.getLogger(__name__)


def setup_logging(verbose: bool = False) -> None:
    """Configure logging to both file and console."""
    LOG_DIR.mkdir(exist_ok=True)
    level = logging.DEBUG if verbose else logging.INFO

    root = logging.getLogger()
    root.setLevel(level)

    # Console handler
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s", "%H:%M:%S"))
    root.addHandler(console)

    # File handler (rotating-ish: cap at 5 MB)
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 5 * 1024 * 1024:
            LOG_FILE.rename(LOG_FILE.with_suffix(".log.1"))
        file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s  %(levelname)-8s  %(name)s  %(message)s")
        )
        root.addHandler(file_handler)
    except Exception as exc:
        logger.warning("Could not set up log file: %s", exc)


class LockError(Exception):
    pass


class SchedulerLock:
    """Prevents overlapping runs via a PID lock file."""

    def __enter__(self):
        LOCK_FILE.parent.mkdir(exist_ok=True)
        if LOCK_FILE.exists():
            try:
                pid = int(LOCK_FILE.read_text().strip())
                # Check if the process is still running
                if _pid_running(pid):
                    raise LockError(
                        f"Another search is already running (PID {pid}). "
                        f"If this is stale, delete {LOCK_FILE} manually."
                    )
                # Stale lock
                logger.warning("Removing stale lock file (PID %d not running)", pid)
                LOCK_FILE.unlink()
            except ValueError:
                LOCK_FILE.unlink()

        LOCK_FILE.write_text(str(os.getpid()))
        return self

    def __exit__(self, *_):
        try:
            LOCK_FILE.unlink()
        except FileNotFoundError:
            pass


def _pid_running(pid: int) -> bool:
    """Check if a PID is running (cross-platform best-effort)."""
    try:
        if sys.platform == "win32":
            import ctypes
            handle = ctypes.windll.kernel32.OpenProcess(1, False, pid)
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        else:
            os.kill(pid, 0)
            return True
    except (OSError, AttributeError):
        return False


def _load_history() -> list[dict]:
    if not RUN_HISTORY_FILE.exists():
        return []
    try:
        return json.loads(RUN_HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_history(history: list[dict]) -> None:
    RUN_HISTORY_FILE.parent.mkdir(exist_ok=True)
    # Keep last 100 runs
    RUN_HISTORY_FILE.write_text(
        json.dumps(history[-100:], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _run_once(
    roles: list[str] | None = None,
    locations: list[str] | None = None,
    min_score: int | None = None,
) -> bool:
    """Execute one search run. Returns True on success."""
    from .runner import StandaloneRunner

    logger.info("Starting job search run")
    runner = StandaloneRunner()

    try:
        summary = runner.run(roles=roles, locations=locations, min_score=min_score)
        summary.print()

        # Save to history
        history = _load_history()
        history.append({
            "started_at": summary.started_at,
            "finished_at": summary.finished_at,
            "total_found": summary.total_found,
            "matched": summary.matched,
            "saved": summary.saved_to_excel,
            "errors": summary.errors,
        })
        _save_history(history)

        return not summary.errors
    except Exception as exc:
        logger.error("Run failed with exception: %s", exc, exc_info=True)
        return False


def run_once(
    roles: list[str] | None = None,
    locations: list[str] | None = None,
    min_score: int | None = None,
) -> int:
    """
    Run one search now. Respects lock to prevent overlaps.
    Returns 0 on success, 1 on error.
    """
    try:
        with SchedulerLock():
            success = _run_once(roles=roles, locations=locations, min_score=min_score)
            return 0 if success else 1
    except LockError as exc:
        logger.error("%s", exc)
        return 1
    except Exception as exc:
        logger.error("Unexpected error: %s", exc, exc_info=True)
        return 1


def run_daemon(
    interval_hours: float = DEFAULT_INTERVAL_HOURS,
    roles: list[str] | None = None,
    locations: list[str] | None = None,
    min_score: int | None = None,
) -> None:
    """
    Run searches continuously at the given interval.
    Ctrl+C to stop.
    """
    logger.info(
        "Scheduler starting — interval: %.1f hour(s). Press Ctrl+C to stop.",
        interval_hours,
    )
    interval_seconds = interval_hours * 3600

    while True:
        run_once(roles=roles, locations=locations, min_score=min_score)
        next_run = datetime.now(timezone.utc)
        logger.info(
            "Next run in %.1f hour(s) at approximately %s UTC",
            interval_hours,
            (next_run.replace(hour=(next_run.hour + int(interval_hours)) % 24)).strftime("%H:%M"),
        )
        try:
            time.sleep(interval_seconds)
        except KeyboardInterrupt:
            logger.info("Scheduler stopped by user")
            break


def print_history(n: int = 10) -> None:
    """Print the last N run history entries."""
    history = _load_history()
    if not history:
        print("No run history found.")
        return
    print(f"\n{'='*55}")
    print(f"  Last {min(n, len(history))} run(s):")
    print(f"{'='*55}")
    for run in history[-n:]:
        status = "✅" if not run.get("errors") else "⚠"
        print(
            f"  {status} {run.get('started_at', '?')}"
            f"  found={run.get('total_found', 0)}"
            f"  matched={run.get('matched', 0)}"
            f"  saved={run.get('saved', 0)}"
        )
        for err in run.get("errors", []):
            print(f"      ⚠  {err}")
    print()
