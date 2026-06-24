"""CLI entry point for JobSearch Alert System."""
import argparse
import logging
import sys
from pathlib import Path


def setup_logging(verbose: bool = False):
    Path("data").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler("data/jobsearch.log"),
        ],
    )


def cmd_load_resume(args):
    from src.config import Config
    from src.database import Database
    from src.profile import ProfileManager

    config = Config()
    db = Database(config.database_path)
    pm = ProfileManager(db)
    text = pm.load_resume(args.path)
    if text:
        print(f"Resume loaded: {len(text)} characters extracted")
    else:
        print("Failed to load resume")
    db.close()


def cmd_set_interests(args):
    from src.config import Config
    from src.database import Database
    from src.profile import ProfileManager

    config = Config()
    db = Database(config.database_path)
    pm = ProfileManager(db)
    interests = [i.strip() for i in args.interests.split(",") if i.strip()]
    pm.set_interests(interests)
    print(f"Set {len(interests)} interest(s): {', '.join(interests)}")
    db.close()


def cmd_set_skills(args):
    from src.config import Config
    from src.database import Database
    from src.profile import ProfileManager

    config = Config()
    db = Database(config.database_path)
    pm = ProfileManager(db)
    skills = [s.strip() for s in args.skills.split(",") if s.strip()]
    pm.set_skills(skills)
    print(f"Set {len(skills)} skill(s): {', '.join(skills)}")
    db.close()


def cmd_show_profile(args):
    from src.config import Config
    from src.database import Database

    config = Config()
    db = Database(config.database_path)
    profile = db.get_profile()

    print("\n=== User Profile ===")
    resume = profile.get("resume_text", "")
    print(f"Resume: {'Loaded' if resume else 'Not loaded'} ({len(resume)} chars)")
    print(f"Skills: {', '.join(profile.get('skills', [])) or 'None'}")
    print(f"Interests: {', '.join(profile.get('interests', [])) or 'None'}")
    print(f"Target titles: {', '.join(profile.get('target_titles', [])) or 'None'}")
    print()
    db.close()


def cmd_fetch_jobs(args):
    from src.config import Config
    from src.database import Database
    from src.sources.manager import JobSourceManager

    config = Config()
    db = Database(config.database_path)
    manager = JobSourceManager(config, db)
    jobs = manager.fetch_new_jobs()
    print(f"\nFetched {len(jobs)} new job(s)")
    for j in jobs[:10]:
        print(f"  - {j.title} at {j.company or 'Unknown'} ({j.source})")
    if len(jobs) > 10:
        print(f"  ... and {len(jobs) - 10} more")
    db.close()


def cmd_check_now(args):
    from src.config import Config
    from src.database import Database
    from src.sources.manager import JobSourceManager
    from src.matcher import JobMatcher
    from src.notifier import DiscordNotifier

    config = Config()
    db = Database(config.database_path)
    source_manager = JobSourceManager(config, db)
    matcher = JobMatcher(db, config)
    notifier = DiscordNotifier(config.discord_webhook_url, config, db)

    print("Fetching new jobs...")
    new_jobs = source_manager.fetch_new_jobs()
    print(f"Found {len(new_jobs)} new job(s)")

    if not new_jobs:
        print("No new jobs found.")
        db.close()
        return

    print("Scoring jobs...")
    scored = matcher.score_batch(new_jobs)

    min_score = config.matching.min_score
    qualified = [(job, score) for job, score in scored if score >= min_score]
    print(f"{len(qualified)} job(s) above threshold ({min_score})")

    print("\nAll scored jobs:")
    for job, score in scored:
        marker = "✓" if score >= min_score else " "
        print(f"  [{marker}] {score:5.1f}  {job.title} at {job.company or 'Unknown'}")

    if qualified and config.has_discord():
        print(f"\nSending {len(qualified)} notification(s)...")
        sent_ids = notifier.send_batch(qualified)
        print(f"Sent {len(sent_ids)} Discord notification(s)")

        sent_set = set(sent_ids)
        job_ids = []
        for job, _ in qualified:
            if job.external_id not in sent_set:
                continue
            row = db.conn.execute(
                "SELECT id FROM jobs WHERE external_id = ?", (job.external_id,)
            ).fetchone()
            if row:
                job_ids.append(row["id"])
        db.mark_notified(job_ids)
    elif not config.has_discord():
        print("\nNo Discord webhook configured — skipping notifications")

    db.close()


def cmd_test_discord(args):
    from src.config import Config
    from src.database import Database
    from src.notifier import DiscordNotifier

    config = Config()
    if not config.has_discord():
        print("Error: DISCORD_WEBHOOK_URL not set in .env")
        sys.exit(1)

    db = Database(config.database_path)
    notifier = DiscordNotifier(config.discord_webhook_url, config, db)
    print("Sending test message to Discord...")
    if notifier.send_test():
        print("Test message sent successfully!")
    else:
        print("Failed to send test message. Check your webhook URL.")
        sys.exit(1)
    db.close()


def cmd_show_jobs(args):
    from src.config import Config
    from src.database import Database

    config = Config()
    db = Database(config.database_path)
    jobs = db.get_all_jobs(limit=args.limit)

    if not jobs:
        print("No jobs in database.")
        db.close()
        return

    print(f"\n=== Recent Jobs ({len(jobs)}) ===")
    for j in jobs:
        notified = "📬" if j.get("notified") else "  "
        score = j.get("score")
        score_str = f"{score:5.1f}" if score is not None else "  N/A"
        print(f"  {notified} [{score_str}] {j['title']} at {j.get('company') or 'Unknown'} ({j['source']})")
    print()
    db.close()


def cmd_run(args):
    from src.main import main
    main()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jobsearch",
        description="JobSearch Alert System — find and get notified about relevant jobs",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    sub = parser.add_subparsers(dest="command", help="Available commands")

    p_resume = sub.add_parser("load-resume", help="Load a resume (PDF or TXT)")
    p_resume.add_argument("path", help="Path to resume file")
    p_resume.set_defaults(func=cmd_load_resume)

    p_interests = sub.add_parser("set-interests", help="Set job interests (comma-separated)")
    p_interests.add_argument("interests", help="Comma-separated interests")
    p_interests.set_defaults(func=cmd_set_interests)

    p_skills = sub.add_parser("set-skills", help="Set skills (comma-separated)")
    p_skills.add_argument("skills", help="Comma-separated skills")
    p_skills.set_defaults(func=cmd_set_skills)

    p_profile = sub.add_parser("show-profile", help="Show current profile")
    p_profile.set_defaults(func=cmd_show_profile)

    p_fetch = sub.add_parser("fetch-jobs", help="Fetch jobs from all sources")
    p_fetch.set_defaults(func=cmd_fetch_jobs)

    p_jobs = sub.add_parser("show-jobs", help="Show jobs in database")
    p_jobs.add_argument("-n", "--limit", type=int, default=50, help="Max jobs to show")
    p_jobs.set_defaults(func=cmd_show_jobs)

    p_check = sub.add_parser("check-now", help="Run a single fetch+match+notify cycle")
    p_check.set_defaults(func=cmd_check_now)

    p_test = sub.add_parser("test-discord", help="Send a test message to Discord")
    p_test.set_defaults(func=cmd_test_discord)

    p_run = sub.add_parser("run", help="Start the scheduler (main run command)")
    p_run.set_defaults(func=cmd_run)

    return parser


def cli_main():
    parser = build_parser()
    args = parser.parse_args()
    setup_logging(getattr(args, "verbose", False))

    if not args.command:
        parser.print_help()
        sys.exit(1)

    args.func(args)


if __name__ == "__main__":
    cli_main()
