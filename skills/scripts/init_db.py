#!/usr/bin/env python3
"""
PlacementClaw — Init DB
Creates the placements.db schema and optional test seeds.
"""

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
import os

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
sys.path.insert(0, str(WORKSPACE / "skills"))

from shared.db import get_conn, transaction
from shared.logger import SkillLogger


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS applications (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    company         TEXT NOT NULL,
    role            TEXT NOT NULL,
    platform        TEXT NOT NULL,
    jd_url          TEXT,
    ctc_range       TEXT,
    deadline        DATE,
    location        TEXT,
    status          TEXT NOT NULL DEFAULT 'applied',
    applied_at      DATE NOT NULL,
    replied_at      DATE,
    last_checked    DATE,
    skill_tags      TEXT,
    relevance_score INTEGER,
    warning_flags   TEXT,
    notes           TEXT
);

CREATE TABLE IF NOT EXISTS jobs_seen (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_hash        TEXT UNIQUE NOT NULL,
    first_seen      DATE NOT NULL,
    filter_result   TEXT NOT NULL DEFAULT 'passed',
    filter_reason   TEXT
);

CREATE TABLE IF NOT EXISTS pending_jobs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    company         TEXT NOT NULL,
    role            TEXT NOT NULL,
    platform        TEXT NOT NULL,
    jd_url          TEXT,
    ctc_range       TEXT,
    deadline        DATE,
    location        TEXT,
    jd_text         TEXT,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
    expires_at      DATETIME
);
"""


def parse_args():
    """Parse CLI args. Returns argparse.Namespace; never raises."""
    parser = argparse.ArgumentParser(description="PlacementClaw — Init DB")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run logic but skip SQLite writes. Prints what would happen instead.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print extra detail for debugging.",
    )
    parser.add_argument(
        "--seed-ghost-test",
        action="store_true",
        help="Seed one 15-day-old applied application for ghost detection.",
    )
    parser.add_argument(
        "--seed-digest-test",
        action="store_true",
        help="Seed deterministic data for weekly digest testing.",
    )
    parser.add_argument(
        "--seed-full-test",
        action="store_true",
        help="Seed a full end-to-end test dataset.",
    )
    return parser.parse_args()


def _iso_date(days_ago: int) -> str:
    """Return an ISO date string N days ago. Returns string; never raises."""
    return (datetime.utcnow() - timedelta(days=days_ago)).date().isoformat()


def create_schema(conn, log: SkillLogger, dry_run: bool) -> None:
    """Create SQLite schema. Returns None; raises sqlite3.Error on failure."""
    if dry_run:
        log.dry_run("create schema", "Would execute schema SQL")
        return
    log.info("SQLITE_WRITE", "Creating schema in placements.db")
    with transaction(conn) as cursor:
        cursor.executescript(SCHEMA_SQL)
    log.info("SQLITE_OK", "Schema created or verified")


def seed_ghost_test(conn, log: SkillLogger, dry_run: bool) -> None:
    """
    Seed a single ghosted application record.
    Returns None; raises sqlite3.Error on failure.
    """
    row = {
        "company": "GhostedCo",
        "role": "Backend Intern",
        "platform": "internshala",
        "jd_url": "https://example.com/jd",
        "ctc_range": "",
        "deadline": _iso_date(0),
        "location": "Remote",
        "status": "applied",
        "applied_at": _iso_date(15),
        "replied_at": None,
        "last_checked": _iso_date(1),
        "skill_tags": "python,sql",
        "relevance_score": 80,
        "warning_flags": "",
        "notes": "seed_ghost_test",
    }
    if dry_run:
        log.dry_run("write ghost test row", str(row))
        return
    log.info("SQLITE_WRITE", "Inserting ghost test application")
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
    log.info("SQLITE_OK", "Ghost test application inserted")


def seed_digest_test(conn, log: SkillLogger, dry_run: bool) -> None:
    """
    Seed deterministic digest test data.
    Returns None; raises sqlite3.Error on failure.
    """
    rows = []
    for idx in range(5):
        rows.append(
            {
                "company": f"DigestCo{idx+1}",
                "role": "Software Intern",
                "platform": "unstop" if idx % 2 == 0 else "internshala",
                "jd_url": "https://example.com/jd",
                "ctc_range": "",
                "deadline": _iso_date(0),
                "location": "Remote",
                "status": "applied",
                "applied_at": _iso_date(3),
                "replied_at": None,
                "last_checked": _iso_date(1),
                "skill_tags": "python,sql",
                "relevance_score": 75,
                "warning_flags": "",
                "notes": "seed_digest_test",
            }
        )
    rows[0]["status"] = "replied"
    rows[0]["replied_at"] = _iso_date(1)
    rows[1]["status"] = "replied"
    rows[1]["replied_at"] = _iso_date(2)
    rows.append(
        {
            "company": "DigestGhost",
            "role": "Backend Intern",
            "platform": "internshala",
            "jd_url": "https://example.com/jd",
            "ctc_range": "",
            "deadline": _iso_date(0),
            "location": "Remote",
            "status": "ghosted",
            "applied_at": _iso_date(12),
            "replied_at": None,
            "last_checked": _iso_date(1),
            "skill_tags": "python",
            "relevance_score": 60,
            "warning_flags": "",
            "notes": "seed_digest_test",
        }
    )
    rows.append(
        {
            "company": "DigestOffer",
            "role": "Backend Intern",
            "platform": "internshala",
            "jd_url": "https://example.com/jd",
            "ctc_range": "",
            "deadline": _iso_date(0),
            "location": "Remote",
            "status": "offer",
            "applied_at": _iso_date(5),
            "replied_at": _iso_date(2),
            "last_checked": _iso_date(1),
            "skill_tags": "python",
            "relevance_score": 90,
            "warning_flags": "",
            "notes": "seed_digest_test",
        }
    )

    if dry_run:
        for row in rows:
            log.dry_run("write digest test row", str(row))
        return

    log.info("SQLITE_WRITE", f"Inserting {len(rows)} digest test rows")
    with transaction(conn) as cursor:
        cursor.executemany(
            """
            INSERT INTO applications
            (company, role, platform, jd_url, ctc_range, deadline, location, status,
             applied_at, replied_at, last_checked, skill_tags, relevance_score, warning_flags, notes)
            VALUES
            (:company, :role, :platform, :jd_url, :ctc_range, :deadline, :location, :status,
             :applied_at, :replied_at, :last_checked, :skill_tags, :relevance_score, :warning_flags, :notes)
            """,
            rows,
        )
    log.info("SQLITE_OK", "Digest test rows inserted")


def seed_full_test(conn, log: SkillLogger, dry_run: bool) -> None:
    """
    Seed a full end-to-end dataset.
    Returns None; raises sqlite3.Error on failure.
    """
    rows = []
    for idx in range(5):
        rows.append(
            {
                "company": f"FullApplied{idx+1}",
                "role": "Software Intern",
                "platform": "internshala",
                "jd_url": "https://example.com/jd",
                "ctc_range": "",
                "deadline": _iso_date(0),
                "location": "Remote",
                "status": "applied",
                "applied_at": _iso_date(3),
                "replied_at": None,
                "last_checked": _iso_date(1),
                "skill_tags": "python",
                "relevance_score": 70,
                "warning_flags": "",
                "notes": "seed_full_test",
            }
        )
    rows.append(
        {
            "company": "FullReplied1",
            "role": "Backend Intern",
            "platform": "unstop",
            "jd_url": "https://example.com/jd",
            "ctc_range": "",
            "deadline": _iso_date(0),
            "location": "Remote",
            "status": "replied",
            "applied_at": _iso_date(6),
            "replied_at": _iso_date(1),
            "last_checked": _iso_date(1),
            "skill_tags": "python,sql",
            "relevance_score": 88,
            "warning_flags": "",
            "notes": "seed_full_test",
        }
    )
    rows.append(
        {
            "company": "FullReplied2",
            "role": "Backend Intern",
            "platform": "internshala",
            "jd_url": "https://example.com/jd",
            "ctc_range": "",
            "deadline": _iso_date(0),
            "location": "Remote",
            "status": "replied",
            "applied_at": _iso_date(6),
            "replied_at": _iso_date(2),
            "last_checked": _iso_date(1),
            "skill_tags": "python,api",
            "relevance_score": 82,
            "warning_flags": "",
            "notes": "seed_full_test",
        }
    )
    rows.append(
        {
            "company": "FullGhost",
            "role": "Backend Intern",
            "platform": "internshala",
            "jd_url": "https://example.com/jd",
            "ctc_range": "",
            "deadline": _iso_date(0),
            "location": "Remote",
            "status": "ghosted",
            "applied_at": _iso_date(15),
            "replied_at": None,
            "last_checked": _iso_date(1),
            "skill_tags": "python",
            "relevance_score": 60,
            "warning_flags": "",
            "notes": "seed_full_test",
        }
    )
    rows.append(
        {
            "company": "FullOffer",
            "role": "Backend Intern",
            "platform": "internshala",
            "jd_url": "https://example.com/jd",
            "ctc_range": "",
            "deadline": _iso_date(0),
            "location": "Remote",
            "status": "offer",
            "applied_at": _iso_date(6),
            "replied_at": _iso_date(1),
            "last_checked": _iso_date(1),
            "skill_tags": "python",
            "relevance_score": 90,
            "warning_flags": "",
            "notes": "seed_full_test",
        }
    )

    if dry_run:
        for row in rows:
            log.dry_run("write full test row", str(row))
        return

    log.info("SQLITE_WRITE", f"Inserting {len(rows)} full test rows")
    with transaction(conn) as cursor:
        cursor.executemany(
            """
            INSERT INTO applications
            (company, role, platform, jd_url, ctc_range, deadline, location, status,
             applied_at, replied_at, last_checked, skill_tags, relevance_score, warning_flags, notes)
            VALUES
            (:company, :role, :platform, :jd_url, :ctc_range, :deadline, :location, :status,
             :applied_at, :replied_at, :last_checked, :skill_tags, :relevance_score, :warning_flags, :notes)
            """,
            rows,
        )
    log.info("SQLITE_OK", "Full test rows inserted")


def main() -> None:
    """Main entry point. Returns None; exits with code 0 on success, 1 on failure."""
    args = parse_args()
    log = SkillLogger("init_db", verbose=args.verbose)

    log.section("PlacementClaw -- Init DB")
    log.info("START", f"dry_run={args.dry_run}, verbose={args.verbose}")

    try:
        conn = get_conn(WORKSPACE)
        create_schema(conn, log, args.dry_run)

        if args.seed_ghost_test:
            seed_ghost_test(conn, log, args.dry_run)
        if args.seed_digest_test:
            seed_digest_test(conn, log, args.dry_run)
        if args.seed_full_test:
            seed_full_test(conn, log, args.dry_run)

        log.info("DONE", "Init DB complete")
        sys.exit(0)
    except KeyboardInterrupt:
        log.info("INTERRUPTED", "Ctrl+C received, exiting cleanly")
        sys.exit(0)
    except Exception as exc:
        log.critical("SKILL_CRASH", f"{type(exc).__name__}: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
