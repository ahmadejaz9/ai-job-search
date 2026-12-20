"""
job_search/local_storage.py — Save matching jobs to a local Excel file.

No credentials, no API keys, no internet connection needed.
Output file: job_listings.xlsx in the project root.

Columns match the Google Sheets schema so the file can be uploaded
to any spreadsheet manually if needed.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
XLSX_FILE = ROOT / "job_listings.xlsx"

COLUMNS = [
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
    "Verdict",
    "Match Explanation",
    "Date Posted",
    "Date Found",
    "Application Status",
]

# Column widths (characters)
_WIDTHS = [30, 25, 20, 50, 15, 60, 30, 30, 30, 18, 16, 15, 16, 14, 50, 12, 12, 18]


def _ensure_openpyxl():
    try:
        import openpyxl
        return openpyxl
    except ImportError:
        raise ImportError(
            "openpyxl is not installed.\n"
            "Run:  C:\\Python315\\python.exe -m pip install openpyxl"
        )


def _load_or_create_workbook(path: Path = XLSX_FILE):
    openpyxl = _ensure_openpyxl()
    from openpyxl.styles import Font, PatternFill, Alignment

    if path.exists():
        wb = openpyxl.load_workbook(path)
        ws = wb.active
        return wb, ws

    # Create new workbook with styled header
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Job Listings"
    ws.append(COLUMNS)

    header_fill = PatternFill("solid", fgColor="2A9D8F")
    header_font = Font(bold=True, color="FFFFFF")
    for i, cell in enumerate(ws[1]):
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[cell.column_letter].width = _WIDTHS[i] if i < len(_WIDTHS) else 20

    ws.row_dimensions[1].height = 20
    wb.save(path)
    return wb, ws


def _get_existing_urls(ws) -> set[str]:
    """Read all URLs already in column D (Job URL) to prevent duplicates."""
    urls = set()
    for row in ws.iter_rows(min_row=2, min_col=4, max_col=4, values_only=True):
        if row[0]:
            urls.add(str(row[0]).strip())
    return urls


def _result_to_row(result: dict) -> list:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return [
        str(result.get("title", "")),
        str(result.get("company", "")),
        str(result.get("location", "")),
        str(result.get("url", "")),
        str(result.get("source", "")),
        str(result.get("description", ""))[:300],
        ", ".join(result.get("required_skills", [])),
        ", ".join(result.get("matching_skills", [])),
        ", ".join(result.get("missing_skills", [])),
        str(result.get("experience_required", "")),
        str(result.get("employment_type", "") or ""),
        str(result.get("salary", "")),
        str(result.get("match_percentage", "")),
        str(result.get("verdict", "")),
        str(result.get("match_explanation", "")),
        str(result.get("date_posted", "") or ""),
        str(result.get("date_found", today)),
        str(result.get("application_status", "New")),
    ]


class LocalExporter:
    """Save job match results to a local Excel file."""

    def __init__(self, output_file: Path = XLSX_FILE):
        self.output_file = output_file

    def export(self, results: list[dict], *, min_score: int = 0) -> int:
        """
        Append matching results to the Excel file.
        Skips duplicates by URL.
        Returns count of rows written.
        """
        if not results:
            return 0

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        candidates = [
            r for r in results
            if int(r.get("match_percentage", 0)) >= min_score
        ]
        for r in candidates:
            if not r.get("date_found"):
                r["date_found"] = today

        try:
            wb, ws = _load_or_create_workbook(self.output_file)
        except ImportError as e:
            logger.error("%s", e)
            return 0

        existing_urls = _get_existing_urls(ws)
        written = 0

        for result in candidates:
            url = str(result.get("url", "")).strip()
            if url and url in existing_urls:
                logger.debug("Skip duplicate: %s", url)
                continue

            row = _result_to_row(result)
            ws.append(row)

            row_num = ws.max_row
            url = str(result.get("url", "")).strip()

            # Alternate row background
            fill_color = "F0FAFA" if row_num % 2 == 0 else "FFFFFF"
            from openpyxl.styles import PatternFill, Alignment, Font
            fill = PatternFill("solid", fgColor=fill_color)
            for cell in ws[row_num]:
                cell.fill = fill
                cell.alignment = Alignment(vertical="top", wrap_text=False)

            # Clickable hyperlink in column D (Job URL)
            if url:
                url_cell = ws.cell(row=row_num, column=4)
                url_cell.hyperlink = url
                url_cell.value = url
                url_cell.font = Font(color="0563C1", underline="single")

            # Highlight match percentage cell (column M = 13)
            score = int(result.get("match_percentage", 0))
            score_cell = ws.cell(row=row_num, column=13)
            if score >= 75:
                score_cell.font = Font(bold=True, color="1A7A5E")
            elif score >= 60:
                score_cell.font = Font(bold=True, color="2A9D8F")
            elif score >= 45:
                score_cell.font = Font(color="E76F51")
            else:
                score_cell.font = Font(color="999999")

            if url:
                existing_urls.add(url)
            written += 1

        if written > 0:
            wb.save(self.output_file)
            logger.info("Saved %d job(s) to %s", written, self.output_file)
        else:
            logger.info("No new jobs to save (all already in file)")

        return written

    def read_all(self) -> list[dict]:
        """Read all saved jobs from the Excel file."""
        if not self.output_file.exists():
            return []
        try:
            openpyxl = _ensure_openpyxl()
            wb = openpyxl.load_workbook(self.output_file)
            ws = wb.active
            rows = []
            for row in ws.iter_rows(min_row=2, values_only=True):
                if any(v for v in row):
                    rows.append(dict(zip(COLUMNS, row)))
            return rows
        except Exception as exc:
            logger.error("Could not read %s: %s", self.output_file, exc)
            return []

    def print_summary(self) -> None:
        """Print a summary table of saved jobs."""
        jobs = self.read_all()
        if not jobs:
            print("No jobs saved yet.")
            return

        print(f"\n{'#':<4} {'Score':<7} {'Title':<35} {'Company':<22} {'Status'}")
        print("─" * 85)
        for i, job in enumerate(jobs, 1):
            print(
                f"{i:<4} "
                f"{str(job.get('Match Percentage', ''))+'%':<7} "
                f"{str(job.get('Job Title', ''))[:34]:<35} "
                f"{str(job.get('Company', ''))[:21]:<22} "
                f"{job.get('Application Status', '')}"
            )
        print(f"\nTotal: {len(jobs)} job(s)  —  File: {self.output_file}")