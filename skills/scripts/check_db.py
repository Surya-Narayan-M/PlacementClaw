#!/usr/bin/env python3
"""
PlacementClaw — Check DB
Prints a summary of SQLite tables for debugging.
"""

import os
import sys
from pathlib import Path

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
sys.path.insert(0, str(WORKSPACE / "skills"))

from shared.db import get_conn
from shared.logger import SkillLogger


def main() -> None:
    """Main entry point. Returns None; exits with code 0 on success, 1 on failure."""
    log = SkillLogger("check_db")
    log.section("PlacementClaw -- Check DB")
    try:
        conn = get_conn(WORKSPACE)
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        log.info("TABLES", ", ".join(tables))
        for table in tables:
            rows = conn.execute(f"SELECT * FROM {table} LIMIT 5").fetchall()
            log.info("TABLE", f"{table}: {len(rows)} rows (showing up to 5)")
            for row in rows:
                log.info("ROW", str(dict(row)))
        sys.exit(0)
    except KeyboardInterrupt:
        log.info("INTERRUPTED", "Ctrl+C received, exiting cleanly")
        sys.exit(0)
    except Exception as exc:
        log.critical("SKILL_CRASH", f"{type(exc).__name__}: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
