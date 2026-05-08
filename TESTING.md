# PlacementClaw Testing Guide

## Prerequisites

Run through this before testing any skill.

- [ ] `openclaw --version` -> shows `2026.5.6`
- [ ] `openclaw gateway` is running in a separate terminal (do not close it)
- [ ] `openclaw doctor` -> 0 errors
- [ ] `ollama list` -> shows `qwen3.5:9b` (or your configured model)
- [ ] `curl -s http://localhost:11434/api/tags | python -m json.tool` -> valid JSON with models list
- [ ] `ls ~/.openclaw/workspace/placements.db` -> file exists (run init_db.py if missing)
- [ ] `openclaw cron list` -> shows 4 placementclaw cron jobs (run setup_cron.py if missing)
- [ ] `cat ~/.openclaw/workspace/config.json` -> has real bot_token and chat_id (not placeholder values)
- [ ] Send "hello" to your Telegram bot -> it responds (OpenClaw is live)

## Watching the system in real time

### Terminal 1: OpenClaw Gateway logs
openclaw logs --follow
# Shows every inbound Telegram message, LLM response, tool call, and cron trigger.
# THIS IS THE MOST IMPORTANT WINDOW. Keep it open always.

### Terminal 2: PlacementClaw skill logs
tail -f ~/.openclaw/workspace/logs/placementclaw.jsonl | python -m json.tool
# Shows structured logs from every Python skill as they run.
# If a skill crashes, the crash entry appears here.

### Terminal 3: Your skill command
# Run skills here manually during testing.

### In Telegram (built-in OpenClaw commands)
/status        -> OpenClaw reports gateway health
/verbose on    -> OpenClaw narrates every step it takes (great for debugging)
/verbose off   -> Turn off narration
/trace on      -> Full LLM reasoning chain visible in chat
/trace off     -> Turn off trace

### Checking cron job health
openclaw cron list                    -> see all jobs and next scheduled run
openclaw cron runs --id {job-id}      -> see history of a specific job
openclaw cron show {job-id}           -> full job definition

## Testing job_monitor.py

### Dry run (safe — no SQLite writes, no Telegram sends)
cd ~/.openclaw/workspace
python skills/job_monitor.py --dry-run --verbose

Expected stdout:
  [HH:MM:SS] [JOB_MONITOR] [START] Loading config and student profile
  [HH:MM:SS] [JOB_MONITOR] [PROFILE] Target roles: ...
  [HH:MM:SS] [JOB_MONITOR] [SCRAPE] Internshala -> ...
  ... (full scraping output)
  [DRY RUN] Would send Telegram message: ...
  [DRY RUN] Would write to SQLite: ...
  [HH:MM:SS] [JOB_MONITOR] [DONE] ...

Expected: no Telegram message arrives, no SQLite changes.

### Live run
cd ~/.openclaw/workspace
python skills/job_monitor.py --verbose

Expected stdout: same as above but without [DRY RUN] prefix.
Expected Telegram: one message per matching job, with Apply ✓ / Skip ✗ buttons.

### Verify SQLite after live run
python -c "import sqlite3; conn = sqlite3.connect('placements.db'); rows = conn.execute('SELECT * FROM jobs_seen ORDER BY first_seen DESC LIMIT 5').fetchall(); [print(dict(r)) for r in rows]"

### Common failure: no jobs appear
Check: Is the role keyword in USER.md matching real job titles on Internshala?
Check: Is Internshala blocking the scraper? Look for RATE_LIMITED in the JSONL log.
Run with --verbose to see full HTTP responses.

### Common failure: 409 Conflict Telegram error
You have a Telegram polling loop in your Python code. Delete it.
OpenClaw handles polling. Python only sends.

## Testing handle_callback.py

### Dry run
cd ~/.openclaw/workspace
python skills/handle_callback.py --dry-run apply 1

Expected stdout:
  [DRY RUN] Would write to SQLite applications: ...
  [DRY RUN] Would send Telegram: ✅ Logged. Cover letter being drafted...

### Live run
1. Ensure there is a pending job row in pending_jobs.
2. Run: python skills/handle_callback.py apply <job_id>
3. Verify applications table has a new row.

## Testing app_drafter.py

### Dry run
cd ~/.openclaw/workspace
python skills/app_drafter.py --dry-run <job_id>

Expected stdout:
  [DRY RUN] Would write markdown: ...
  [DRY RUN] Would write pdf: ...
  [DRY RUN] Would send Telegram document: ...

### Live run
python skills/app_drafter.py <job_id>
Expected: drafts/<company>_<role>.md and .pdf files created, Telegram sends 2 documents.

## Testing intel_builder.py

### Dry run
cd ~/.openclaw/workspace
python skills/intel_builder.py --dry-run "Zepto"

Expected stdout:
  [SCRAPE] GFG -> Zepto
  [SCRAPE] Ambitionbox -> Zepto
  [DRY RUN] Would write dossier: intel/zepto.md

### Live run
python skills/intel_builder.py "Zepto"
Expected: intel/zepto.md exists with content.

## Testing gmail_watcher.py (IMAP)

### Prerequisites
- Set gmail_imap_user and gmail_imap_password in config.json
- Use an App Password if 2FA is enabled

### Test connection
python skills/scripts/refresh_gmail.py --verbose

### Dry run
python skills/gmail_watcher.py --dry-run --verbose
Expected: connects to IMAP, fetches unread emails, no SQLite writes.

## Testing ghost_detector.py

### Seed ghost test data
python skills/scripts/init_db.py --seed-ghost-test

### Dry run
python skills/ghost_detector.py --dry-run --verbose
Expected: "Found 1 ghosted applications" and a draft message printed.

## Testing weekly_digest.py

### Seed digest test data
python skills/scripts/init_db.py --seed-digest-test

### Dry run
python skills/weekly_digest.py --dry-run --verbose
Expected: digest text printed with correct numbers.

## Testing OpenClaw Integration

### Test 1: Confirm OpenClaw reads SOUL.md
In Telegram, send: "What is your personality?"
Expected: Response matches the tone/rules in SOUL.md

### Test 2: Confirm OpenClaw reads AGENTS.md
In Telegram, send: "What skills do you have?"
Expected: Agent lists the skills from AGENTS.md

### Test 3: Confirm heartbeat is running
Run: openclaw logs --follow
Wait up to 30 minutes.
Expected log entry: something with "heartbeat" — an agent turn that reads HEARTBEAT.md
If Ollama is down during this turn, you should receive a Telegram alert.

### Test 4: Confirm cron fires correctly
openclaw cron list
# Note the nextRun time for placementclaw-job-monitor
Wait until that time passes (or temporarily set the interval to 5m for testing).
openclaw logs --follow
# Expected: you see the cron job trigger and the Python script execute

### Test 5: Manually trigger a cron job NOW for testing
# Change interval to 1 minute for one job:
openclaw cron list   # get the job ID
# Edit it to --every "1m" temporarily, wait, then change back

### Test 6: Confirm Apply button works
1. Run: python skills/job_monitor.py (creates a pending job)
2. In Telegram: tap Apply ✓ on the message
3. In terminal: openclaw logs --follow (you should see the callback arrive)
4. Check SQLite:
   python -c "import sqlite3; conn=sqlite3.connect('placements.db'); print(conn.execute('SELECT * FROM applications').fetchall())"
Expected: one row with status=applied

## Full End-to-End Test

This test simulates a complete placement cycle.
Time required: approximately 20 minutes.

Step 1: Seed the database with test data
python skills/scripts/init_db.py --seed-full-test
# Creates: 5 fake applied jobs, 2 replied, 1 ghosted (15 days old), 1 offer

Step 2: Run the ghost detector
python skills/ghost_detector.py --verbose
Expected: Telegram message with follow-up draft for the ghosted application.

Step 3: Run the weekly digest
python skills/weekly_digest.py --verbose
Expected Telegram message showing:
  Applied this week: 5
  Replied: 2 (40% response rate)
  Ghosted (>10 days): 1
  Offers: 1

Step 4: Run the job monitor
python skills/job_monitor.py --verbose
Expected: at least one job alert in Telegram.

Step 5: Tap Apply ✓ on the job alert
Expected: "✅ Logged. Cover letter being drafted..." message arrives.
Then within 3 minutes: PDF + .md file arrives as Telegram attachment.

Step 6: Verify all state in SQLite
python skills/scripts/check_db.py
# Prints all tables in human-readable format

## Reading logs

### View last 20 log entries (pretty printed)
tail -20 ~/.openclaw/workspace/logs/placementclaw.jsonl | python -c "import sys, json
for line in sys.stdin:
    try:
        entry = json.loads(line)
        print(f\"{entry['ts'][:19]} [{entry['level']}] [{entry['skill']}] {entry['msg']}\")
    except: pass"

### View only errors
grep '"level":"ERROR"' ~/.openclaw/workspace/logs/placementclaw.jsonl | python -m json.tool

### View only critical events
grep '"level":"CRITICAL"' ~/.openclaw/workspace/logs/placementclaw.jsonl | python -m json.tool

### View Telegram send events
grep '"msg":"TELEGRAM_SENT"' ~/.openclaw/workspace/logs/placementclaw.jsonl

### View rate limit events
grep '"msg":"RATE_LIMITED"' ~/.openclaw/workspace/logs/placementclaw.jsonl

### Count events by skill
python -c "import json
from collections import Counter
counts = Counter()
with open('logs/placementclaw.jsonl') as f:
    for line in f:
        try:
            e = json.loads(line)
            counts[e['skill']] += 1
        except: pass
for skill, count in counts.most_common(): print(f'{skill}: {count}')"

### OpenClaw Gateway logs
openclaw logs             # last 100 entries
openclaw logs --follow    # live stream
openclaw logs --tail 50   # last 50 entries
