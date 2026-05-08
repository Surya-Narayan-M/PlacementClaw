#!/usr/bin/env python3
"""
PlacementClaw — Ghost Detector
Triggered by: openclaw cron daily at 09:00 IST
Reads: config.json, USER.md, applications (SQLite)
Writes: applications notes (optional)
Sends: Telegram follow-up drafts with inline buttons
Exits: 0 on success, 1 on failure
"""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
sys.path.insert(0, str(WORKSPACE / "skills"))

from shared.config import load_config, load_profile
from shared.db import get_conn, transaction
from shared.logger import SkillLogger
from shared.ollama import call_ollama, OllamaUnavailableError
from shared.telegram import send_message


def parse_args():
    """Parse CLI args. Returns argparse.Namespace; never raises."""
    parser = argparse.ArgumentParser(description="PlacementClaw — Ghost Detector")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all logic but skip SQLite writes and Telegram sends. Prints what would happen instead.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print extra detail: SQL queries and Ollama prompts.",
    )
    return parser.parse_args()


def get_ghosted_applications(conn, threshold_days: int) -> list[dict]:
    """
    Fetch ghosted applications older than threshold days.
    Returns list of dicts; raises sqlite3.Error on failure.
    """
    query = (
        "SELECT * FROM applications "
        "WHERE status='applied' "
        "AND applied_at < date('now', ?) "
        "AND replied_at IS NULL"
    )
    rows = conn.execute(query, (f"-{threshold_days} days",)).fetchall()
    return [dict(row) for row in rows]


def generate_followup_draft(job: dict, profile: dict, config: dict, log: SkillLogger) -> str:
    """
    Generate a follow-up draft using Ollama.
    Returns draft text; returns template on Ollama failure.
    """
    prompt = (
        "Write a short, polite follow-up email draft.\n"
        f"Company: {job.get('company')}\n"
        f"Role: {job.get('role')}\n"
        f"Student Name: {profile.get('name')}\n"
    )
    log.info("OLLAMA", f"Calling {config.get('ollama_model')} — prompt: {len(prompt)} chars")
    try:
        response = call_ollama(prompt, "", config)
        if response:
            return response
    except OllamaUnavailableError as exc:
        log.warn("OLLAMA", f"Ollama unavailable: {exc}")

    return (
        "Hello,\n\n"
        "I hope you are doing well. I wanted to follow up on my application and "
        "check if there is any update on the process. I remain very interested in the role.\n\n"
        "Thanks,\n"
        f"{profile.get('name') or 'Your Name'}"
    )


def send_ghost_alert(job: dict, draft: str, config: dict, log: SkillLogger, dry_run: bool) -> None:
    """
    Send ghost follow-up alert via Telegram.
    Returns None; skips send on dry-run.
    """
    message = (
        f"👻 Ghosted: *{job.get('company')}* — {job.get('role')}\n\n"
        f"Follow-up draft:\n{draft}"
    )
    reply_markup = {
        "inline_keyboard": [[
            {"text": "Send ✉️", "callback_data": f"followup_send:{job.get('id')}"},
            {"text": "Dismiss ✗", "callback_data": f"followup_dismiss:{job.get('id')}"},
        ]]
    }

    if dry_run:
        log.dry_run("send Telegram message", message)
        return

    send_message(message, config, reply_markup=reply_markup)


def main() -> None:
    """Main entry point. Returns None; exits with code 0 on success, 1 on failure."""
    args = parse_args()
    log = SkillLogger("ghost_detector", verbose=args.verbose)

    log.section("PlacementClaw -- Ghost Detector")
    log.info("START", f"dry_run={args.dry_run}, verbose={args.verbose}")

    try:
        config = load_config()
        profile = load_profile()
        conn = get_conn(WORKSPACE)
        threshold = int(config.get("ghost_threshold_days", 10))

        ghosted = get_ghosted_applications(conn, threshold)
        log.info("GHOST", f"Found {len(ghosted)} ghosted applications")

        for job in ghosted:
            draft = generate_followup_draft(job, profile, config, log)
            send_ghost_alert(job, draft, config, log, args.dry_run)

        log.info("DONE", "Ghost detection complete")
        sys.exit(0)
    except KeyboardInterrupt:
        log.info("INTERRUPTED", "Ctrl+C received, exiting cleanly")
        sys.exit(0)
    except Exception as exc:
        log.critical("SKILL_CRASH", f"{type(exc).__name__}: {exc}")
        try:
            if not args.dry_run:
                config = load_config()
                send_message(
                    f"⚠️ PlacementClaw skill crashed: ghost_detector\nError: {str(exc)[:200]}",
                    config,
                )
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
