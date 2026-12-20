"""
job_listings.py — Save job listings to a local Excel file and optionally
                   sync to Google Sheets via the Sheets API.

Usage
-----
Interactive mode (prompts you for each field):
    python tools/job_listings.py

Add a single listing in one line:
    python tools/job_listings.py add \
        --title "Software Engineer" \
        --company "Acme Corp" \
        --url "https://jobs.acme.com/123" \
        --location "Remote" \
        --source "LinkedIn"

List all saved jobs:
    python tools/job_listings.py list

Export saved jobs to Google Sheets:
    python tools/job_listings.py sync

The Google Sheet URL is read from .env (JOB_LISTINGS_SHEET).
The local backup file is job_listings.xlsx in the project root.

Google Sheets sync requires:
    pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client
And a service-account JSON key saved as:
    .google_service_account.json
See README note at the bottom of this file.
"""

import argparse
import os
import sys
import json
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
XLSX_FILE = ROOT / "job_listings.xlsx"
SERVICE_ACCOUNT_FILE = ROOT / ".google_service_account.json"

# Columns written to both Excel and Google Sheets
COLUMNS = [
    "Date Found",
    "Title",
    "Company",
    "Location",
    "URL",
    "Source",
    "Salary",
    "Status",
    "Notes",
]

STATUS_OPTIONS = ["New", "Applied", "Interview", "Offer", "Rejected", "Skipped"]


# ---------------------------------------------------------------------------
# .env helpers
# ---------------------------------------------------------------------------
def load_env() -> dict:
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                env[key.strip()] = value.strip()
    return env


def get_sheet_url() -> str:
    return load_env().get("JOB_LISTINGS_SHEET", "")


def get_sheet_id() -> str:
    """Extract the spreadsheet ID from the edit URL stored in .env."""
    url = load_env().get("JOB_LISTINGS_SHEET_EDIT", "")
    # e.g. https://docs.google.com/spreadsheets/d/<ID>/edit...
    if "/spreadsheets/d/" in url:
        after = url.split("/spreadsheets/d/")[1]
        return after.split("/")[0]
    return ""


# ---------------------------------------------------------------------------
# Excel helpers  (requires openpyxl)
# ---------------------------------------------------------------------------
def _ensure_openpyxl():
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        print("openpyxl is not installed. Run:  pip install openpyxl")
        sys.exit(1)


def load_workbook():
    _ensure_openpyxl()
    import openpyxl

    if XLSX_FILE.exists():
        wb = openpyxl.load_workbook(XLSX_FILE)
        ws = wb.active
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Job Listings"
        ws.append(COLUMNS)
        # Basic header styling
        from openpyxl.styles import Font, PatternFill, Alignment
        header_fill = PatternFill("solid", fgColor="2A9D8F")
        header_font = Font(bold=True, color="FFFFFF")
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")
        # Column widths
        widths = [12, 30, 25, 20, 50, 15, 15, 12, 40]
        for col, width in zip(ws.iter_cols(1, len(COLUMNS), 1, 1), widths):
            ws.column_dimensions[col[0].column_letter].width = width
        wb.save(XLSX_FILE)
    return wb, ws


def save_workbook(wb):
    wb.save(XLSX_FILE)


def append_row(row: dict):
    wb, ws = load_workbook()
    ws.append([row.get(col, "") for col in COLUMNS])
    save_workbook(wb)


def read_all_rows() -> list[dict]:
    wb, ws = load_workbook()
    rows = []
    headers = [cell.value for cell in ws[1]]
    for row in ws.iter_rows(min_row=2, values_only=True):
        if any(v for v in row):
            rows.append(dict(zip(headers, row)))
    return rows


# ---------------------------------------------------------------------------
# Interactive prompt
# ---------------------------------------------------------------------------
def prompt_field(label: str, default: str = "", options: list = None) -> str:
    if options:
        opts = "/".join(options)
        prompt = f"  {label} [{opts}] (default: {default or options[0]}): "
    else:
        prompt = f"  {label}{' (optional)' if not default else ''}: "
    value = input(prompt).strip()
    if not value:
        return default or (options[0] if options else "")
    if options and value not in options:
        print(f"    Invalid choice. Using default: {options[0]}")
        return options[0]
    return value


def interactive_add() -> dict:
    print("\n── Add Job Listing ──────────────────────────────────")
    row = {
        "Date Found": datetime.today().strftime("%Y-%m-%d"),
        "Title":    prompt_field("Job Title"),
        "Company":  prompt_field("Company"),
        "Location": prompt_field("Location", "Remote"),
        "URL":      prompt_field("Job URL"),
        "Source":   prompt_field("Source (e.g. LinkedIn, Indeed, Manual)", "Manual"),
        "Salary":   prompt_field("Salary / Range (optional)"),
        "Status":   prompt_field("Status", options=STATUS_OPTIONS),
        "Notes":    prompt_field("Notes (optional)"),
    }
    return row


# ---------------------------------------------------------------------------
# Google Sheets sync  (optional — requires service account)
# ---------------------------------------------------------------------------
def sync_to_sheets():
    sheet_id = get_sheet_id()
    if not sheet_id:
        print(
            "\n⚠  No edit URL found in .env.\n"
            "   Add this line to .env:\n"
            "   JOB_LISTINGS_SHEET_EDIT=https://docs.google.com/spreadsheets/d/<YOUR_SHEET_ID>/edit\n"
            "   (Use the editable URL, not the public publish URL.)"
        )
        return

    if not SERVICE_ACCOUNT_FILE.exists():
        print(
            "\n⚠  Service account key not found.\n"
            "   Save your Google service-account JSON as:\n"
            f"   {SERVICE_ACCOUNT_FILE}\n"
            "   See the README note at the bottom of this script."
        )
        return

    try:
        from google.oauth2.service_account import Credentials
        from googleapiclient.discovery import build
    except ImportError:
        print(
            "\n⚠  Google API packages not installed. Run:\n"
            "   pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client"
        )
        return

    creds = Credentials.from_service_account_file(
        SERVICE_ACCOUNT_FILE,
        scopes=["https://www.googleapis.com/auth/spreadsheets"],
    )
    service = build("sheets", "v4", credentials=creds)
    sheet = service.spreadsheets()

    rows = read_all_rows()
    values = [COLUMNS] + [[row.get(col, "") for col in COLUMNS] for row in rows]

    sheet.values().update(
        spreadsheetId=sheet_id,
        range="Sheet1!A1",
        valueInputOption="RAW",
        body={"values": values},
    ).execute()

    print(f"\n✓ Synced {len(rows)} listing(s) to Google Sheets.")
    print(f"  View: {get_sheet_url()}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def cmd_add(args):
    if args.title:
        row = {
            "Date Found": datetime.today().strftime("%Y-%m-%d"),
            "Title":    args.title,
            "Company":  args.company or "",
            "Location": args.location or "",
            "URL":      args.url or "",
            "Source":   args.source or "Manual",
            "Salary":   args.salary or "",
            "Status":   args.status or "New",
            "Notes":    args.notes or "",
        }
    else:
        row = interactive_add()

    if not row["Title"]:
        print("Job title is required. Aborting.")
        sys.exit(1)

    append_row(row)
    print(f"\n✓ Saved: {row['Title']} @ {row['Company']}")
    print(f"  Local file: {XLSX_FILE}")
    sheet_url = get_sheet_url()
    if sheet_url:
        print(f"  Google Sheet: {sheet_url}")
        print("  (Run `python tools/job_listings.py sync` to push to Google Sheets)")


def cmd_list(args):
    rows = read_all_rows()
    if not rows:
        print("No listings saved yet.")
        return

    print(f"\n{'#':<4} {'Date':<12} {'Title':<30} {'Company':<20} {'Status':<10} {'Source'}")
    print("─" * 90)
    for i, row in enumerate(rows, 1):
        print(
            f"{i:<4} {str(row.get('Date Found','')):<12} "
            f"{str(row.get('Title',''))[:29]:<30} "
            f"{str(row.get('Company',''))[:19]:<20} "
            f"{str(row.get('Status','')):<10} "
            f"{row.get('Source','')}"
        )

    print(f"\nTotal: {len(rows)} listing(s)")
    print(f"File:  {XLSX_FILE}")
    sheet_url = get_sheet_url()
    if sheet_url:
        print(f"Sheet: {sheet_url}")


def cmd_sync(args):
    sync_to_sheets()


def main():
    parser = argparse.ArgumentParser(
        description="Save and manage job listings locally and in Google Sheets."
    )
    sub = parser.add_subparsers(dest="command")

    # add
    p_add = sub.add_parser("add", help="Add a job listing")
    p_add.add_argument("--title",    help="Job title")
    p_add.add_argument("--company",  help="Company name")
    p_add.add_argument("--url",      help="Job posting URL")
    p_add.add_argument("--location", help="Location or Remote")
    p_add.add_argument("--source",   help="Where you found it (LinkedIn, Indeed, etc.)")
    p_add.add_argument("--salary",   help="Salary or range")
    p_add.add_argument("--status",   help=f"Status: {'/'.join(STATUS_OPTIONS)}", default="New")
    p_add.add_argument("--notes",    help="Any notes")

    # list
    sub.add_parser("list", help="List all saved job listings")

    # sync
    sub.add_parser("sync", help="Push all listings to Google Sheets")

    args = parser.parse_args()

    if args.command == "add" or args.command is None:
        cmd_add(args if args.command else argparse.Namespace(
            title=None, company=None, url=None, location=None,
            source=None, salary=None, status="New", notes=None
        ))
    elif args.command == "list":
        cmd_list(args)
    elif args.command == "sync":
        cmd_sync(args)


if __name__ == "__main__":
    main()

# ---------------------------------------------------------------------------
# README: Google Sheets sync setup
# ---------------------------------------------------------------------------
# To enable the `sync` command so listings are pushed to your Google Sheet:
#
# 1. Go to https://console.cloud.google.com
# 2. Create a project → enable "Google Sheets API"
# 3. Create a Service Account → download the JSON key
# 4. Save the key as  .google_service_account.json  in the project root
#    (it is gitignored via .env.* pattern — do NOT commit it)
# 5. Open your Google Sheet → Share → paste the service account email → Editor
# 6. Add this line to .env with your sheet's editable URL:
#    JOB_LISTINGS_SHEET_EDIT=https://docs.google.com/spreadsheets/d/<ID>/edit
#
# Without this setup, everything still works locally (Excel file only).
# ---------------------------------------------------------------------------
