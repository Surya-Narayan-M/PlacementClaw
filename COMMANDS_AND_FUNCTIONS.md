# PlacementClaw Commands and Functions

This file summarizes the commands, triggers, and main functionality available in this project.

## Telegram Commands (handled by OpenClaw)

- /status
  - Runs a quick weekly digest summary.
- /applied
  - Lists the last 10 applications from the SQLite database.
- /intel {company}
  - Reads the company dossier from intel/{company}.md and sends a summary.
- /health
  - Reports cron job status and last run times.
- /runjobs
  - Triggers the job monitor immediately.

## Inline Button Callbacks

These are sent by Telegram inline buttons in job alerts and routed via handle_callback.py.

- apply:{job_id}
  - Marks a pending job as applied and triggers follow-up actions.
- skip:{job_id}
  - Skips a pending job.
- followup_send:{job_id}
  - Sends a follow-up for a ghosted application.
- followup_dismiss:{job_id}
  - Dismisses a follow-up suggestion.

## Scheduled Skills (OpenClaw cron)

- job_monitor.py
  - Scrapes Internshala and Unstop, filters and ranks jobs, and sends top alerts.
- gmail_watcher.py
  - Checks Gmail IMAP for replies, updates application statuses, and sends alerts.
- ghost_detector.py
  - Flags ghosted applications and drafts follow-ups.
- weekly_digest.py
  - Generates a weekly analytics summary.

## On-Demand Skills

- intel_builder.py {company}
  - Builds a company intelligence dossier from public sources.
- app_drafter.py {job_id}
  - Generates a cover letter draft and PDF for a pending job.

## Utility Scripts

- skills/scripts/init_db.py
  - Initializes the SQLite schema for placements.db.
- skills/scripts/setup_cron.py
  - Registers all OpenClaw cron jobs for PlacementClaw.
- skills/scripts/refresh_gmail.py
  - Refreshes Gmail OAuth tokens (manual).
- skills/scripts/check_db.py
  - Helper to inspect database contents (manual).

## Core Functionality Overview

- Job discovery and ranking from Internshala and Unstop.
- Relevance scoring based on profile keywords and job metadata.
- Telegram alerts with Apply/Skip buttons.
- Gmail reply detection and application status updates.
- Ghosted application detection and follow-up drafts.
- Weekly analytics and digest reporting.
- SQLite storage for applications, seen jobs, and pending jobs.
