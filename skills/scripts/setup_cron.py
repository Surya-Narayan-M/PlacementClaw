#!/usr/bin/env python3
"""
PlacementClaw — Setup Cron
Registers OpenClaw cron jobs for PlacementClaw skills.
"""

import argparse
import os
import subprocess
import shutil
import sys
from pathlib import Path

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
sys.path.insert(0, str(WORKSPACE / "skills"))

from shared.logger import SkillLogger


def parse_args():
    """Parse CLI args. Returns argparse.Namespace; never raises."""
    parser = argparse.ArgumentParser(description="PlacementClaw — Setup Cron")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print commands without executing them.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print extra detail for debugging.",
    )
    return parser.parse_args()


def _run(cmd: list[str], log: SkillLogger, dry_run: bool) -> None:
    """
    Run a command via subprocess.
    Returns None; raises subprocess.CalledProcessError on failure.
    """
    if dry_run:
        log.dry_run("run command", " ".join(cmd))
        return

    resolved = cmd[:]
    if cmd and cmd[0] == "openclaw":
        override = os.environ.get("OPENCLAW_BIN")
        if override:
            resolved[0] = override
        else:
            resolved_bin = shutil.which("openclaw")
            if not resolved_bin and os.name == "nt":
                resolved_bin = shutil.which("openclaw.cmd") or shutil.which("openclaw.exe")
            if not resolved_bin:
                raise FileNotFoundError(
                    "openclaw not found in PATH. Set OPENCLAW_BIN or ensure npm global bin is in PATH."
                )
            resolved[0] = resolved_bin

    log.info("CMD", " ".join(resolved))
    subprocess.run(resolved, check=True)


def main() -> None:
    """Main entry point. Returns None; exits with code 0 on success, 1 on failure."""
    args = parse_args()
    log = SkillLogger("setup_cron", verbose=args.verbose)

    log.section("PlacementClaw -- Setup Cron")
    log.info("START", f"dry_run={args.dry_run}, verbose={args.verbose}")

    try:
        commands = [
            [
                "openclaw",
                "cron",
                "add",
                "--name",
                "placementclaw-job-monitor",
                "--every",
                "24h",
                "--session",
                "isolated",
                "--message",
                "Run the job monitor: exec cd ~/.openclaw/workspace; python skills/job_monitor.py",
                "--announce",
                "--channel",
                "telegram",
            ],
            [
                "openclaw",
                "cron",
                "add",
                "--name",
                "placementclaw-gmail-watcher",
                "--every",
                "24h",
                "--session",
                "isolated",
                "--message",
                "Run the gmail watcher: exec cd ~/.openclaw/workspace; python skills/gmail_watcher.py",
                "--announce",
                "--channel",
                "telegram",
            ],
            [
                "openclaw",
                "cron",
                "add",
                "--name",
                "placementclaw-ghost-detector",
                "--cron",
                "30 3 * * *",
                "--session",
                "isolated",
                "--message",
                "Run the ghost detector: exec cd ~/.openclaw/workspace; python skills/ghost_detector.py",
                "--announce",
                "--channel",
                "telegram",
            ],
            [
                "openclaw",
                "cron",
                "add",
                "--name",
                "placementclaw-weekly-digest",
                "--cron",
                "30 3 * * 0",
                "--session",
                "isolated",
                "--message",
                "Run the weekly digest: exec cd ~/.openclaw/workspace; python skills/weekly_digest.py",
                "--announce",
                "--channel",
                "telegram",
            ],
        ]

        for cmd in commands:
            _run(cmd, log, args.dry_run)

        log.info("DONE", "Cron jobs registered")
        sys.exit(0)
    except KeyboardInterrupt:
        log.info("INTERRUPTED", "Ctrl+C received, exiting cleanly")
        sys.exit(0)
    except Exception as exc:
        log.critical("SKILL_CRASH", f"{type(exc).__name__}: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
