#!/usr/bin/env python3
"""
PlacementClaw — Gmail Watcher
Triggered by: openclaw cron every 6 hours
Reads: IMAP inbox, config.json, applications (SQLite)
Writes: applications status updates
Sends: Telegram alerts for replies and rejections
Exits: 0 on success, 1 on failure
"""

import argparse
import imaplib
import email
from email.header import decode_header
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
sys.path.insert(0, str(WORKSPACE / "skills"))

from shared.config import load_config
from shared.db import get_conn, transaction
from shared.logger import SkillLogger
from shared.ollama import call_ollama, OllamaUnavailableError
from shared.telegram import send_message

def parse_args():
    """Parse CLI args. Returns argparse.Namespace; never raises."""
    parser = argparse.ArgumentParser(description="PlacementClaw — Gmail Watcher")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all logic but skip SQLite writes and Telegram sends. Prints what would happen instead.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print extra detail: HTTP URLs, raw responses, SQL queries, Ollama prompts.",
    )
    return parser.parse_args()


def load_imap_client(config: dict, log: SkillLogger):
    """
    Connect to IMAP and return a client.
    Returns IMAP4_SSL client; raises on authentication failure.
    """
    host = config.get("gmail_imap_host", "imap.gmail.com")
    user = config.get("gmail_imap_user")
    password = config.get("gmail_imap_password")
    if not user or not password or "YOUR_GMAIL_IMAP_USER" in user or "YOUR_GMAIL_IMAP_PASSWORD" in password:
        raise FileNotFoundError("IMAP credentials missing in config.json")

    log.info("IMAP", f"Connecting to {host} as {user}")
    client = imaplib.IMAP4_SSL(host)
    client.login(user, password)
    return client


def _company_domain(company: str) -> list[str]:
    """Derive possible domain fragments for a company. Returns list; never raises."""
    base = re.sub(r"[^a-z0-9]", "", company.lower())
    if not base:
        return []
    return [f"{base}.com", f"{base}.co.in", f"{base}.in"]


def get_company_domains(conn) -> dict:
    """
    Query applications table and derive domain fragments.
    Returns dict {domain_fragment: company_name}; raises sqlite3.Error on failure.
    """
    rows = conn.execute("SELECT DISTINCT company FROM applications").fetchall()
    mapping = {}
    for row in rows:
        company = row[0]
        for domain in _company_domain(company):
            mapping[domain] = company
    return mapping


def _decode_header_value(value: str) -> str:
    """Decode MIME header values. Returns string; returns empty string on failure."""
    if not value:
        return ""
    parts = decode_header(value)
    decoded = []
    for text, enc in parts:
        if isinstance(text, bytes):
            decoded.append(text.decode(enc or "utf-8", errors="ignore"))
        else:
            decoded.append(text)
    return "".join(decoded)


def _extract_text_from_message(msg) -> str:
    """Extract a plain-text snippet from an email message. Returns string; may be empty."""
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            if content_type == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode("utf-8", errors="ignore")
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            return payload.decode("utf-8", errors="ignore")
    return ""


def fetch_recent_emails(client, folder: str, days: int = 30) -> list[dict]:
    """
    Fetch recent unread emails via IMAP.
    Returns list of dicts {sender_domain, subject, snippet, date}; returns [] on failure.
    """
    since_date = (datetime.utcnow() - timedelta(days=days)).strftime("%d-%b-%Y")
    client.select(folder, readonly=True)
    status, data = client.search(None, f"UNSEEN SINCE {since_date}")
    if status != "OK":
        return []

    ids = data[0].split()[-20:]
    emails = []
    for msg_id in ids:
        status, msg_data = client.fetch(msg_id, "(RFC822)")
        if status != "OK":
            continue
        raw = msg_data[0][1]
        msg = email.message_from_bytes(raw)
        subject = _decode_header_value(msg.get("Subject", ""))
        sender = _decode_header_value(msg.get("From", ""))
        date = msg.get("Date", "")
        snippet = _extract_text_from_message(msg)[:200]

        sender_domain = ""
        match = re.search(r"@([a-zA-Z0-9.-]+)", sender)
        if match:
            sender_domain = match.group(1).lower()

        emails.append(
            {
                "sender_domain": sender_domain,
                "subject": subject,
                "snippet": snippet,
                "date": date,
            }
        )

    return emails


def classify_email_intent(subject: str, snippet: str, config: dict, log: SkillLogger) -> str:
    """
    Classify email intent using Ollama.
    Returns classification string; returns "irrelevant" on failure.
    """
    prompt = (
        "Classify this email as one of: interview_invite | rejection | follow_up_needed | irrelevant. "
        "Return only the classification word.\n\n"
        f"Subject: {subject}\nSnippet: {snippet}"
    )
    log.info("OLLAMA", f"Calling {config.get('ollama_model')} — prompt: {len(prompt)} chars")
    try:
        response = call_ollama(prompt, "", config).strip().lower()
    except OllamaUnavailableError as exc:
        log.warn("OLLAMA", f"Ollama unavailable: {exc}")
        return "irrelevant"

    for label in ["interview_invite", "rejection", "follow_up_needed", "irrelevant"]:
        if label in response:
            return label
    return "irrelevant"


def update_application_status(conn, company: str, intent: str, config: dict, log: SkillLogger, dry_run: bool) -> None:
    """
    Update application status and send alerts if needed.
    Returns None; skips writes and sends on dry-run.
    """
    if intent == "irrelevant":
        return

    status = None
    message = None

    if intent == "interview_invite":
        status = "replied"
        message = f"🎉 {company} replied! Interview incoming."
    elif intent == "rejection":
        status = "rejected"
        message = f"❌ {company} rejected. Better luck next time."
    elif intent == "follow_up_needed":
        status = None
        message = None

    if dry_run:
        if status:
            log.dry_run("update applications", f"company={company}, status={status}")
        if message:
            log.dry_run("send Telegram message", message)
        return

    if status:
        log.info("SQLITE_WRITE", f"Updating {company} to status={status}")
        with transaction(conn) as cursor:
            cursor.execute(
                """
                UPDATE applications
                SET status = ?, replied_at = ?, last_checked = ?
                WHERE company = ?
                """,
                (status, datetime.utcnow().date().isoformat(), datetime.utcnow().date().isoformat(), company),
            )
        log.info("SQLITE_OK", f"Updated {company}")

    if message:
        send_message(message, config)


def main() -> None:
    """Main entry point. Returns None; exits with code 0 on success, 1 on failure."""
    args = parse_args()
    log = SkillLogger("gmail_watcher", verbose=args.verbose)

    log.section("PlacementClaw -- Gmail Watcher")
    log.info("START", f"dry_run={args.dry_run}, verbose={args.verbose}")

    try:
        config = load_config()
        client = load_imap_client(config, log)

        conn = get_conn(WORKSPACE)
        domain_map = get_company_domains(conn)
        folder = config.get("gmail_imap_folder", "INBOX")
        emails = fetch_recent_emails(client, folder, days=30)

        log.info("GMAIL", f"Fetched {len(emails)} emails")

        for email in emails:
            sender_domain = email.get("sender_domain", "")
            company = ""
            for domain, name in domain_map.items():
                if domain in sender_domain:
                    company = name
                    break
            if not company:
                continue

            intent = classify_email_intent(email.get("subject", ""), email.get("snippet", ""), config, log)
            update_application_status(conn, company, intent, config, log, args.dry_run)

        try:
            client.logout()
        except Exception:
            pass
        log.info("DONE", "Gmail watcher completed")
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
                    f"⚠️ PlacementClaw skill crashed: gmail_watcher\nError: {str(exc)[:200]}",
                    config,
                )
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
