my job search starting March 2026

# JobSearch Alert System

Automated job search pipeline that fetches listings from multiple sources, scores them against your profile, and sends matching alerts to Discord.

## Quick Start

```bash
# 1. Clone and install
git clone https://github.com/Jaliea/jobsearch.git
cd jobsearch
pip install -r requirements.txt

# 2. Configure
cp .env.example .env
# Edit .env with your API keys and Discord webhook URL
# Edit config.yaml with your search preferences

# 3. (Optional) Load your resume and set skills
python -m src.cli load-resume /Users/jess/Downloads/Jessica_Lescano___Resume_2026.pdf
python -m src.cli set-skills "project management, coordination, stakeholder engagement"
python -m src.cli set-interests "program coordination, nonprofit, community outreach"

# 4. Test Discord webhook
python -m src.cli test-discord

# 5. Run a single check cycle
python -m src.cli check-now

# 6. Start the scheduler
python -m src.cli run
```

## Running the Bot

**Local:**
```bash
python -m src.cli run
```

**Docker:**
```bash
docker-compose up -d
```

The scheduler runs automatically on a smart schedule:
- **Business hours (8am–6pm PT):** checks every 60 minutes
- **Off-hours:** checks every 4 hours
- **Daily digest:** sent at configured time (default 6pm)

## CLI Commands

| Command | Description |
|---------|-------------|
| `python -m src.cli run` | Start the scheduler (main run command) |
| `python -m src.cli check-now` | Run a single fetch → match → notify cycle |
| `python -m src.cli test-discord` | Send a test embed to verify webhook |
| `python -m src.cli fetch-jobs` | Fetch jobs from all sources (no scoring/notifying) |
| `python -m src.cli load-resume <path>` | Load a resume (PDF or TXT) |
| `python -m src.cli set-skills "skill1, skill2"` | Set profile skills |
| `python -m src.cli set-interests "interest1, interest2"` | Set job interests |
| `python -m src.cli show-profile` | Display current profile |
| `python -m src.cli show-jobs` | List jobs in the database |

Add `-v` for verbose/debug logging.

## Matching System

Jobs are scored 0–100 based on four weighted signals:

| Signal | Points | Description |
|--------|--------|-------------|
| **Title match** | 40 | Compares job title against your target titles. Exact substring = 40 pts, partial keyword overlap = proportional. Normalizes abbreviations (coord. → coordinator, sr. → senior, etc.) |
| **Skills match** | 30 | Counts how many of your profile skills/interests appear in the job description using word-boundary matching. Score = (matched / total) × 30 |
| **Description relevance** | 20 | Extracts top keywords from your resume and measures overlap with job description |
| **Recency bonus** | 10 | Today = 10, within 3 days = 7, within 7 days = 4, older = 0, unknown = 5 |

**AI matching (optional):** When `use_ai_matching: true` and `OPENAI_API_KEY` is set, an additional GPT-4o-mini score is blended in at 60% AI / 40% keyword weight. Falls back to keyword-only if the API call fails.

Jobs scoring above `min_score` (default 50) get individual Discord alerts. Jobs scoring 30–49 are included in the daily digest.

## Discord Setup

1. Open your Discord server settings → **Integrations** → **Webhooks**
2. Click **New Webhook**, name it, and select a channel
3. Click **Copy Webhook URL**
4. Paste into `.env` as `DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...`

Alerts include rich embeds with:
- Job title and link
- Company, location, salary
- Job type, match score, source
- Color-coded by score (green ≥80, yellow 60–79, orange 50–59)

## Configuration Reference

### `config.yaml`

```yaml
search:
  titles:              # Job titles to search for
    - "Program Coordinator"
  keywords:            # Fallback keywords when no resume loaded
    - "coordination"
  locations:           # Search locations
    - "Canada"
  remote_only: false   # Only fetch remote jobs
  job_types:           # fulltime, contract, parttime, intern
    - "fulltime"

sources:
  jsearch:
    enabled: true
    results_per_page: 10
    pages: 1
  adzuna:
    enabled: true
    results_per_page: 10
    country: "ca"       # Country code for Adzuna

matching:
  min_score: 50         # Minimum score for individual alerts
  use_ai_matching: false
  ai_weight: 0.6       # Weight for AI score when blending
  keyword_weight: 0.4   # Weight for keyword score when blending

notifications:
  max_per_cycle: 10     # Max individual alerts per check cycle
  daily_digest: true    # Enable daily digest
  digest_time: "18:00"  # When to send digest (in schedule timezone)

schedule:
  business_hours:
    start: 8
    end: 18
    timezone: "America/Vancouver"
  business_interval_minutes: 60
  off_hours_interval_hours: 4
```

### Environment Variables (`.env`)

| Variable | Required | Description |
|----------|----------|-------------|
| `DISCORD_WEBHOOK_URL` | Yes | Discord webhook URL for notifications |
| `JSEARCH_API_KEY` | No | RapidAPI key for JSearch |
| `ADZUNA_APP_ID` | No | Adzuna application ID |
| `ADZUNA_API_KEY` | No | Adzuna API key |
| `OPENAI_API_KEY` | No | OpenAI key (only for AI matching) |
| `DATABASE_PATH` | No | SQLite DB path (default: `data/jobsearch.db`) |
| `CONFIG_PATH` | No | Config file path (default: `config.yaml`) |

At least one job source API key is needed. Sources with missing keys are skipped gracefully.

## Docker Deployment

```bash
# Build and start
docker-compose up -d

# View logs
docker-compose logs -f

# Stop
docker-compose down
```

Volumes persist the database (`data/`), logs, and resumes between restarts.

## Project Structure

```
jobsearch/
├── src/
│   ├── cli.py          # CLI entry point with all commands
│   ├── main.py         # Main entry point (scheduler startup)
│   ├── config.py       # Config loader (.env + config.yaml)
│   ├── database.py     # SQLite database (profile, jobs, notifications)
│   ├── profile.py      # Resume/skills/interests management
│   ├── matcher.py      # Hybrid matching engine (keyword + optional AI)
│   ├── notifier.py     # Discord webhook notifications
│   ├── scheduler.py    # APScheduler-based smart scheduling
│   ├── utils.py        # Rate limiter, text utilities
│   └── sources/
│       ├── base.py     # JobListing dataclass, BaseJobSource
│       ├── jsearch.py  # JSearch (RapidAPI) integration
│       ├── adzuna.py   # Adzuna integration
│       └── manager.py  # JobSourceManager (orchestrates all sources)
├── config.yaml         # Search configuration
├── requirements.txt    # Python dependencies
├── Dockerfile
├── docker-compose.yml
└── .env.example        # Environment variable template
```
