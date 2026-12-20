"""
job_search/google_sheets.py — Google Sheets export and sync.

Configuration (in .env):
  GOOGLE_SHEETS_ID=<spreadsheet ID>
  GOOGLE_SERVICE_ACCOUNT_FILE=.google_service_account.json

The service account JSON file must NEVER be committed to git.
Share the spreadsheet with the service account email (Editor access).

Setup instructions: see README_STANDALONE.md > Google Sheets Setup.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
QUEUE_FILE = ROOT / "job_scraper" / "sheets_export_queue.json"

# Column headers — order matters
SHEET_COLUMNS = [
    "Job Title",
    "Company",
    "Location",
    "Job URL",
    "Source Platform",
    "Job Description",
    "Required Skills",
    "Matching Skills",
    "Missing Skills",
    "Experience Required",
    "Employment Type",
    "Salary",
    "Match Percentage",
    "Match Explanation",
    "Date Posted",
    "Date Found",
    "Application Status",
]


def _get_sheet_id() -> str:
    return os.environ.get("GOOGLE_SHEETS_ID", "")


def _get_service_account_path() -> Path:
    p = os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE", ".google_service_account.json")
    path = Path(p)
    if not path.is_absolute():
        path = ROOT / path
    return path


def _build_service():
    """Build Google Sheets API service. Raises ImportError or FileNotFoundError."""
    sa_path = _get_service_account_path()
    if not sa_path.exists():
        raise FileNotFoundError(
            f"Service account file not found: {sa_path}\n"
            "See README_STANDALONE.md > Google Sheets Setup"
        )
    from google.oauth2.service_account import Credentials  # type: ignore
    from googleapiclient.discovery import build  # type: ignore

    creds = Credentials.from_service_account_file(
        str(sa_path),
        scopes=["https://www.googleapis.com/auth/spreadsheets"],
    )
    return build("sheets", "v4", credentials=creds)


def _result_to_row(result: dict) -> list[str]:
    """Convert a match result dict to a Sheets row (same order as SHEET_COLUMNS)."""
    return [
        str(result.get("title", "")),
        str(result.get("company", "")),
        str(result.get("location", "")),
        str(result.get("url", "")),
        str(result.get("source", "")),
        str(result.get("description", ""))[:500],
        ", ".join(result.get("required_skills", [])),
        ", ".join(result.get("matching_skills", [])),
        ", ".join(result.get("missing_skills", [])),
        str(result.get("experience_required", "")),
        str(result.get("employment_type", "")),
        str(result.get("salary", "")),
        str(result.get("match_percentage", "")),
        str(result.get("match_explanation", "")),
        str(result.get("date_posted", "")),
        str(result.get("date_found", datetime.now(timezone.utc).strftime("%Y-%m-%d"))),
        str(result.get("application_status", "New")),
    ]


def _load_queue() -> list[dict]:
    if not QUEUE_FILE.exists():
        return []
    try:
        return json.loads(QUEUE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_queue(queue: list[dict]) -> None:
    QUEUE_FILE.parent.mkdir(exist_ok=True)
    QUEUE_FILE.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")


def _get_existing_urls(service, sheet_id: str) -> set[str]:
    """Read existing URLs from the sheet to avoid duplicates (column D = Job URL)."""
    try:
        result = (
            service.spreadsheets()
            .values()
            .get(spreadsheetId=sheet_id, range="Sheet1!D:D")
            .execute()
        )
        rows = result.get("values", [])
        return {row[0].strip() for row in rows if row and row[0].strip()}
    except Exception as exc:
        logger.warning("Could not read existing URLs from sheet: %s", exc)
        return set()


def _ensure_header(service, sheet_id: str) -> None:
    """Write header row if Sheet1 is empty."""
    try:
        result = (
            service.spreadsheets()
            .values()
            .get(spreadsheetId=sheet_id, range="Sheet1!A1:Q1")
            .execute()
        )
        if result.get("values"):
            return  # header exists
        service.spreadsheets().values().update(
            spreadsheetId=sheet_id,
            range="Sheet1!A1",
            valueInputOption="RAW",
            body={"values": [SHEET_COLUMNS]},
        ).execute()
        logger.info("Header row written to Google Sheet")
    except Exception as exc:
        logger.warning("Could not write header to sheet: %s", exc)


class GoogleSheetsExporter:
    """Export and sync job match results to Google Sheets."""

    def __init__(self):
        self.sheet_id = _get_sheet_id()
        self._service = None

    @property
    def is_configured(self) -> bool:
        return bool(self.sheet_id) and _get_service_account_path().exists()

    def test_connection(self) -> bool:
        """Test the Google Sheets connection. Returns True on success."""
        if not self.sheet_id:
            print("❌  GOOGLE_SHEETS_ID not set in .env")
            return False

        sa_path = _get_service_account_path()
        if not sa_path.exists():
            print(f"❌  Service account file not found: {sa_path}")
            print("    See README_STANDALONE.md > Google Sheets Setup")
            return False

        try:
            service = _build_service()
            result = (
                service.spreadsheets()
                .get(spreadsheetId=self.sheet_id)
                .execute()
            )
            title = result.get("properties", {}).get("title", "Unknown")
            print(f"✅  Connected to Google Sheet: {title!r}")
            print(f"    Sheet ID: {self.sheet_id}")
            return True
        except ImportError:
            print(
                "❌  Google API packages not installed.\n"
                "    Run: pip install google-auth google-auth-oauthlib "
                "google-auth-httplib2 google-api-python-client"
            )
            return False
        except Exception as exc:
            print(f"❌  Connection failed: {exc}")
            return False

    def export(self, results: list[dict], *, min_score: int = 0) -> tuple[int, int]:
        """
        Export matching results to Google Sheets.

        Returns (exported_count, queued_count).
        queued_count > 0 means some results were queued for retry.
        """
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        candidates = [
            r for r in results if int(r.get("match_percentage", 0)) >= min_score
        ]
        for r in candidates:
            if not r.get("date_found"):
                r["date_found"] = today

        if not self.is_configured:
            # Queue everything
            queue = _load_queue()
            queue.extend(candidates)
            _save_queue(queue)
            logger.info(
                "Google Sheets not configured — %d result(s) queued in %s",
                len(candidates),
                QUEUE_FILE,
            )
            return 0, len(candidates)

        try:
            service = _build_service()
        except (ImportError, FileNotFoundError) as exc:
            logger.warning("Google Sheets unavailable: %s — queueing results", exc)
            queue = _load_queue()
            queue.extend(candidates)
            _save_queue(queue)
            return 0, len(candidates)

        _ensure_header(service, self.sheet_id)
        existing_urls = _get_existing_urls(service, self.sheet_id)

        new_rows = []
        for result in candidates:
            url = result.get("url", "").strip()
            if url in existing_urls:
                logger.debug("Skip duplicate: %s", url)
                continue
            new_rows.append(_result_to_row(result))
            existing_urls.add(url)

        if not new_rows:
            logger.info("No new rows to export (all already in sheet)")
            return 0, 0

        try:
            service.spreadsheets().values().append(
                spreadsheetId=self.sheet_id,
                range="Sheet1!A1",
                valueInputOption="USER_ENTERED",
                insertDataOption="INSERT_ROWS",
                body={"values": new_rows},
            ).execute()
            logger.info("Exported %d row(s) to Google Sheet", len(new_rows))
            return len(new_rows), 0
        except Exception as exc:
            logger.error("Google Sheets export failed: %s", exc)
            # Queue for retry
            to_queue = [
                r for r in candidates
                if r.get("url", "").strip() not in existing_urls
            ]
            queue = _load_queue()
            queue.extend(to_queue)
            _save_queue(queue)
            return 0, len(to_queue)

    def retry_queue(self) -> tuple[int, int]:
        """
        Retry exporting queued results. Returns (exported, still_queued).
        """
        queue = _load_queue()
        if not queue:
            logger.info("Export queue is empty")
            return 0, 0

        exported, newly_queued = self.export(queue)
        if exported > 0:
            # Remove exported items (by URL)
            # We can't tell exactly which exported, so if all succeeded, clear queue
            if newly_queued == 0:
                _save_queue([])
            return exported, 0

        return 0, len(queue)

    @staticmethod
    def queue_size() -> int:
        return len(_load_queue())
