my job search starting March 2026

# JobSearch Alert System

Automated job search pipeline that scrapes the web for relevant postings, scores them against your profile, and sends matching alerts to Discord.

## How to Use This (for friends)

1. **Fork this repo** — click the "Fork" button on GitHub
2. **Edit `me/profile.yaml`** — this is the ONE file with all your settings:
   - `about.summary` — describe your background (the AI uses this)
   - `search.titles` — job titles you're looking for
   - `search.keywords` — skills and buzzwords to match
   - `search.locations` — where you want to work
   - `matching.preferred_industries` — industries you care about
   - `blacklist` — job types/keywords to filter out
   - `schedule` — when to check and your timezone
3. **Drop your resume** (PDF or TXT) in the `me/` folder
4. **Set up Discord** — create a Discord bot or webhook ([instructions below](#discord-setup))
5. **Deploy on Railway** — connect your fork and add environment variables ([instructions below](#deploy-on-railway))

That's it! The bot will check for jobs on your schedule and send matches to your Discord.

## Quick Start (local development)

```bash
# 1. Clone and install
git clone https://github.com/Jaliea/jobsearch.git
cd jobsearch
pip install -r requirements.txt

# 2. Configure
cp .env.example .env
# Edit .env with Gemini + Discord values
# Edit me/profile.yaml with your info and search preferences

# 3. (Optional) Load your resume and set skills
python -m src.cli load-resume me/resume.pdf
python -m src.cli set-skills "project management, coordination, stakeholder engagement"
python -m src.cli set-interests "program coordination, nonprofit, community outreach"

# 4. Test Discord webhook
python -m src.cli test-discord

# 5. Run a single check cycle
python -m src.cli check-now

# 6. Start the scheduler
python -m src.cli run
```

Drop your resume (`.pdf` or `.txt`) in `me/` so it can also be auto-loaded on startup.

Run the bot locally:

```bash
python -m src.cli run
```

## CLI Commands

| Command | Description |
|---------|-------------|
| `python -m src.cli run` | Start the scheduler (main run command) |
| `python -m src.cli check-now` | Run a single fetch → match → notify cycle |
| `python -m src.cli test-discord` | Send a test embed to verify webhook |
| `python -m src.cli fetch-jobs` | Fetch jobs via JobSpy only (no scoring/notifying) |
| `python -m src.cli load-resume <path>` | Load a resume (PDF or TXT), e.g. `me/resume.pdf` |
| `python -m src.cli set-skills "skill1, skill2"` | Set profile skills |
| `python -m src.cli set-interests "interest1, interest2"` | Set job interests |
| `python -m src.cli show-profile` | Display current profile |
| `python -m src.cli show-jobs` | List jobs in the database |

Add `-v` for verbose/debug logging.

## Matching System

Jobs are scored 0–100 based on weighted signals:

| Signal | Description |
|--------|-------------|
| **Title match** | Compares job title against your target titles. Handles normalization (coord. → coordinator, sr. → senior, etc.) |
| **Industry match** | Boosts jobs that match preferred industries from your profile |
| **Skills match** | Matches profile skills/interests (or fallback search keywords) against job description |
| **Description relevance** | Uses resume-derived keywords to measure overlap |
| **Feedback adjustment** | Learns from Discord reaction history (interested/applied/bad match) |
| **AI matching (optional)** | If Gemini is enabled, blends AI + keyword score using configured weights |

Jobs scoring above `min_score` (default 50) get individual Discord alerts. Jobs scoring 30–49 are included in the daily digest.

## Discord Setup {#discord-setup}

### Bot Mode (recommended)
1. Go to [discord.com/developers/applications](https://discord.com/developers/applications)
2. Click **New Application**, name it, go to the **Bot** tab
3. Click **Reset Token** and copy it → this is your `DISCORD_BOT_TOKEN`
4. Under **Privileged Gateway Intents**, enable **Message Content Intent**
5. Go to **OAuth2** → **URL Generator**, select `bot` scope with `Send Messages` + `Add Reactions` + `Read Message History` permissions
6. Open the generated URL to invite the bot to your server
7. Right-click your target channel → **Copy Channel ID** → this is your `DISCORD_CHANNEL_ID`

### Webhook Mode (simpler, no reactions)

1. Open your Discord server settings → **Integrations** → **Webhooks**
2. Click **New Webhook**, name it, and select a channel
3. Click **Copy Webhook URL**
4. Paste into `.env` as `DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...`

Alerts include rich embeds with:
- Job title and link
- Company, location, salary
- Job type, match score, source
- Color-coded by score (green ≥80, yellow 60–79, orange 50–59)

## Deploy on Railway

1. Go to [railway.com](https://railway.com) and sign in with GitHub
2. Click **New Project** → **Deploy from GitHub repo** → select your fork
3. Railway auto-detects the Dockerfile — no config needed
4. Go to your service's **Variables** tab and add:
   - `GEMINI_API_KEY` — get one free at [aistudio.google.com](https://aistudio.google.com/apikey)
   - `DISCORD_BOT_TOKEN` — from the Discord Developer Portal
   - `DISCORD_CHANNEL_ID` — right-click your channel → Copy Channel ID
5. Deploy! The bot starts automatically on Railway's schedule.

> **Tip:** Railway's free tier gives you 500 hours/month — more than enough for this bot.

## Configuration Reference

### `me/profile.yaml`

```yaml
about:
  summary: "Graduating university student with experience in operations coordination, event planning, research, and teaching. Entry-level (0-2 years professional experience)."

search:
  titles:
    - "Program Coordinator"
  keywords:
    - "coordination"
  locations:
    - "Vancouver, BC"
  include_remote: true
  remote_country: "Canada"
  remote_only: false
  radius_km: 28
  allowed_cities:
    - "Vancouver"

sources:
  jobspy:
    linkedin: true
    indeed: true
    glassdoor: true
    zip_recruiter: true
    results_per_site: 15
    country: "canada"

matching:
  min_score: 50
  use_ai_matching: true
  ai_weight: 0.6
  keyword_weight: 0.4
  max_feedback_boost: 10
  preferred_industries:
    - "tech"
    - "gaming"

notifications:
  daily_digest: true
  digest_time: "19:00"

schedule:
  check_times:
    - "12:00"
    - "18:00"
  timezone: "America/Vancouver"

blacklist:
  domains: []
  title_keywords: []
  description_keywords: []
  max_experience_years: 4
```

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `GEMINI_API_KEY` | No | Gemini key for AI matching/title generation/pitch generation |
| `DISCORD_BOT_TOKEN` | No | Discord bot token (enables reaction feedback mode) |
| `DISCORD_CHANNEL_ID` | No | Target channel for Discord bot mode |
| `DISCORD_WEBHOOK_URL` | No | Webhook URL for webhook mode notifications |
| `DATABASE_PATH` | No | SQLite DB path (default: `data/jobsearch.db`) |
| `CONFIG_PATH` | No | Config file path (default: `me/profile.yaml`) |

## Project Structure

```text
jobsearch/
├── me/
│   ├── profile.yaml     # Your personal search profile (edit this!)
│   └── (resume.pdf)     # Your resume goes here
├── src/
│   ├── cli.py           # CLI entry point with all commands
│   ├── main.py          # Main entry point (scheduler startup)
│   ├── config.py        # Config loader (.env + me/profile.yaml)
│   ├── database.py      # SQLite database (profile, jobs, notifications)
│   ├── profile.py       # Resume/skills/interests management
│   ├── matcher.py       # Hybrid matching engine (keyword + optional Gemini AI)
│   ├── notifier.py      # Discord webhook notifications
│   ├── scheduler.py     # APScheduler-based smart scheduling
│   ├── utils.py         # Rate limiter, text utilities
│   └── sources/
│       ├── base.py      # JobListing dataclass, BaseJobSource
│       ├── jobspy_source.py
│       └── manager.py   # JobSourceManager (JobSpy orchestration)
├── requirements.txt     # Python dependencies
├── Dockerfile
├── docker-compose.yml
└── .env.example         # Environment variable template
```
