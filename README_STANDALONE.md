# Standalone Job Search System

A fully independent job discovery and tracking system built on top of the [AI Job Search](README.md) repository.

**Works without Claude Code or any LLM.** Claude API is an optional enhancement.

---

## What it does

1. Reads your candidate profile from `config/candidate_profile.json`
2. Searches enabled job platforms (Remotive, RemoteOK, Adzuna, Greenhouse, Lever, etc.)
3. Scores every job against your profile using a rule-based matching engine (0–100%)
4. Saves matching jobs to your Google Sheet and to `job_scraper/seen_jobs.json`
5. Can run on a schedule automatically

---

## Quick Start

### 1. Install dependencies

```powershell
# Windows
C:\Python315\python.exe -m pip install openpyxl pyyaml

# Optional — for Google Sheets sync
C:\Python315\python.exe -m pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client

# Optional — for Adzuna platform
# (no extra package needed, uses built-in urllib)

# Optional — for AI-enhanced matching
C:\Python315\python.exe -m pip install anthropic
```

### 2. Set up your profile

```powershell
C:\Python315\python.exe -m job_search setup
```

This runs an interactive wizard and fills in:
- `config/candidate_profile.json` — your name, skills, experience
- `config/job_search.yaml` — target roles, locations, salary preferences

You can also edit these files directly — they are plain JSON and YAML.

### 3. Configure platforms

Edit `config/platforms.yaml` to enable the job boards you want:

```yaml
platforms:
  remotive:
    enabled: true      # Free, remote jobs, no key needed

  adzuna:
    enabled: true      # Free key from adzuna.com/api
                       # Set ADZUNA_APP_ID and ADZUNA_APP_KEY in .env

  greenhouse:
    enabled: true
    company_slugs:     # Add company names (lowercase slug)
      - stripe
      - shopify
      - discord

  lever:
    enabled: true
    company_slugs:
      - netflix
      - figma
```

### 4. Run your first search

```powershell
C:\Python315\python.exe -m job_search search
```

Or search for a specific role:

```powershell
C:\Python315\python.exe -m job_search search --role "React Developer"
C:\Python315\python.exe -m job_search search --role "Python Developer" --location "Germany"
```

---

## All Commands

```powershell
# Interactive setup wizard
C:\Python315\python.exe -m job_search setup

# Show your candidate profile
C:\Python315\python.exe -m job_search profile

# Show platform status
C:\Python315\python.exe -m job_search platforms

# Run a search (uses config defaults)
C:\Python315\python.exe -m job_search search

# Search with overrides
C:\Python315\python.exe -m job_search search --role "Software Engineer" --role "Backend Developer"
C:\Python315\python.exe -m job_search search --location "United Kingdom" --min-score 60

# Dry run (search + match, don't save or export)
C:\Python315\python.exe -m job_search search --dry-run

# Google Sheets
C:\Python315\python.exe -m job_search sheets test     # Test connection
C:\Python315\python.exe -m job_search sheets status   # Show config
C:\Python315\python.exe -m job_search sheets retry    # Retry failed exports

# Schedule
C:\Python315\python.exe -m job_search schedule              # Run once now
C:\Python315\python.exe -m job_search schedule --daemon     # Run every 24 hours
C:\Python315\python.exe -m job_search schedule --daemon --interval 6   # Every 6 hours

# System status
C:\Python315\python.exe -m job_search status

# Run history
C:\Python315\python.exe -m job_search history
C:\Python315\python.exe -m job_search history -n 20
```

---

## Google Sheets Setup

To export matching jobs automatically to your Google Sheet:

### Step 1 — Create a Google Cloud project

1. Go to https://console.cloud.google.com
2. Create a new project (or use an existing one)
3. Go to **APIs & Services → Library**
4. Search for and enable **Google Sheets API**

### Step 2 — Create a service account

1. Go to **APIs & Services → Credentials**
2. Click **Create Credentials → Service Account**
3. Fill in a name (e.g. `job-search-bot`), click **Create and Continue**
4. Skip the optional role/user steps, click **Done**
5. Click your new service account → **Keys** tab → **Add Key → Create New Key**
6. Choose **JSON** → Download the file

### Step 3 — Configure the project

1. Save the downloaded JSON file as `.google_service_account.json` in the project root
   - This file is gitignored and must never be committed
2. Copy `.env.example` to `.env` and fill in:
   ```
   GOOGLE_SHEETS_ID=<your spreadsheet ID>
   ```
   Get the ID from your sheet's URL: `https://docs.google.com/spreadsheets/d/**<ID>**/edit`

### Step 4 — Share the spreadsheet

1. Open your Google Sheet
2. Click **Share**
3. Enter the service account email (e.g. `job-search-bot@your-project.iam.gserviceaccount.com`)
4. Set permission to **Editor**
5. Click **Send**

### Step 5 — Test the connection

```powershell
C:\Python315\python.exe -m job_search sheets test
```

---

## Candidate Profile Reference

`config/candidate_profile.json`:

```json
{
  "personal": {
    "name": "Your Name",
    "email": "you@example.com",
    "location": { "city": "London", "country": "UK" }
  },
  "skills": {
    "primary": ["Python", "React", "PostgreSQL"],
    "secondary": ["Docker", "AWS"],
    "tools": ["Git", "Linux"],
    "domain": ["Machine Learning"]
  },
  "years_of_experience": 4,
  "work_experience": [...],
  "education": [...]
}
```

`config/job_search.yaml`:

```yaml
target_roles:
  - "Software Engineer"
  - "React Developer"

locations:
  countries: ["United Kingdom"]
  remote: true
  hybrid: true

matching:
  min_score: 40
  weights:
    technical_skills: 0.30
    experience: 0.25
    seniority: 0.15
    location: 0.10
    employment_type: 0.10
    salary: 0.10

salary:
  min_annual: 40000
  currency: GBP

date_posted_days: 14
```

---

## Platform Notes

| Platform | Type | Key needed? | Notes |
|---|---|---|---|
| **Remotive** | Free API | No | Remote jobs only |
| **RemoteOK** | Free API | No | Remote jobs only |
| **Adzuna** | Free API | Yes (free) | General job board, many countries |
| **Greenhouse** | ATS API | No | Per-company slugs required |
| **Lever** | ATS API | No | Per-company slugs required |
| **Indeed RSS** | RSS feed | No | Rate-limited, use cautiously |
| **Wellfound** | Public scrape | No | Limited without login |
| **LinkedIn** | ❌ Not supported | — | Use Claude `/scrape` with the `linkedin-search` community portal |

---

## Automated Scheduling

### Windows — Task Scheduler

1. Open **Task Scheduler** → **Create Basic Task**
2. Name: `AI Job Search`
3. Trigger: **Daily** at your preferred time
4. Action: **Start a program**
   - Program: `C:\Python315\python.exe`
   - Arguments: `-m job_search schedule`
   - Start in: `C:\Users\786\OneDrive\Documents\rehman\ai-job-search`
5. Click **Finish**

### Windows — keep it simple with a `.bat` file

Create `run_job_search.bat`:
```bat
@echo off
set PYTHONPATH=C:\Users\786\OneDrive\Documents\rehman\ai-job-search;C:\Users\786\OneDrive\Documents\rehman\ai-job-search\tools
C:\Python315\python.exe -m job_search schedule
```

### Linux / macOS — cron

```bash
# Run daily at 8 AM
0 8 * * * cd /path/to/ai-job-search && python -m job_search schedule >> logs/cron.log 2>&1
```

---

## Matching Score Explanation

Each job is scored 0–100 across six dimensions:

| Dimension | Default weight | What it measures |
|---|---|---|
| Technical skills | 30% | Overlap between job's required skills and your profile |
| Experience | 25% | Your years vs. the job's requirement |
| Seniority | 15% | Title-level match (junior/mid/senior) |
| Location | 10% | Country/city/remote match |
| Employment type | 10% | full-time/contract/etc. |
| Salary | 10% | Salary vs. your minimum (if set) |

Score bands:
- **75–100**: Strong Fit
- **60–74**: Good Fit
- **45–59**: Moderate Fit
- **30–44**: Weak Fit
- **0–29**: Poor Fit

Adjust weights in `config/job_search.yaml` under `matching.weights`.

---

## Optional Claude API Enhancement

By default the system uses rule-based matching only. To enable AI-enhanced analysis:

1. Set in `.env`:
   ```
   AI_ENABLED=true
   AI_PROVIDER=anthropic
   ANTHROPIC_API_KEY=your_key_here
   ```
2. Install: `pip install anthropic`

When enabled, Claude analyzes transferable skills and semantic fit, then adjusts the rule-based score by up to ±20 points. If the API call fails, it falls back to the rule-based score automatically.

---

## Relationship to Claude Code Workflow

This standalone system **adds to** the existing Claude Code workflow — it does not replace it.

| Feature | Claude Code (`/scrape`, `/apply`) | Standalone (`python -m job_search`) |
|---|---|---|
| Find jobs | Via portal CLIs + WebSearch | Via free APIs + RSS |
| Score jobs | LLM reads full posting | Rule-based algorithm |
| Write CV | ✅ `/apply` | ❌ Not supported |
| Write cover letter | ✅ `/apply` | ❌ Not supported |
| Google Sheets export | Manual | Automatic |
| Runs on a schedule | ❌ | ✅ |
| Requires Claude Pro/API | ✅ | ❌ |

Both systems share `job_scraper/seen_jobs.json` for deduplication — a job found by either system won't be shown twice.
