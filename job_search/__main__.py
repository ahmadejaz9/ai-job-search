"""
job_search/__main__.py — CLI entry point.

Usage:
  python -m job_search <command> [options]

Commands:
  setup              Interactive setup wizard to fill config files
  profile            Show current candidate profile summary
  platforms          Show platform status and configuration
  search             Run a job search now
  sheets test        Test Google Sheets connection
  sheets retry       Retry failed sheet exports
  schedule           Run scheduler (once or as daemon)
  status             Show system status
  history            Show recent run history
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))  # give access to job_key, rank_state, etc.


def _load_dotenv() -> None:
    """Load .env file from project root."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def cmd_setup(args) -> int:
    """Interactive setup wizard."""
    import json

    profile_file = ROOT / "config" / "candidate_profile.json"
    search_file = ROOT / "config" / "job_search.yaml"

    print("\n╔══════════════════════════════════════════╗")
    print("║   AI Job Search — Standalone Setup       ║")
    print("╚══════════════════════════════════════════╝\n")

    if profile_file.exists():
        try:
            existing = json.loads(profile_file.read_text(encoding="utf-8"))
            has_data = bool(existing.get("personal", {}).get("name", "").strip())
        except Exception:
            has_data = False
        if has_data:
            overwrite = input(
                "Profile already exists. Overwrite? [y/N]: "
            ).strip().lower()
            if overwrite != "y":
                print("Keeping existing profile.")
                _show_next_steps()
                return 0

    print("Fill in your details (press Enter to skip optional fields):\n")

    def ask(prompt: str, default: str = "") -> str:
        val = input(f"  {prompt}: ").strip()
        return val if val else default

    name = ask("Your full name")
    email = ask("Email address")
    phone = ask("Phone number (optional)")
    city = ask("City")
    country = ask("Country")
    linkedin = ask("LinkedIn URL (optional)")
    github = ask("GitHub URL (optional)")
    summary = ask("Professional summary (1-2 sentences, optional)")
    years = ask("Years of experience", "0")
    primary_skills_raw = ask("Primary skills (comma-separated, e.g. Python,React,SQL)")
    secondary_skills_raw = ask("Secondary skills (comma-separated, optional)")
    cv_file = ask("Path to your CV file (optional, e.g. cv/main.pdf)")

    primary_skills = [s.strip() for s in primary_skills_raw.split(",") if s.strip()]
    secondary_skills = [s.strip() for s in secondary_skills_raw.split(",") if s.strip()]

    profile_data = {
        "_comment": "Fill in your details. This file is read by the standalone job search system.",
        "_version": "1.0.0",
        "personal": {
            "name": name,
            "email": email,
            "phone": phone,
            "location": {"city": city, "country": country, "timezone": ""},
            "linkedin_url": linkedin,
            "github_url": github,
            "portfolio_url": "",
        },
        "professional_summary": summary,
        "work_experience": [],
        "education": [],
        "skills": {
            "primary": primary_skills,
            "secondary": secondary_skills,
            "tools": [],
            "domain": [],
        },
        "certifications": [],
        "projects": [],
        "languages": [{"language": "English", "level": "Native"}],
        "years_of_experience": int(years) if years.isdigit() else 0,
        "cv_file": cv_file,
        "work_authorization": {"countries": [], "requires_sponsorship": False, "notes": ""},
    }

    profile_file.parent.mkdir(exist_ok=True)
    profile_file.write_text(
        json.dumps(profile_data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n✅  Profile saved to {profile_file.relative_to(ROOT)}")

    # Search config
    print("\nJob search preferences:\n")
    roles_raw = ask("Target job roles (comma-separated, e.g. Software Engineer,React Developer)")
    countries_raw = ask("Target countries (comma-separated, e.g. United Kingdom,Germany)")
    remote = ask("Include remote jobs? [Y/n]", "y").lower() != "n"
    min_score = ask("Minimum match score % (0-100)", "40")

    roles = [r.strip() for r in roles_raw.split(",") if r.strip()]
    countries = [c.strip() for c in countries_raw.split(",") if c.strip()]

    # Read existing yaml and patch key sections
    if search_file.exists():
        search_text = search_file.read_text(encoding="utf-8")
    else:
        from pathlib import Path
        template = ROOT / "config" / "job_search.yaml"
        search_text = template.read_text(encoding="utf-8") if template.exists() else ""

    # Simple replacement of target_roles and locations blocks
    import re
    if roles:
        roles_yaml = "\n".join(f'  - "{r}"' for r in roles)
        search_text = re.sub(
            r"(target_roles:\n)(?:  - .*\n)*",
            f"target_roles:\n{roles_yaml}\n",
            search_text,
        )
    if countries:
        countries_yaml = "\n".join(f'    - "{c}"' for c in countries)
        search_text = re.sub(
            r"(  countries:\n)(?:    - .*\n)*",
            f"  countries:\n{countries_yaml}\n",
            search_text,
        )

    search_file.write_text(search_text, encoding="utf-8")
    print(f"✅  Search config saved to {search_file.relative_to(ROOT)}")

    _show_next_steps()
    return 0


def _show_next_steps():
    print("\n── Next steps ───────────────────────────────")
    print("  Run a search now:    python -m job_search search")
    print("  Check platforms:     python -m job_search platforms")
    print("  Test Google Sheets:  python -m job_search sheets test")
    print("  View status:         python -m job_search status")
    print()


def cmd_profile(args) -> int:
    """Show current candidate profile."""
    from job_search.profile import load_profile, ProfileError
    try:
        profile = load_profile()
        print(f"\n── Candidate Profile ────────────────────────")
        print(profile.summary())
        print()
        return 0
    except ProfileError as e:
        print(f"❌  {e}")
        return 1


def cmd_platforms(args) -> int:
    """Show platform status."""
    from job_search.platforms.manager import PlatformManager
    manager = PlatformManager()
    print(f"\n── Platform Status ──────────────────────────")
    print(manager.status_table())
    print()
    enabled = manager.enabled_platforms()
    if not enabled:
        print("⚠  No platforms are enabled.")
        print(f"   Edit config/platforms.yaml to enable platforms.")
    return 0


def cmd_search(args) -> int:
    """Run a job search."""
    from job_search.scheduler import setup_logging
    from job_search.runner import StandaloneRunner
    setup_logging(verbose=args.verbose)

    roles = args.role or None
    locations = [args.location] if args.location else None
    min_score = args.min_score
    dry_run = getattr(args, "dry_run", False)

    runner = StandaloneRunner()
    try:
        summary = runner.run(
            roles=roles,
            locations=locations,
            min_score=min_score,
            dry_run=dry_run,
        )
        summary.print()
        return 0 if not summary.errors else 1
    except Exception as exc:
        print(f"❌  Search failed: {exc}")
        return 1


def cmd_jobs(args) -> int:
    """Local job listings commands."""
    from job_search.local_storage import LocalExporter, XLSX_FILE
    exporter = LocalExporter()

    if args.jobs_command == "list":
        exporter.print_summary()
        return 0

    elif args.jobs_command == "open":
        if not XLSX_FILE.exists():
            print("No job listings file found yet. Run a search first.")
            return 1
        import subprocess, sys
        if sys.platform == "win32":
            subprocess.Popen(["start", "", str(XLSX_FILE)], shell=True)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(XLSX_FILE)])
        else:
            subprocess.Popen(["xdg-open", str(XLSX_FILE)])
        print(f"Opening {XLSX_FILE}")
        return 0

    elif args.jobs_command == "clear":
        if XLSX_FILE.exists():
            confirm = input(f"Delete {XLSX_FILE}? [y/N]: ").strip().lower()
            if confirm == "y":
                XLSX_FILE.unlink()
                print("Deleted.")
            else:
                print("Cancelled.")
        else:
            print("No file to delete.")
        return 0

    print(f"Unknown jobs command: {args.jobs_command}")
    return 1


def cmd_sheets(args) -> int:
    """Google Sheets commands (optional)."""
    print("Google Sheets integration is optional.")
    print("See README_STANDALONE.md > Google Sheets Setup for instructions.")
    print("Job results are saved locally to job_listings.xlsx by default.")
    return 0


def cmd_schedule(args) -> int:
    """Run scheduler."""
    from job_search.scheduler import run_once, run_daemon, setup_logging
    setup_logging(verbose=args.verbose)

    if args.daemon:
        run_daemon(
            interval_hours=args.interval,
            roles=args.role or None,
            locations=[args.location] if args.location else None,
        )
        return 0
    else:
        return run_once(
            roles=args.role or None,
            locations=[args.location] if args.location else None,
        )



def cmd_status(args) -> int:
    """Show system status."""
    from job_search.ai_provider import AIProvider
    from job_search.local_storage import XLSX_FILE
    from job_search.profile import load_profile, ProfileError, profile_is_configured
    from job_search.platforms.manager import PlatformManager
    from job_search.scheduler import _load_history

    print("\n── System Status ────────────────────────────")

    # Profile
    if profile_is_configured():
        try:
            p = load_profile()
            print(f"  Profile:       ✅  {p.name or '(name not set)'}")
        except Exception:
            print("  Profile:       ⚠  Exists but has errors")
    else:
        print("  Profile:       ❌  Not configured (run `setup`)")

    # Platforms
    manager = PlatformManager()
    enabled = manager.enabled_platforms()
    print(f"  Platforms:     {len(enabled)} enabled — {', '.join(enabled) or 'none'}")

    # Local Excel file
    if XLSX_FILE.exists():
        from job_search.local_storage import LocalExporter
        count = len(LocalExporter().read_all())
        size_kb = XLSX_FILE.stat().st_size // 1024
        print(f"  Job listings:  ✅  {count} job(s) in {XLSX_FILE.name} ({size_kb} KB)")
    else:
        print(f"  Job listings:  (no file yet — run a search)")

    # AI
    print(f"  {AIProvider.status()}")

    # Last run
    history = _load_history()
    if history:
        last = history[-1]
        status_icon = "✅" if not last.get("errors") else "⚠"
        print(f"  Last run:      {status_icon}  {last.get('started_at', '?')}")
    else:
        print("  Last run:      (no runs yet)")

    # Log file
    from job_search.scheduler import LOG_FILE
    if LOG_FILE.exists():
        size_kb = LOG_FILE.stat().st_size // 1024
        print(f"  Log file:      {LOG_FILE.relative_to(ROOT)} ({size_kb} KB)")

    print()
    return 0


def cmd_history(args) -> int:
    """Show run history."""
    from job_search.scheduler import print_history
    print_history(n=args.n)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m job_search",
        description="Standalone job search system — no Claude required.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    sub = parser.add_subparsers(dest="command", metavar="command")

    # setup
    sub.add_parser("setup", help="Interactive setup wizard")

    # profile
    sub.add_parser("profile", help="Show candidate profile summary")

    # platforms
    sub.add_parser("platforms", help="Show platform configuration and status")

    # search
    p_search = sub.add_parser("search", help="Run a job search now")
    p_search.add_argument("--role", action="append", metavar="ROLE",
                          help="Job role to search (repeatable). Overrides config.")
    p_search.add_argument("--location", metavar="LOCATION",
                          help="Location to search. Overrides config.")
    p_search.add_argument("--min-score", type=int, default=None, dest="min_score",
                          help="Minimum match score %% (0-100)")
    p_search.add_argument("--dry-run", action="store_true", dest="dry_run",
                          help="Search and match, but don't save or export")
    p_search.add_argument("-v", "--verbose", action="store_true")

    # jobs
    p_jobs = sub.add_parser("jobs", help="View saved job listings")
    p_jobs.add_argument(
        "jobs_command",
        choices=["list", "open", "clear"],
        help="list: show all jobs | open: open Excel file | clear: delete file",
    )

    # sheets (kept for Google Sheets users — optional)
    p_sheets = sub.add_parser("sheets", help="Google Sheets commands (optional)")
    p_sheets.add_argument(
        "sheets_command",
        choices=["test", "retry", "status"],
        help="test: verify connection | retry: export queued | status: show config",
    )

    # schedule
    p_sched = sub.add_parser("schedule", help="Run automated scheduled searches")
    p_sched.add_argument("--daemon", action="store_true",
                         help="Run continuously (Ctrl+C to stop)")
    p_sched.add_argument("--interval", type=float, default=24.0,
                         help="Hours between runs in daemon mode (default: 24)")
    p_sched.add_argument("--role", action="append", metavar="ROLE")
    p_sched.add_argument("--location", metavar="LOCATION")
    p_sched.add_argument("-v", "--verbose", action="store_true")

    # status
    sub.add_parser("status", help="Show overall system status")

    # history
    p_hist = sub.add_parser("history", help="Show recent run history")
    p_hist.add_argument("-n", type=int, default=10, help="Number of runs to show (default: 10)")

    return parser


def main() -> int:
    _load_dotenv()

    parser = build_parser()
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return 0

    dispatch = {
        "setup": cmd_setup,
        "profile": cmd_profile,
        "platforms": cmd_platforms,
        "search": cmd_search,
        "jobs": cmd_jobs,
        "sheets": cmd_sheets,
        "schedule": cmd_schedule,
        "status": cmd_status,
        "history": cmd_history,
    }

    handler = dispatch.get(args.command)
    if not handler:
        print(f"Unknown command: {args.command}")
        return 1

    try:
        return handler(args)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return 130
    except Exception as exc:
        print(f"❌  Error: {exc}")
        if os.environ.get("DEBUG"):
            import traceback
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
