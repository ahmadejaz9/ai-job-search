# Project Progress — Standalone Job Discovery System

This file tracks implementation progress across all phases.
Resume from the last completed phase if a session ends.

---

## Repository Architecture Summary

### Existing repo (Claude Code layer — DO NOT BREAK)
| Component | File(s) | Purpose |
|---|---|---|
| Slash commands | `.claude/commands/*.md` | Claude Code slash commands (`/setup`, `/scrape`, `/rank`, `/apply`, etc.) |
| Skills | `.claude/skills/job-application-assistant/*.md` | Candidate profile, scoring framework, CV/cover letter logic |
| Scraper skill | `.claude/skills/job-scraper/SKILL.md` | Full `/scrape` orchestration instructions |
| Portal CLIs | `.agents/skills/*/cli/` | Bun/TypeScript scripts for each job board |
| State helpers | `tools/rank_state.py`, `tools/scrape_state.py` | JSON state R/W for Claude sessions |
| Dedup key | `tools/job_key.py` | Deterministic company+title+url key |
| Job state | `job_scraper/seen_jobs.json` | All seen postings (created on first scrape) |
| Tracker | `job_search_tracker.csv` | Application tracking (gitignored) |
| Scoring weights | `tools/rank_state.py` WEIGHTS dict | technical 30%, experience 25%, behavioral 15%, career 30% |
| Profile | `CLAUDE.md`, `.claude/skills/job-application-assistant/01-candidate-profile.md` | Candidate profile (markdown, filled by /setup) |

### Key design facts
- `seen_jobs.json` schema: `{ "seen": { "<key>": { title, company, url, fit, status, ... } } }`
- `job_key.make_key(company, title, url)` → deterministic slug for dedup
- Scoring bands: Strong Fit ≥75, Good Fit 60–74, Moderate Fit 45–59, Weak Fit 30–44, Poor Fit <30
- Weights: technical 0.30, experience 0.25, behavioral 0.15, career 0.30
- State files live in `job_scraper/` (gitignored for personal data)
- Tests live in `tests/` — run with `pytest tests/`

### Which operations require Claude Code
| Operation | Requires Claude | Standalone possible? |
|---|---|---|
| `/setup` profile interview | YES | Phase 2: JSON/YAML form |
| `/scrape` via portal CLIs | Orchestrated by Claude, CLI is just Bun | Phase 4: call Bun CLI directly |
| `/scrape` via WebSearch | YES (Claude's built-in search) | Phase 4: HTTP scraping + free APIs |
| `/rank` scoring | YES (LLM reads postings) | Phase 5: rule-based matcher |
| `/apply` CV + cover letter | YES | Out of scope (stays Claude-only) |
| Dedup (`job_key`, `scrape_state`) | NO — pure Python | Reuse as-is |
| State R/W (`rank_state`) | NO — pure Python | Reuse as-is |

---

## Phase Status

| Phase | Status | Notes |
|---|---|---|
| 1 — Analysis & planning | ✅ COMPLETE | This file |
| 2 — Candidate profile system | ✅ COMPLETE | `config/candidate_profile.json`, `config/job_search.yaml` |
| 3 — Platform manager | ✅ COMPLETE | `config/platforms.yaml`, `job_search/platforms/` |
| 4 — Search engine | ✅ COMPLETE | `job_search/search_engine.py` + 11 platform adapters |
| 5 — Rule-based matcher | ✅ COMPLETE | `job_search/matcher.py` |
| 6 — Optional AI provider | ✅ COMPLETE | `job_search/ai_provider.py` |
| 7 — Local Excel storage | ✅ COMPLETE | `job_search/local_storage.py` → `job_listings.xlsx` |
| 8 — Standalone runner | ✅ COMPLETE | `job_search/runner.py` |
| 9 — Scheduler | ✅ COMPLETE | `job_search/scheduler.py` |
| 10 — CLI | ✅ COMPLETE | `job_search/__main__.py` |
| 11 — Tests | ✅ COMPLETE | 53/53 passing |
| 12 — Docs | ✅ COMPLETE | `README_STANDALONE.md`, `.env.example` |

---

## New Files Created

```
config/
  candidate_profile.json        # Candidate profile (name, skills, experience, etc.)
  job_search.yaml               # Search preferences (roles, locations, salary, etc.)
  platforms.yaml                # Platform enable/disable switches

job_search/
  __init__.py
  __main__.py                   # CLI entry point: python -m job_search <command>
  profile.py                    # Profile loader + validator
  platforms/
    __init__.py
    manager.py                  # Platform registry + enable/disable
    adapters/
      __init__.py
      base.py                   # Abstract platform adapter
      remotive.py               # Remotive API (free, no key needed)
      adzuna.py                 # Adzuna API (free key)
      indeed_rss.py             # Indeed RSS feeds
      linkedin_rss.py           # LinkedIn RSS (public search RSS)
      greenhouse.py             # Greenhouse job board API
      lever.py                  # Lever job board API
      remoteok.py               # RemoteOK API (free)
      wellfound.py              # Wellfound (AngelList) — web scrape
  search_engine.py              # Orchestrates all enabled platform adapters
  matcher.py                    # Rule-based scoring (no AI needed)
  ai_provider.py                # Optional AI enhancement layer
  google_sheets.py              # Google Sheets export + sync
  runner.py                     # Standalone end-to-end run
  scheduler.py                  # Automated scheduled runs

tests/
  test_standalone_profile.py
  test_standalone_matcher.py
  test_standalone_platforms.py
  test_standalone_runner.py

README_STANDALONE.md            # Standalone system documentation
.env.example                    # All environment variable templates
```

## Modified Files
- `.env` — extended with all new config vars
- `SETUP.md` — extended with standalone setup section

---

## Resume Instructions
If resuming in a new session:
1. Read this file first.
2. Check the Phase Status table above.
3. Find the first phase marked ⏳ IN PROGRESS or ❌ NOT STARTED.
4. Continue from that phase.
5. Do NOT redo completed phases.
