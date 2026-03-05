# Job Search Alert System

Automated job alert system that monitors job boards for relevant postings in the Greater Vancouver area and sends Discord notifications for matching jobs.

## Features

- **Resume Parsing** — Extract skills, experience, and job titles from your PDF resume
- **Profile Management** — Set interests, target titles, and preferences via CLI
- **Smart Matching** — Score job listings against your profile (AI-enhanced matching optional)
- **Multi-Source Search** — Query JSearch (RapidAPI) and Adzuna APIs
- **Discord Notifications** — Get real-time alerts for high-relevance jobs
- **Daily Digest** — Summary of all discovered jobs below the alert threshold
- **Deduplication** — SQLite-backed tracking ensures you never see the same listing twice

## Setup

### Requirements

- Python 3.11+

### Installation

```bash
# Clone the repository
git clone https://github.com/Jaliea/jobsearch.git
cd jobsearch

# Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Configuration

1. **Environment variables** — Copy the example and fill in your API keys:

   ```bash
   cp .env.example .env
   ```

   Edit `.env` with your keys:
   - `JSEARCH_API_KEY` — RapidAPI key for JSearch
   - `ADZUNA_APP_ID` / `ADZUNA_API_KEY` — Adzuna credentials
   - `DISCORD_WEBHOOK_URL` — Discord webhook for notifications
   - `OPENAI_API_KEY` — (Optional) For AI-powered job matching

2. **Search settings** — Edit `config.yaml` to customize:
   - Target job titles and keywords
   - Search locations (defaults to Greater Vancouver area)
   - Remote job preferences
   - Schedule intervals
   - Matching thresholds
   - Notification limits

## Usage

### Load Your Resume

Parse a PDF resume to extract skills and experience:

```bash
python -m src.cli load-resume /path/to/your/resume.pdf
```

### Set Interests

Add manual keywords/interests for job matching:

```bash
python -m src.cli set-interests "event planning" "stakeholder management" "nonprofit"
```

### View Your Profile

Display the current profile including extracted skills, interests, and target titles:

```bash
python -m src.cli show-profile
```

### Update Target Job Titles

Override the default search titles from `config.yaml`:

```bash
python -m src.cli set-titles "program coordinator" "project coordinator" "people operations"
```

## Project Structure

```
jobsearch/
├── src/
│   ├── __init__.py          # Package init
│   ├── config.py            # Configuration loading (.env + config.yaml)
│   ├── database.py          # SQLite database setup and operations
│   ├── resume_parser.py     # PDF resume parsing and skill extraction
│   ├── profile.py           # Profile management
│   └── cli.py               # CLI commands
├── data/                    # Runtime data (SQLite DB, gitignored)
├── resumes/                 # Uploaded resumes (gitignored)
├── config.yaml              # Search and schedule configuration
├── .env.example             # Environment variables template
├── requirements.txt         # Python dependencies
└── pyproject.toml           # Project metadata
```

## Roadmap

The following features are planned for future updates:

- **Job source integrations** — JSearch and Adzuna API clients
- **Relevance scoring** — Keyword and AI-powered job matching
- **Discord notifications** — Rich embed messages with job details
- **Scheduler** — Automated polling with business/off-hours intervals
- **Daily digest** — Summary notifications for lower-score matches
