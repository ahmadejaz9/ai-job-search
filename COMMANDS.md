# Commands Reference

All commands for the standalone job search system.

## Setup (run once before anything else)

```powershell
# Set Python path — run this once per PowerShell session
$env:PYTHONPATH = "c:\Users\786\OneDrive\Documents\rehman\ai-job-search;c:\Users\786\OneDrive\Documents\rehman\ai-job-search\tools"
```

> **Tip:** Add this line to your PowerShell profile so it runs automatically every time.

---

## Profile & Configuration

```powershell
# Interactive setup wizard — fill in your name, skills, target roles
C:\Python315\python.exe -m job_search setup

# Show your current profile summary
C:\Python315\python.exe -m job_search profile
```

**Edit config files directly:**
- `config\candidate_profile.json` — your name, skills, experience, CV path
- `config\job_search.yaml` — target roles, locations, salary, min match score
- `config\platforms.yaml` — enable/disable job platforms

---

## Platforms

```powershell
# Show all platforms and their status (Ready / Disabled / Missing credentials)
C:\Python315\python.exe -m job_search platforms
```

**Currently enabled (no setup needed):**
| Platform | Type | Jobs |
|---|---|---|
| Remotive | Free API | Remote jobs |
| RemoteOK | Free API | Remote jobs |
| Jobicy | Free API | Remote jobs |
| The Muse | Free API | Tech & culture jobs |

**Enable more in `config\platforms.yaml`:**
| Platform | Requirement |
|---|---|
| Adzuna | Free key → [developer.adzuna.com](https://developer.adzuna.com/signup) |
| Google Jobs | Free key → [serpapi.com](https://serpapi.com/users/sign_up) (100/month) |
| Reed.co.uk | Free key → [reed.co.uk/developers](https://www.reed.co.uk/developers/jobseeker) |
| Greenhouse | Add `company_slugs` in platforms.yaml |
| Lever | Add `company_slugs` in platforms.yaml |

---

## Search

```powershell
# Run a search using settings from config/job_search.yaml
C:\Python315\python.exe -m job_search search

# Search for a specific role
C:\Python315\python.exe -m job_search search --role "React Developer"

# Search for multiple roles
C:\Python315\python.exe -m job_search search --role "React Developer" --role "Full Stack Developer"

# Search in a specific location
C:\Python315\python.exe -m job_search search --role "Software Engineer" --location "Germany"

# Set a minimum match score (0-100)
C:\Python315\python.exe -m job_search search --min-score 50

# Dry run — search and match but don't save anything
C:\Python315\python.exe -m job_search search --dry-run

# Verbose output — see detailed logs
C:\Python315\python.exe -m job_search search --verbose
```

---

## View Saved Jobs

```powershell
# Show all saved jobs in the terminal
C:\Python315\python.exe -m job_search jobs list

# Open job_listings.xlsx in Excel
C:\Python315\python.exe -m job_search jobs open

# Delete all saved jobs and start fresh
C:\Python315\python.exe -m job_search jobs clear
```

The Excel file is saved at:
```
C:\Users\786\OneDrive\Documents\rehman\ai-job-search\job_listings.xlsx
```

**Excel columns:**
Job Title · Company · Location · Job URL (clickable) · Source · Description · Required Skills · Matching Skills · Missing Skills · Experience Required · Employment Type · Salary · Match % · Verdict · Explanation · Date Posted · Date Found · Application Status

---

## Scheduler

```powershell
# Run one search now (same as `search` but goes through scheduler with lock file)
C:\Python315\python.exe -m job_search schedule

# Run automatically every 24 hours (keep terminal open, Ctrl+C to stop)
C:\Python315\python.exe -m job_search schedule --daemon

# Run every 6 hours
C:\Python315\python.exe -m job_search schedule --daemon --interval 6

# Schedule with a specific role
C:\Python315\python.exe -m job_search schedule --daemon --role "React Developer"
```

**Run automatically on Windows (Task Scheduler):**
1. Open **Task Scheduler** → **Create Basic Task**
2. Name: `AI Job Search`
3. Trigger: **Daily** at your preferred time
4. Action: **Start a program**
   - Program: `C:\Python315\python.exe`
   - Arguments: `-m job_search schedule`
   - Start in: `C:\Users\786\OneDrive\Documents\rehman\ai-job-search`
5. Click **Finish**

---

## Status & History

```powershell
# Show overall system status
C:\Python315\python.exe -m job_search status

# Show last 10 search runs
C:\Python315\python.exe -m job_search history

# Show last 20 runs
C:\Python315\python.exe -m job_search history -n 20
```

---

## Tests

```powershell
# Run all standalone tests
$env:PYTHONPATH = "c:\Users\786\OneDrive\Documents\rehman\ai-job-search;c:\Users\786\OneDrive\Documents\rehman\ai-job-search\tools"
C:\Python315\python.exe -m pytest tests\test_standalone_profile.py tests\test_standalone_matcher.py tests\test_standalone_platforms.py tests\test_standalone_runner.py -v
```

---

## Install Dependencies

```powershell
# Required
C:\Python315\python.exe -m pip install openpyxl

# Optional — for YAML support (faster config loading)
C:\Python315\python.exe -m pip install pyyaml

# Optional — for AI-enhanced matching
C:\Python315\python.exe -m pip install anthropic

# Optional — for Google Sheets export
C:\Python315\python.exe -m pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client
```

---

## Claude Code Commands (separate system, requires Claude)

These are the original Claude Code slash commands. They require an active `claude` session.

```bash
# Start Claude Code in the project
claude

# Then inside the session:
/setup                          # Build your candidate profile
/scrape                         # Find new jobs from job boards
/scrape React Developer         # Scrape for a specific role
/rank                           # Score and shortlist scraped jobs
/apply https://jobs.example.com # Tailor CV + write cover letter
/interview                      # Prepare for an interview
/outcome                        # Track application results
```

---

## Common Workflows

### First time setup
```powershell
$env:PYTHONPATH = "c:\Users\786\OneDrive\Documents\rehman\ai-job-search;c:\Users\786\OneDrive\Documents\rehman\ai-job-search\tools"
C:\Python315\python.exe -m pip install openpyxl pyyaml
C:\Python315\python.exe -m job_search setup
C:\Python315\python.exe -m job_search platforms
C:\Python315\python.exe -m job_search search --dry-run
C:\Python315\python.exe -m job_search search
C:\Python315\python.exe -m job_search jobs open
```

### Daily job search
```powershell
$env:PYTHONPATH = "c:\Users\786\OneDrive\Documents\rehman\ai-job-search;c:\Users\786\OneDrive\Documents\rehman\ai-job-search\tools"
C:\Python315\python.exe -m job_search search
C:\Python315\python.exe -m job_search jobs list
```

### Check what's been found so far
```powershell
$env:PYTHONPATH = "c:\Users\786\OneDrive\Documents\rehman\ai-job-search;c:\Users\786\OneDrive\Documents\rehman\ai-job-search\tools"
C:\Python315\python.exe -m job_search status
C:\Python315\python.exe -m job_search jobs list
C:\Python315\python.exe -m job_search jobs open
```
