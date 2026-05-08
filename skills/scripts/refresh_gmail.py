#!/usr/bin/env python3
"""
PlacementClaw — Refresh Gmail
Manual utility to test IMAP connectivity and validate Gmail credentials.
Usage: python skills/scripts/refresh_gmail.py
"""

import argparse
import imaplib
import os
import sys
from pathlib import Path

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
sys.path.insert(0, str(WORKSPACE / "skills"))

from shared.config import load_config
from shared.logger import SkillLogger


def parse_args():
    """Parse CLI args. Returns argparse.Namespace; never raises."""
    parser = argparse.ArgumentParser(description="PlacementClaw — Refresh Gmail")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print extra detail for debugging.",
    )
    return parser.parse_args()


def test_imap_connection(config: dict, log: SkillLogger) -> bool:
    """
    Test IMAP connection and list mailbox folders.
    Returns True on success; returns False on failure.
    """
    host = config.get("gmail_imap_host", "imap.gmail.com")
    user = config.get("gmail_imap_user")
    password = config.get("gmail_imap_password")

    if not user or not password:
        log.error("IMAP", "Missing gmail_imap_user or gmail_imap_password in config.json")
        return False

    if "YOUR_GMAIL" in user or "YOUR_GMAIL" in password:
        log.error("IMAP", "Gmail credentials are still placeholder values in config.json")
        return False

    log.info("IMAP", f"Connecting to {host} as {user}...")
    try:
        client = imaplib.IMAP4_SSL(host)
        client.login(user, password)
        log.info("IMAP", "[OK] Login successful!")

        # List folders
        status, folders = client.list()
        if status == "OK":
            log.info("IMAP", f"Available folders ({len(folders)}):")
            for folder in folders[:10]:
                log.info("IMAP", f"  {folder.decode('utf-8', errors='ignore')}")

        # Check INBOX
        folder = config.get("gmail_imap_folder", "INBOX")
        status, data = client.select(folder, readonly=True)
        if status == "OK":
            msg_count = int(data[0])
            log.info("IMAP", f"[OK] {folder} has {msg_count} messages")
        else:
            log.warn("IMAP", f"Could not select {folder}: {status}")

        # Check recent unread
        status, data = client.search(None, "UNSEEN")
        if status == "OK":
            unread_ids = data[0].split()
            log.info("IMAP", f"Unread emails: {len(unread_ids)}")

        client.logout()
        log.info("IMAP", "[OK] Connection test passed -- Gmail watcher should work correctly")
        return True

    except imaplib.IMAP4.error as exc:
        log.error("IMAP", f"[FAIL] Authentication failed: {exc}")
        log.error("IMAP", "Make sure you are using an App Password, not your regular Gmail password.")
        log.error("IMAP", "Generate one at: https://myaccount.google.com/apppasswords")
        return False
    except Exception as exc:
        log.error("IMAP", f"[FAIL] Connection failed: {type(exc).__name__}: {exc}")
        return False


def main() -> None:
    """Main entry point. Returns None; exits with code 0 on success, 1 on failure."""
    args = parse_args()
    log = SkillLogger("refresh_gmail", verbose=args.verbose)

    log.section("PlacementClaw -- Gmail Connection Test")
    log.info("START", f"verbose={args.verbose}")

    try:
        config = load_config()
        success = test_imap_connection(config, log)

        if success:
            log.info("DONE", "Gmail credentials verified successfully")
            sys.exit(0)
        else:
            log.error("DONE", "Gmail credential verification failed")
            sys.exit(1)
    except KeyboardInterrupt:
        log.info("INTERRUPTED", "Ctrl+C received, exiting cleanly")
        sys.exit(0)
    except Exception as exc:
        log.critical("SKILL_CRASH", f"{type(exc).__name__}: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
