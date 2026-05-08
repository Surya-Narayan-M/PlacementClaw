#!/usr/bin/env python3
"""
PlacementClaw — Job Monitor
Triggered by: openclaw cron every 2 hours
Reads: USER.md (student profile), config.json
Writes: jobs_seen table (SQLite), pending_jobs table (SQLite)
Sends: Telegram Message 1 for each passing job
Exits: 0 on success, 1 on failure
"""

import argparse
import hashlib
import os
import random
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests
from bs4 import BeautifulSoup

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
sys.path.insert(0, str(WORKSPACE / "skills"))

from shared.config import load_config, load_profile
from shared.db import get_conn, transaction
from shared.logger import SkillLogger
from shared.telegram import send_message

LOG = None
ARGS = None

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/123.0 Safari/537.36",
]


def parse_args():
    """Parse CLI args. Returns argparse.Namespace; never raises."""
    parser = argparse.ArgumentParser(description="PlacementClaw — Job Monitor")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all logic but skip SQLite writes and Telegram sends. Prints what would happen instead.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print extra detail: HTTP URLs, raw responses, SQL queries.",
    )
    return parser.parse_args()


def _headers() -> dict:
    """Return randomized HTTP headers. Returns dict; never raises."""
    return {"User-Agent": random.choice(USER_AGENTS)}


def _slugify(value: str) -> str:
    """Convert a string into a URL-friendly slug. Returns string; never raises."""
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _clean_text(value: str) -> str:
    """Normalize whitespace in a string. Returns string; never raises."""
    return re.sub(r"\s+", " ", value or "").strip()


def _tokenize(text: str) -> set:
    """Tokenize text into lowercase tokens. Returns set; empty set on empty input."""
    if not text:
        return set()
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _parse_stipend(value: str) -> int:
    """Parse stipend amount from text. Returns int; returns 0 on failure."""
    digits = re.findall(r"\d+", value or "")
    if not digits:
        return 0
    return int("".join(digits))


def _parse_deadline(value: str) -> datetime | None:
    """Parse a deadline date. Returns datetime or None; returns None on failure."""
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%d %b %Y")
    except Exception:
        return None


def load_seen_hashes(conn) -> set:
    """Return SHA-256 hashes of all jobs already seen. Returns set; raises sqlite3.Error on failure."""
    rows = conn.execute("SELECT job_hash FROM jobs_seen").fetchall()
    return {row[0] for row in rows}


def compute_job_hash(company: str, role: str, platform: str) -> str:
    """SHA-256(company + role + platform). Returns hash string; never raises."""
    raw = f"{company}|{role}|{platform}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _fetch_page(url: str) -> requests.Response | None:
    """
    Fetch a page with rate-limit handling.
    Returns response or None; returns None on HTTP errors or request failures.
    """
    LOG.verbose_info("HTTP", f"GET {url}", url=url)
    try:
        response = requests.get(url, headers=_headers(), timeout=30)
    except requests.RequestException as exc:
        LOG.warn("HTTP", f"Request failed: {exc}", url=url)
        return None

    LOG.verbose_info(
        "HTTP",
        f"Response {response.status_code} ({len(response.content)} bytes)",
        status=response.status_code,
        bytes=len(response.content),
    )

    if response.status_code in (403, 429):
        LOG.warn("RATE_LIMITED", f"HTTP {response.status_code} — backing off", url=url)
        time.sleep(300)
        try:
            response = requests.get(url, headers=_headers(), timeout=30)
        except requests.RequestException as exc:
            LOG.warn("RATE_LIMITED", f"Retry failed: {exc}", url=url)
            return None
        if response.status_code in (403, 429):
            LOG.warn("RATE_LIMITED", f"Second attempt blocked ({response.status_code})", url=url)
            return None

    if response.status_code >= 400:
        LOG.warn("HTTP", f"HTTP {response.status_code}", url=url)
        return None

    return response


def scrape_internshala(role_keyword: str, config: dict) -> list[dict]:
    """
    Scrape Internshala for the given role keyword.
    Returns list of job dicts; returns [] on any error (logged).
    """
    jobs = []
    keyword = _slugify(role_keyword)

    for page in range(1, 4):
        url = f"https://internshala.com/internships/keywords-{keyword}/page-{page}/"
        LOG.info("SCRAPE", f"Internshala -> {role_keyword} (page {page}/3)")
        response = _fetch_page(url)
        if response is None:
            continue

        soup = BeautifulSoup(response.text, "html.parser")
        cards = soup.select("div.individual_internship")
        LOG.info("SCRAPE", f"Internshala -> found {len(cards)} jobs on page {page}")

        for card in cards:
            try:
                company = _clean_text(
                    card.select_one("div.company_name").get_text(strip=True)
                    if card.select_one("div.company_name")
                    else ""
                )
                role = _clean_text(
                    card.select_one("div.heading_4_5").get_text(strip=True)
                    if card.select_one("div.heading_4_5")
                    else ""
                )
                location = _clean_text(
                    card.select_one("div.location_link").get_text(strip=True)
                    if card.select_one("div.location_link")
                    else ""
                )
                stipend = _clean_text(
                    card.select_one("span.stipend").get_text(strip=True)
                    if card.select_one("span.stipend")
                    else ""
                )
                deadline = _clean_text(
                    card.select_one("div.apply_by").get_text(strip=True)
                    if card.select_one("div.apply_by")
                    else ""
                )
                link = card.select_one("a.view_detail_button")
                jd_url = ""
                if link and link.get("href"):
                    jd_url = "https://internshala.com" + link.get("href")

                jobs.append(
                    {
                        "company": company or "Unknown",
                        "role": role or role_keyword,
                        "platform": "internshala",
                        "jd_url": jd_url,
                        "stipend": stipend,
                        "deadline": deadline,
                        "location": location or "",
                        "jd_text": "",
                    }
                )
            except Exception as exc:
                LOG.warn("PARSE", f"Internshala card parse failed: {exc}")

        time.sleep(random.uniform(2.0, 4.0))

    return jobs


def scrape_unstop(role_keyword: str, config: dict) -> list[dict]:
    """
    Scrape Unstop for the given role keyword.
    Returns list of job dicts; returns [] on any error (logged).
    """
    jobs = []
    query = requests.utils.quote(role_keyword)

    for page in range(1, 4):
        url = f"https://unstop.com/internships?search={query}&page={page}"
        LOG.info("SCRAPE", f"Unstop -> {role_keyword} (page {page}/3)")
        response = _fetch_page(url)
        if response is None:
            continue

        soup = BeautifulSoup(response.text, "html.parser")
        cards = soup.select("div.opportunity-card, div.opp-card")
        LOG.info("SCRAPE", f"Unstop -> found {len(cards)} jobs on page {page}")

        for card in cards:
            try:
                company = _clean_text(
                    card.select_one("span.company-name").get_text(strip=True)
                    if card.select_one("span.company-name")
                    else ""
                )
                role = _clean_text(
                    card.select_one("h2, h3").get_text(strip=True)
                    if card.select_one("h2, h3")
                    else ""
                )
                location = _clean_text(
                    card.select_one("span.location").get_text(strip=True)
                    if card.select_one("span.location")
                    else ""
                )
                stipend = _clean_text(
                    card.select_one("span.stipend").get_text(strip=True)
                    if card.select_one("span.stipend")
                    else ""
                )
                deadline = _clean_text(
                    card.select_one("span.deadline").get_text(strip=True)
                    if card.select_one("span.deadline")
                    else ""
                )
                link = card.select_one("a")
                jd_url = link.get("href") if link and link.get("href") else ""
                if jd_url.startswith("/"):
                    jd_url = "https://unstop.com" + jd_url

                jobs.append(
                    {
                        "company": company or "Unknown",
                        "role": role or role_keyword,
                        "platform": "unstop",
                        "jd_url": jd_url,
                        "stipend": stipend,
                        "deadline": deadline,
                        "location": location or "",
                        "jd_text": "",
                    }
                )
            except Exception as exc:
                LOG.warn("PARSE", f"Unstop card parse failed: {exc}")

        time.sleep(random.uniform(2.0, 4.0))

    return jobs


def hard_filter(job: dict, profile: dict) -> tuple[bool, str]:
    """
    Return (True, reason) if job should be hard-filtered (silently skipped).
    Returns (False, "") if job passes; never raises.
    """
    title = (job.get("role") or "").lower()
    company = (job.get("company") or "").lower()
    stipend_amount = _parse_stipend(job.get("stipend"))
    jd_text = (job.get("jd_text") or "").lower()
    stipend_text = (job.get("stipend") or "").lower()

    for term in profile.get("not_interested_in", []):
        if term.lower() in title:
            return True, "role_excluded"

    for name in profile.get("blacklisted_companies", []):
        if name.lower() in company:
            return True, "blacklisted"

    if stipend_amount and stipend_amount < profile.get("min_stipend", 0):
        return True, "stipend_below_min"

    if "bond" in jd_text:
        return True, "bond"

    if "unpaid" in jd_text or "unpaid" in stipend_text:
        return True, "unpaid"

    deadline = _parse_deadline(job.get("deadline", ""))
    if deadline and deadline.date() < datetime.utcnow().date():
        return True, "date_too_early"
    if deadline and deadline.date() > (datetime.utcnow() + timedelta(days=180)).date():
        return True, "date_too_late"

    return False, ""


def soft_filter(job: dict, profile: dict) -> list[str]:
    """
    Return list of warning flags. Empty list = no warnings.
    Returns list; never raises.
    """
    flags = []
    title = (job.get("role") or "").lower()
    location = (job.get("location") or "").lower()
    stipend_amount = _parse_stipend(job.get("stipend"))

    preferred = [loc.lower() for loc in profile.get("preferred_locations", [])]
    open_to = [loc.lower() for loc in profile.get("open_to_locations", [])]

    if stipend_amount and stipend_amount < profile.get("preferred_stipend", 0):
        flags.append("stipend_below_preferred")

    if preferred and location and all(loc not in location for loc in preferred):
        if any(loc in location for loc in open_to):
            flags.append("non_preferred_location")

    for role in profile.get("target_roles", []):
        if role.lower() in title:
            break
    else:
        flags.append("partial_role_match")

    return flags


def compute_relevance_score(jd_text: str, resume_keywords: list[str]) -> int:
    """
    Deterministic score 0-100. Overlap between JD tokens and resume keywords.
    Returns int score; returns 0 on empty input.
    """
    if not jd_text:
        return 0
    tokens = _tokenize(jd_text)
    keywords = {k.lower() for k in resume_keywords if k}
    if not keywords:
        return 0
    overlap = len(tokens & keywords)
    return min(100, int((overlap / max(1, len(keywords))) * 100))


def _pick_quick_prep(jd_text: str, profile: dict) -> tuple[str, str]:
    """
    Pick tech stack and matching skill from JD/profile.
    Returns (tech_stack, matching_skill); returns safe defaults on failure.
    """
    tokens = _tokenize(jd_text)
    resume = profile.get("resume_keywords", []) or profile.get("strong_skills", [])
    matches = [kw for kw in resume if kw.lower() in tokens]
    if matches:
        tech_stack = ", ".join(matches[:2])
        matching = matches[0]
    else:
        tech_stack = "core backend"
        matching = "recent"
    return tech_stack, matching


def build_message1(job: dict, warning_flags: list[str], relevance: int) -> str:
    """
    Build the Telegram Message 1 string.
    Returns message string; returns empty string only on unexpected failures.
    """
    company = job.get("company", "Unknown")
    role = job.get("role", "Role")
    location = job.get("location", "") or ""
    stipend = job.get("stipend", "") or ""
    deadline = job.get("deadline", "") or ""
    jd_url = job.get("jd_url", "") or ""

    warnings = ""
    if warning_flags:
        warnings = "\n" + "\n".join(f"⚠️ {flag.replace('_', ' ')}" for flag in warning_flags)

    profile = load_profile()
    tech_stack, matching_skill = _pick_quick_prep(job.get("jd_text", ""), profile)

    message = (
        f"🏢 *{company}* — {role}\n"
        f"📍 {location} | 💰 {stipend} | ⏰ Deadline: {deadline}\n"
        f"🎯 Relevance: {relevance}/100"
        f"{warnings}\n\n"
        "📋 *Quick Prep*\n"
        f"• Research {company} interview patterns on GFG\n"
        f"• Prepare for {tech_stack} questions based on JD\n"
        f"• Review your {matching_skill} projects\n\n"
        f"🔗 Apply here: {jd_url}"
    )

    return message[:4096]


def _record_seen(conn, job_hash: str, result: str, reason: str) -> None:
    """
    Insert a job hash into jobs_seen.
    Returns None; skips writes on dry-run.
    """
    row = {
        "job_hash": job_hash,
        "first_seen": datetime.utcnow().date().isoformat(),
        "filter_result": result,
        "filter_reason": reason,
    }

    if ARGS.dry_run:
        LOG.dry_run("write to SQLite jobs_seen", str(row))
        return

    LOG.info("SQLITE_WRITE", f"Inserting jobs_seen: {job_hash[:8]}... {result}")
    with transaction(conn) as cursor:
        cursor.execute(
            """
            INSERT OR IGNORE INTO jobs_seen (job_hash, first_seen, filter_result, filter_reason)
            VALUES (:job_hash, :first_seen, :filter_result, :filter_reason)
            """,
            row,
        )
    LOG.info("SQLITE_OK", "jobs_seen insert complete")


def send_job_alert(job: dict, warning_flags: list[str], relevance: int, config: dict, conn) -> int:
    """
    Insert job into pending_jobs table, send Message 1 via Telegram.
    Returns job_id from pending_jobs; returns 0 on dry-run.
    """
    expires_at = datetime.utcnow() + timedelta(hours=int(config.get("pending_job_expiry_hours", 48)))
    row = {
        "company": job.get("company"),
        "role": job.get("role"),
        "platform": job.get("platform"),
        "jd_url": job.get("jd_url"),
        "ctc_range": job.get("stipend"),
        "deadline": job.get("deadline"),
        "location": job.get("location"),
        "jd_text": job.get("jd_text"),
        "expires_at": expires_at.isoformat(),
    }

    if ARGS.dry_run:
        LOG.dry_run("write to SQLite pending_jobs", str(row))
        LOG.dry_run("send Telegram message", build_message1(job, warning_flags, relevance))
        return 0

    LOG.info("SQLITE_WRITE", f"Inserting pending job for {row['company']} - {row['role']}")
    with transaction(conn) as cursor:
        cursor.execute(
            """
            INSERT INTO pending_jobs
            (company, role, platform, jd_url, ctc_range, deadline, location, jd_text, expires_at)
            VALUES
            (:company, :role, :platform, :jd_url, :ctc_range, :deadline, :location, :jd_text, :expires_at)
            """,
            row,
        )
        job_id = cursor.lastrowid

    message = build_message1(job, warning_flags, relevance)
    reply_markup = {
        "inline_keyboard": [[
            {"text": "Apply ✓", "callback_data": f"apply:{job_id}"},
            {"text": "Skip ✗", "callback_data": f"skip:{job_id}"},
        ]]
    }
    LOG.info("TELEGRAM", f"Sending alert for {row['company']} - {row['role']}")
    response = send_message(message, config, reply_markup=reply_markup)
    LOG.info("TELEGRAM_SENT", f"message_id={response.get('result', {}).get('message_id')}")

    return job_id


def main():
    """
    Entry point. Called by OpenClaw cron.
    Returns None; exits with code 0 on success, 1 on failure.
    """
    global LOG
    global ARGS

    ARGS = parse_args()
    LOG = SkillLogger("job_monitor", verbose=ARGS.verbose)

    LOG.section("PlacementClaw -- Job Monitor")
    LOG.info("START", f"dry_run={ARGS.dry_run}, verbose={ARGS.verbose}")

    try:
        config = load_config()
        profile = load_profile()
        LOG.info("PROFILE", f"Target roles: {', '.join(profile.get('target_roles', []))}")

        conn = get_conn(WORKSPACE)
        seen_hashes = load_seen_hashes(conn)

        total_alerts = 0
        total_skipped = 0

        for role in profile.get("target_roles", []):
            jobs = []
            jobs.extend(scrape_internshala(role, config))
            jobs.extend(scrape_unstop(role, config))

            for job in jobs:
                job_hash = compute_job_hash(job.get("company", ""), job.get("role", ""), job.get("platform", ""))
                if job_hash in seen_hashes:
                    LOG.info("DEDUP", f"Skipping already seen job: {job.get('company')} - {job.get('role')}")
                    total_skipped += 1
                    continue

                filtered, reason = hard_filter(job, profile)
                if filtered:
                    LOG.info("FILTER", f"HARD SKIP {job.get('company')} - {reason}")
                    _record_seen(conn, job_hash, "hard_filtered", reason)
                    total_skipped += 1
                    continue

                warnings = soft_filter(job, profile)
                relevance = compute_relevance_score(job.get("jd_text", ""), profile.get("resume_keywords", []))

                send_job_alert(job, warnings, relevance, config, conn)
                _record_seen(conn, job_hash, "passed", "")
                total_alerts += 1

        LOG.info("DONE", f"Alerts sent: {total_alerts}, skipped: {total_skipped}")
        sys.exit(0)
    except KeyboardInterrupt:
        LOG.info("INTERRUPTED", "Ctrl+C received, exiting cleanly")
        sys.exit(0)
    except Exception as exc:
        LOG.critical("SKILL_CRASH", f"{type(exc).__name__}: {exc}")
        try:
            config = load_config()
            if not ARGS.dry_run:
                send_message(
                    f"⚠️ PlacementClaw skill crashed: job_monitor\nError: {str(exc)[:200]}",
                    config,
                )
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
