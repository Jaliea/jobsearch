import argparse
import sys

from .config import load_config
from .database import Database
from .profile import ProfileManager


def get_manager() -> ProfileManager:
    config = load_config()
    db = Database(config.db_path)
    db.init_db()
    return ProfileManager(db, config)


def cmd_load_resume(args: argparse.Namespace) -> None:
    manager = get_manager()
    print(f"Parsing resume: {args.pdf_path}")
    try:
        result = manager.load_resume(args.pdf_path)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"\nResume loaded successfully.")
    print(f"\nExtracted {len(result['skills'])} skills:")
    for skill in result["skills"]:
        print(f"  - {skill}")

    if result["job_titles"]:
        print(f"\nDetected job titles:")
        for title in result["job_titles"]:
            print(f"  - {title}")

    if result["education"]:
        print(f"\nEducation:")
        for edu in result["education"]:
            print(f"  - {edu}")

    if result["experience_summary"]:
        print(f"\nExperience summary (first few lines):")
        lines = result["experience_summary"].split("\n")[:5]
        for line in lines:
            print(f"  {line}")


def cmd_set_interests(args: argparse.Namespace) -> None:
    manager = get_manager()
    manager.set_interests(args.interests)
    print(f"Interests updated ({len(args.interests)} items):")
    for interest in args.interests:
        print(f"  - {interest}")


def cmd_show_profile(args: argparse.Namespace) -> None:
    manager = get_manager()
    profile = manager.get_profile_summary()

    print("=" * 50)
    print("  Job Search Profile")
    print("=" * 50)

    if profile["resume_loaded"]:
        print(f"\nResume: {profile.get('resume_path', 'loaded')}")
    else:
        print("\nResume: not loaded (use 'load-resume' command)")

    print(f"\nTarget Titles ({len(profile['target_titles'])}):")
    for title in profile["target_titles"]:
        print(f"  - {title}")

    print(f"\nSkills ({len(profile['skills'])}):")
    if profile["skills"]:
        for skill in profile["skills"]:
            print(f"  - {skill}")
    else:
        print("  (none extracted yet)")

    print(f"\nInterests ({len(profile['interests'])}):")
    if profile["interests"]:
        for interest in profile["interests"]:
            print(f"  - {interest}")
    else:
        print("  (none set yet — use 'set-interests' command)")

    if profile["experience_summary"]:
        print(f"\nExperience Summary:")
        lines = profile["experience_summary"].split("\n")[:5]
        for line in lines:
            print(f"  {line}")

    if profile.get("updated_at"):
        print(f"\nLast updated: {profile['updated_at']}")

    print()


def cmd_set_titles(args: argparse.Namespace) -> None:
    manager = get_manager()
    manager.update_target_titles(args.titles)
    print(f"Target titles updated ({len(args.titles)} items):")
    for title in args.titles:
        print(f"  - {title}")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="jobsearch",
        description="Job Search Alert System — Profile Management",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_resume = subparsers.add_parser(
        "load-resume",
        help="Parse and load a PDF resume into your profile",
    )
    p_resume.add_argument("pdf_path", help="Path to the PDF resume file")
    p_resume.set_defaults(func=cmd_load_resume)

    p_interests = subparsers.add_parser(
        "set-interests",
        help="Set manual interests/keywords for job matching",
    )
    p_interests.add_argument(
        "interests",
        nargs="+",
        help="Interest keywords (e.g. 'event planning' 'nonprofit')",
    )
    p_interests.set_defaults(func=cmd_set_interests)

    p_profile = subparsers.add_parser(
        "show-profile",
        help="Display the current job search profile",
    )
    p_profile.set_defaults(func=cmd_show_profile)

    p_titles = subparsers.add_parser(
        "set-titles",
        help="Update target job titles to search for",
    )
    p_titles.add_argument(
        "titles",
        nargs="+",
        help="Job titles (e.g. 'program coordinator' 'project coordinator')",
    )
    p_titles.set_defaults(func=cmd_set_titles)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
