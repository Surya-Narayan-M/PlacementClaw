#!/usr/bin/env python3
"""
PlacementClaw — Weekly Digest
Triggered by: openclaw cron every Sunday 09:00 IST
Reads: config.json, applications (SQLite)
Sends: Telegram digest message
Exits: 0 on success, 1 on failure
"""

import argparse
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
sys.path.insert(0, str(WORKSPACE / "skills"))

from shared.config import load_config
from shared.db import get_conn
from shared.logger import SkillLogger
from shared.ollama import call_ollama, OllamaUnavailableError
from shared.telegram import send_message


def parse_args():
    """Parse CLI args. Returns argparse.Namespace; never raises."""
    parser = argparse.ArgumentParser(description="PlacementClaw — Weekly Digest")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all logic but skip Telegram sends. Prints what would happen instead.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print extra detail: SQL queries and Ollama prompts.",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Skip LLM commentary for faster runs.",
    )
    return parser.parse_args()


def _fetch_one(conn, query: str, params: tuple = ()) -> int:
    """Execute a query and return first column as int. Returns 0 on empty results."""
    row = conn.execute(query, params).fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def compute_weekly_stats(conn) -> dict:
    """
    Compute weekly stats via SQL.
    Returns stats dict; raises sqlite3.Error on failure.
    """
    applied_this_week = _fetch_one(
        conn,
        "SELECT COUNT(*) FROM applications WHERE applied_at >= date('now', '-7 days')",
    )
    replied_count = _fetch_one(
        conn,
        "SELECT COUNT(*) FROM applications WHERE replied_at >= date('now', '-7 days')",
    )
    ghosted_count = _fetch_one(
        conn,
        "SELECT COUNT(*) FROM applications WHERE status='ghosted' AND applied_at >= date('now', '-7 days')",
    )
    offers_this_week = _fetch_one(
        conn,
        "SELECT COUNT(*) FROM applications WHERE status='offer' AND applied_at >= date('now', '-7 days')",
    )
    all_time_applied = _fetch_one(conn, "SELECT COUNT(*) FROM applications")
    all_time_replied = _fetch_one(conn, "SELECT COUNT(*) FROM applications WHERE status='replied'")
    all_time_offers = _fetch_one(conn, "SELECT COUNT(*) FROM applications WHERE status='offer'")

    response_rate = 0
    if applied_this_week:
        response_rate = round((replied_count / applied_this_week) * 100)

    top_skill_rows = conn.execute(
        """
        SELECT skill_tags, COUNT(*) as cnt
        FROM applications
        WHERE status='replied' AND skill_tags IS NOT NULL AND skill_tags != ''
        GROUP BY skill_tags
        ORDER BY cnt DESC
        LIMIT 3
        """
    ).fetchall()
    top_skill_tags = []
    for row in top_skill_rows:
        tags = [t.strip() for t in (row[0] or "").split(",") if t.strip()]
        for tag in tags:
            if tag not in top_skill_tags:
                top_skill_tags.append(tag)
        if len(top_skill_tags) >= 3:
            break

    best_platform_row = conn.execute(
        """
        SELECT platform, COUNT(*) as cnt
        FROM applications
        WHERE status='replied'
        GROUP BY platform
        ORDER BY cnt DESC
        LIMIT 1
        """
    ).fetchone()
    best_platform = best_platform_row[0] if best_platform_row else "n/a"
    best_platform_rate = 0
    if best_platform != "n/a":
        total_on_platform = _fetch_one(
            conn, "SELECT COUNT(*) FROM applications WHERE platform = ?", (best_platform,)
        )
        replied_on_platform = _fetch_one(
            conn, "SELECT COUNT(*) FROM applications WHERE platform = ? AND status='replied'", (best_platform,)
        )
        if total_on_platform:
            best_platform_rate = round((replied_on_platform / total_on_platform) * 100)

    return {
        "applied_this_week": applied_this_week,
        "replied_count": replied_count,
        "ghosted_count": ghosted_count,
        "offers_this_week": offers_this_week,
        "response_rate": response_rate,
        "top_skill_tags": top_skill_tags,
        "best_platform": best_platform,
        "best_platform_rate": best_platform_rate,
        "all_time_applied": all_time_applied,
        "all_time_replied": all_time_replied,
        "all_time_offers": all_time_offers,
    }


def generate_llm_commentary(stats: dict, config: dict, log: SkillLogger, quick: bool) -> str:
    """
    Generate one-line commentary from stats.
    Returns commentary; returns default on failure or quick mode.
    """
    if quick:
        return ""

    prompt = (
        f"Here are this week's placement stats: {stats}. "
        "Write ONE sentence of insight. Do not repeat the numbers."
    )
    log.info("OLLAMA", f"Calling {config.get('ollama_model')} — prompt: {len(prompt)} chars")
    try:
        response = call_ollama(prompt, "", config).strip()
        if response and not re.search(r"\d", response):
            return response
        return "Keep applying consistently."
    except OllamaUnavailableError as exc:
        log.warn("OLLAMA", f"Ollama unavailable: {exc}")
        return "Keep applying consistently."


def format_digest(stats: dict, commentary: str) -> str:
    """
    Format digest text for Telegram.
    Returns string; never raises.
    """
    week_ending = datetime.utcnow().date().isoformat()
    tags = ", ".join(stats.get("top_skill_tags", [])[:3]) or "n/a"
    platform = stats.get("best_platform", "n/a")
    platform_rate = stats.get("best_platform_rate", 0)

    lines = [
        "📊 *Your Week in Placements*",
        f"Week ending {week_ending}",
        "",
        f"Applied this week: {stats.get('applied_this_week', 0)}",
        f"Replied: {stats.get('replied_count', 0)} ({stats.get('response_rate', 0)}% response rate)",
        f"Ghosted (>10 days): {stats.get('ghosted_count', 0)}",
        f"Offers: {stats.get('offers_this_week', 0)}",
        "",
        f"Top skill tags in replied apps: {tags}",
        f"Best platform: {platform} ({platform_rate}% response rate)",
    ]
    if commentary:
        lines.append("")
        lines.append(commentary)
    lines.append("")
    lines.append(
        f"All time: {stats.get('all_time_applied', 0)} applied | {stats.get('all_time_replied', 0)} replied | {stats.get('all_time_offers', 0)} offers"
    )
    return "\n".join(lines)


def main() -> None:
    """Main entry point. Returns None; exits with code 0 on success, 1 on failure."""
    args = parse_args()
    log = SkillLogger("weekly_digest", verbose=args.verbose)

    log.section("PlacementClaw -- Weekly Digest")
    log.info("START", f"dry_run={args.dry_run}, verbose={args.verbose}, quick={args.quick}")

    try:
        config = load_config()
        conn = get_conn(WORKSPACE)
        stats = compute_weekly_stats(conn)
        commentary = generate_llm_commentary(stats, config, log, args.quick)
        digest = format_digest(stats, commentary)

        if args.dry_run:
            log.dry_run("send Telegram message", digest)
        else:
            send_message(digest, config)

        log.info("DONE", "Weekly digest sent")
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
                    f"⚠️ PlacementClaw skill crashed: weekly_digest\nError: {str(exc)[:200]}",
                    config,
                )
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
