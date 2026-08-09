# JobSearch Alert System

Automated job search pipeline that scrapes job boards for relevant postings, scores them against your profile using AI, and sends matching alerts to Discord @ 12pm & 6pm.

## Quick Start

1. **Fork this repo** on GitHub
2. **Edit `me/profile.yaml`** — your entire search profile lives in this one file:
   - `about.summary` — describe your background (the AI uses this)
   - `search.titles` — job titles you're looking for
   - `search.keywords` — skills and buzzwords to match
   - `search.locations` — where you want to work
   - `matching.preferred_industries` — industries you care about
   - `blacklist` — job types/keywords to filter out
   - `schedule` — when to check and your timezone
3. **Drop your resume** (PDF or TXT) in the `me/` folder
4. **Set up a Discord bot** to receive alerts ([instructions below](#discord-setup))
5. **Deploy on Railway:**
   - Go to [railway.com](https://railway.com) and sign in with GitHub
   - Click **New Project** → **Deploy from GitHub repo** → select your fork
   - Railway auto-detects the Dockerfile — no extra config needed
   - Add these variables in the **Variables** tab:

   | Variable | Where to get it |
   |----------|----------------|
   | `GEMINI_API_KEY` | Free at [aistudio.google.com/apikey](https://aistudio.google.com/apikey) — powers AI matching and job scoring |
   | `DISCORD_BOT_TOKEN` | From the Discord Developer Portal ([setup below](#discord-setup)) |
   | `DISCORD_CHANNEL_ID` | Right-click your Discord channel → Copy Channel ID |

   - Hit **Deploy** — the bot starts automatically and checks for jobs on your configured schedule.

> **Note:** Do NOT set `CONFIG_PATH` — the default (`me/profile.yaml`) is correct. Only set it if you move the config file.

## Discord Setup

### Bot Mode (recommended)

Bot mode enables emoji reactions on job alerts so the bot learns your preferences over time.

1. Go to [discord.com/developers/applications](https://discord.com/developers/applications)
2. Click **New Application**, name it, go to the **Bot** tab
3. Click **Reset Token** and copy it → this is your `DISCORD_BOT_TOKEN`
4. Under **Privileged Gateway Intents**, enable **Message Content Intent**
5. Go to **OAuth2** → **URL Generator**, select `bot` scope with `Send Messages`, `Add Reactions`, and `Read Message History` permissions
6. Open the generated URL to invite the bot to your server
7. Right-click your target channel → **Copy Channel ID** → this is your `DISCORD_CHANNEL_ID`
8. For any extra `search_streams` you add, invite/allow the bot in that stream's channel too, with `Send Messages`, `Add Reactions`, and `Read Message History`; set the channel ID in the stream's `channel_env` variable

### Webhook Mode (simpler, no reactions)

1. Open your Discord server settings → **Integrations** → **Webhooks**
2. Click **New Webhook**, name it, and select a channel
3. Click **Copy Webhook URL**
4. Set `DISCORD_WEBHOOK_URL` in your Railway variables (or `.env` locally)
5. For any extra `search_streams` you add, create a webhook in that stream's destination channel and set the URL in the stream's `webhook_env` variable

## How It Works

The bot scrapes LinkedIn and Indeed via JobSpy, then scores each listing 0–100 against your profile:

| Signal | Description |
|--------|-------------|
| **Title match** | Compares job title against your target titles with normalization (coord. → coordinator, sr. → senior, etc.) |
| **Industry match** | Boosts jobs in your preferred industries |
| **Skills match** | Matches your skills/interests against the job description |
| **Description relevance** | Measures keyword overlap between your resume and the posting |
| **Feedback loop** | Learns from your Discord reactions (👀 interested, 🤩 applied, 🚫 bad match) |
| **AI scoring** | Optional Gemini-powered scoring that evaluates desire + capability fit |

Jobs scoring above `min_score` (default 50) get individual Discord alerts. Jobs scoring 30–49 go into the daily digest.

Alerts include rich embeds with job title, company, location, salary, match score, and an AI-generated pitch for why you're a good fit — color-coded by score (green ≥80, yellow 60–79, orange 50–59).

## Configuration Reference

All settings live in `me/profile.yaml`:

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

search_streams:
  - name: "NYC / Remote-US"
    enabled: true
    country: "usa"
    locations:
      - "New York, NY"
    include_remote: true
    remote_only: false
    allowed_cities:
      - "New York"
      - "Brooklyn"
      - "Remote"
    check_times:
      - "10:00"
    channel_env: "DISCORD_NYC_CHANNEL_ID"
    webhook_env: "DISCORD_NYC_WEBHOOK_URL"

sources:
  jobspy:
    linkedin: true
    indeed: true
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

### Environment Variables

Set these in Railway's **Variables** tab (or in `.env` for local development):

| Variable | Required | Description |
|----------|----------|-------------|
| `GEMINI_API_KEY` | No | Gemini key for AI matching/title generation/pitch generation |
| `DISCORD_BOT_TOKEN` | No | Discord bot token (enables reaction feedback mode) |
| `DISCORD_CHANNEL_ID` | No | Target channel for Discord bot mode |
| `DISCORD_WEBHOOK_URL` | No | Webhook URL for webhook mode notifications |
| `DATABASE_PATH` | No | SQLite DB path (default: `data/jobsearch.db`) |
| `CONFIG_PATH` | No | Config file path (default: `me/profile.yaml`) |

## Local Development

```bash
git clone https://github.com/Jaliea/jobsearch.git
cd jobsearch
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your API keys
python -m src.cli run
```

### CLI Commands

| Command | Description |
|---------|-------------|
| `python -m src.cli run` | Start the scheduler (main run command) |
| `python -m src.cli check-now` | Run a single fetch → match → notify cycle |
| `python -m src.cli check-now --demo` | Run the full pipeline on bundled **fake** listings (no scraping, no API keys) — ideal for demos, screenshots, and recordings |
| `python -m src.cli test-discord` | Send a test embed to verify webhook |
| `python -m src.cli fetch-jobs` | Fetch jobs via JobSpy only (no scoring/notifying) |
| `python -m src.cli load-resume <path>` | Load a resume (PDF or TXT), e.g. `me/resume.pdf` |
| `python -m src.cli set-skills "skill1, skill2"` | Set profile skills |
| `python -m src.cli set-interests "interest1, interest2"` | Set job interests |
| `python -m src.cli show-profile` | Display current profile |
| `python -m src.cli show-jobs` | List jobs in the database |

Add `-v` for verbose/debug logging.

## Demo Mode

Want to show the bot off — a screen recording, a TikTok/Short, screenshots for a portfolio — without exposing real job postings or needing any API keys?

```bash
python -m src.cli check-now --demo
```

This runs the **entire pipeline** (score → color-code → Discord alert → daily digest) on a bundled set of seven fictional listings (`src/sources/demo_data.py`). It's:

- **Private** — every company, URL, and salary is made up. No real postings, no logos to blur.
- **Repeatable** — the same jobs and scores every run, so you can re-shoot a take until it's clean.
- **Zero-config** — works with no `GEMINI_API_KEY` and no resume. Add a `DISCORD_WEBHOOK_URL` (or bot token) to see the alerts land in Discord; without one it just prints the scored table.

The demo set is designed to show the full color spread: two green (≥80), two yellow (60–79), one orange (50–59), and two that drop into the 30–49 daily digest. Edit `src/sources/demo_data.py` to customize the fake jobs or scores.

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
