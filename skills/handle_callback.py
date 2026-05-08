#!/usr/bin/env python3
"""
PlacementClaw — Callback Handler
Triggered by: OpenClaw callback_query (Apply/Skip/Followup)
Reads: config.json, pending_jobs (SQLite), applications (SQLite)
Writes: applications (SQLite)
Sends: Telegram confirmation messages
Exits: 0 on success, 1 on failure
"""

import argparse
import hashlib
import os
import re
import subprocess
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
    parser = argparse.ArgumentParser(description="PlacementClaw — Callback Handler")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all logic but skip SQLite writes and Telegram sends. Prints what would happen instead.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print extra detail for debugging.",
    )
    parser.add_argument(
        "action",
        choices=["apply", "skip", "followup_send", "followup_dismiss"],
        help="Action to take: apply, skip, followup_send, or followup_dismiss",
    )
    parser.add_argument("job_id", type=int, help="Pending job ID or application ID")
    return parser.parse_args()


def _slugify(value: str) -> str:
    """Convert a string into a URL-friendly slug. Returns string; never raises."""
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _fetch_pending_job(conn, job_id: int) -> dict | None:
    """Fetch a pending job by ID. Returns dict or None; returns None if missing."""
    row = conn.execute("SELECT * FROM pending_jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(row) if row else None


def _fetch_application(conn, app_id: int) -> dict | None:
    """Fetch an application by ID. Returns dict or None; returns None if missing."""
    row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
    return dict(row) if row else None


def _extract_skill_tags(jd_text: str, config: dict, log: SkillLogger) -> str:
    """
    Extract skill tags from JD text using Ollama.
    Returns comma-separated string; returns "" on failure.
    """
    if not jd_text or not jd_text.strip():
        return ""

    prompt = (
        "Extract a comma-separated list of technical skills from this JD. "
        "Return only the list, nothing else.\n\n" + jd_text[:2000]
    )
    try:
        response = call_ollama(prompt, "", config).strip()
        # Clean up — take first line only, strip quotes
        first_line = response.split("\n")[0].strip().strip('"').strip("'")
        return first_line[:500]
    except OllamaUnavailableError as exc:
        log.warn("OLLAMA", f"Ollama unavailable for skill extraction: {exc}")
        return ""
    except Exception as exc:
        log.warn("OLLAMA", f"Skill extraction failed: {exc}")
        return ""


def _compute_relevance(jd_text: str, profile: dict) -> int:
    """
    Compute relevance score 0-100 from JD and profile keywords.
    Returns int; returns 0 on empty input.
    """
    if not jd_text:
        return 0
    tokens = set(re.findall(r"[a-z0-9]+", jd_text.lower()))
    keywords = {k.lower() for k in (profile.get("resume_keywords") or []) if k}
    if not keywords:
        return 0
    overlap = len(tokens & keywords)
    return min(100, int((overlap / max(1, len(keywords))) * 100))


def handle_apply(job_id: int, conn, config: dict, log: SkillLogger, dry_run: bool) -> None:
    """
    Handle Apply action.
    Returns None; raises sqlite3.Error on DB failures.
    """
    job = _fetch_pending_job(conn, job_id)
    if not job:
        log.error("NOT_FOUND", f"pending_jobs id={job_id} not found")
        return

    # Extract skill tags and compute relevance
    jd_text = job.get("jd_text") or ""
    profile = load_profile()
    skill_tags = _extract_skill_tags(jd_text, config, log)
    relevance_score = _compute_relevance(jd_text, profile)

    row = {
        "company": job.get("company"),
        "role": job.get("role"),
        "platform": job.get("platform"),
        "jd_url": job.get("jd_url"),
        "ctc_range": job.get("ctc_range"),
        "deadline": job.get("deadline"),
        "location": job.get("location"),
        "status": "applied",
        "applied_at": datetime.utcnow().date().isoformat(),
        "replied_at": None,
        "last_checked": datetime.utcnow().date().isoformat(),
        "skill_tags": skill_tags,
        "relevance_score": relevance_score,
        "warning_flags": "",
        "notes": "apply_callback",
    }

    if dry_run:
        log.dry_run("write to SQLite applications", str(row))
        log.dry_run("send Telegram", "✅ Logged. Cover letter being drafted...")
        log.dry_run("run app_drafter", f"python skills/app_drafter.py {job_id}")
        log.dry_run("run intel_builder", f"python skills/intel_builder.py \"{job.get('company')}\"")
        return

    log.info("SQLITE_WRITE", f"Inserting application for {row['company']} - {row['role']}")
    with transaction(conn) as cursor:
        cursor.execute(
            """
            INSERT INTO applications
            (company, role, platform, jd_url, ctc_range, deadline, location, status,
             applied_at, replied_at, last_checked, skill_tags, relevance_score, warning_flags, notes)
            VALUES
            (:company, :role, :platform, :jd_url, :ctc_range, :deadline, :location, :status,
             :applied_at, :replied_at, :last_checked, :skill_tags, :relevance_score, :warning_flags, :notes)
            """,
            row,
        )
    log.info("SQLITE_OK", "Application inserted")

    send_message("✅ Logged. Cover letter being drafted...", config)

    # Trigger app_drafter in background
    try:
        subprocess.Popen(
            [
                sys.executable,
                str(WORKSPACE / "skills" / "app_drafter.py"),
                str(job_id),
            ],
            cwd=str(WORKSPACE),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        log.info("SUBPROCESS", f"Triggered app_drafter.py {job_id}")
    except Exception as exc:
        log.warn("SUBPROCESS", f"Failed to launch app_drafter.py: {exc}")

    # Trigger intel_builder in background
    company = job.get("company", "").strip()
    if company:
        try:
            subprocess.Popen(
                [
                    sys.executable,
                    str(WORKSPACE / "skills" / "intel_builder.py"),
                    company,
                ],
                cwd=str(WORKSPACE),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            log.info("SUBPROCESS", f"Triggered intel_builder.py \"{company}\"")
        except Exception as exc:
            log.warn("SUBPROCESS", f"Failed to launch intel_builder.py: {exc}")


def handle_skip(job_id: int, conn, config: dict, log: SkillLogger, dry_run: bool) -> None:
    """
    Handle Skip action.
    Returns None; raises sqlite3.Error on DB failures.
    """
    job = _fetch_pending_job(conn, job_id)
    if not job:
        log.error("NOT_FOUND", f"pending_jobs id={job_id} not found")
        return

    row = {
        "company": job.get("company"),
        "role": job.get("role"),
        "platform": job.get("platform"),
        "jd_url": job.get("jd_url"),
        "ctc_range": job.get("ctc_range"),
        "deadline": job.get("deadline"),
        "location": job.get("location"),
        "status": "skipped",
        "applied_at": datetime.utcnow().date().isoformat(),
        "replied_at": None,
        "last_checked": datetime.utcnow().date().isoformat(),
        "skill_tags": "",
        "relevance_score": None,
        "warning_flags": "",
        "notes": "skip_callback",
    }

    if dry_run:
        log.dry_run("write to SQLite applications", str(row))
        log.dry_run("send Telegram", "✗ Skipped.")
        return

    log.info("SQLITE_WRITE", f"Inserting skipped application for {row['company']} - {row['role']}")
    with transaction(conn) as cursor:
        cursor.execute(
            """
            INSERT INTO applications
            (company, role, platform, jd_url, ctc_range, deadline, location, status,
             applied_at, replied_at, last_checked, skill_tags, relevance_score, warning_flags, notes)
            VALUES
            (:company, :role, :platform, :jd_url, :ctc_range, :deadline, :location, :status,
             :applied_at, :replied_at, :last_checked, :skill_tags, :relevance_score, :warning_flags, :notes)
            """,
            row,
        )
    log.info("SQLITE_OK", "Skipped application inserted")

    send_message("✗ Skipped.", config)


def handle_followup_send(app_id: int, conn, config: dict, log: SkillLogger, dry_run: bool) -> None:
    """
    Handle follow-up send action from ghost detector.
    Returns None; raises sqlite3.Error on DB failures.
    """
    app = _fetch_application(conn, app_id)
    if not app:
        log.error("NOT_FOUND", f"applications id={app_id} not found")
        return

    if dry_run:
        log.dry_run("update application notes", f"id={app_id}, notes=followup_sent")
        log.dry_run("send Telegram", f"✉️ Follow-up marked as sent for {app.get('company')}")
        return

    log.info("SQLITE_WRITE", f"Marking follow-up sent for {app.get('company')}")
    with transaction(conn) as cursor:
        cursor.execute(
            """
            UPDATE applications
            SET notes = COALESCE(notes, '') || ' | followup_sent_' || date('now'),
                last_checked = date('now')
            WHERE id = ?
            """,
            (app_id,),
        )
    log.info("SQLITE_OK", "Follow-up marked")

    send_message(
        f"✉️ Follow-up marked as sent for *{app.get('company')}* — {app.get('role')}.\n"
        "Copy the draft above and send it manually via email.",
        config,
    )


def handle_followup_dismiss(app_id: int, conn, config: dict, log: SkillLogger, dry_run: bool) -> None:
    """
    Handle follow-up dismiss action from ghost detector.
    Returns None; raises sqlite3.Error on DB failures.
    """
    app = _fetch_application(conn, app_id)
    if not app:
        log.error("NOT_FOUND", f"applications id={app_id} not found")
        return

    if dry_run:
        log.dry_run("update application status", f"id={app_id}, status=ghosted")
        log.dry_run("send Telegram", f"✗ Dismissed follow-up for {app.get('company')}")
        return

    log.info("SQLITE_WRITE", f"Dismissing follow-up for {app.get('company')}")
    with transaction(conn) as cursor:
        cursor.execute(
            """
            UPDATE applications
            SET status = 'ghosted',
                notes = COALESCE(notes, '') || ' | followup_dismissed_' || date('now'),
                last_checked = date('now')
            WHERE id = ?
            """,
            (app_id,),
        )
    log.info("SQLITE_OK", "Follow-up dismissed, marked as ghosted")

    send_message(
        f"✗ Dismissed follow-up for *{app.get('company')}* — {app.get('role')}. Marked as ghosted.",
        config,
    )


def main() -> None:
    """Main entry point. Returns None; exits with code 0 on success, 1 on failure."""
    args = parse_args()
    log = SkillLogger("handle_callback", verbose=args.verbose)

    log.section("PlacementClaw -- Callback Handler")
    log.info("START", f"action={args.action}, job_id={args.job_id}, dry_run={args.dry_run}")

    try:
        config = load_config()
        conn = get_conn(WORKSPACE)

        if args.action == "apply":
            handle_apply(args.job_id, conn, config, log, args.dry_run)
        elif args.action == "skip":
            handle_skip(args.job_id, conn, config, log, args.dry_run)
        elif args.action == "followup_send":
            handle_followup_send(args.job_id, conn, config, log, args.dry_run)
        elif args.action == "followup_dismiss":
            handle_followup_dismiss(args.job_id, conn, config, log, args.dry_run)

        log.info("DONE", "Callback handled")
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
                    f"⚠️ PlacementClaw skill crashed: handle_callback\nError: {str(exc)[:200]}",
                    config,
                )
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
