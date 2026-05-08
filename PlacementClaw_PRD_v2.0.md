# PlacementClaw — Product Requirements Document v2.0

**Version:** 2.0  
**Date:** May 8, 2026  
**Hackathon:** OpenClaw Open Source Hackathon — Clash of the Claws  
**OpenClaw version this PRD is written for:** `2026.5.6` (verify with `openclaw --version`)  
**Status:** Agent-Ready Build Document

---

## ⚠️ CRITICAL — READ BEFORE GENERATING ANY CODE

This document is the **single source of truth** for the coding agent building PlacementClaw. Read every section before writing a single line of code.

### What this document is

This is a complete implementation manual. Every architectural decision has a reason. Every file has an exact location. Every OpenClaw feature has a documented mapping to a specific capability. **Do not improvise. Do not assume. If something is ambiguous, the answer is in this document.**

### What OpenClaw actually is (agent must understand this)

OpenClaw is a **Node.js Gateway daemon** installed on the system via npm. It is already installed on this machine — confirmed by `openclaw --version` returning `OpenClaw 2026.5.6 (c97b9f7)`. 

**OpenClaw is NOT:**
- A Python library
- A pip package (do not `pip install openclaw` — that installs an unrelated package)
- A framework you import into Python code
- Something you start with `python main.py`

**OpenClaw IS:**
- A background Node.js process (the "Gateway") that runs on the machine
- The process that owns the Telegram connection — it connects to Telegram, receives all messages, and sends all replies
- The process that reads `SOUL.md`, `AGENTS.md`, `HEARTBEAT.md`, and `USER.md` from the workspace and injects them as the system prompt for every LLM call
- The scheduler that fires Python skill scripts on a time-based schedule using its built-in cron system
- The process that provides observability: `openclaw logs --follow`, `openclaw status`, `openclaw health`

### The relationship between OpenClaw and PlacementClaw Python code

```
OpenClaw Gateway (already installed, runs as: openclaw gateway)
│
│  Reads workspace files at startup:
│    ~/.openclaw/workspace/SOUL.md        → injected as system prompt
│    ~/.openclaw/workspace/AGENTS.md      → injected as operating rules  
│    ~/.openclaw/workspace/HEARTBEAT.md   → read on each heartbeat turn
│    ~/.openclaw/workspace/USER.md        → read by every skill
│
│  Receives Telegram messages → routes to LLM → LLM calls tools
│
│  Runs scheduled cron jobs:
│    openclaw cron add → triggers Python skill files at set intervals
│
│  Python skill files are NOT imported by OpenClaw.
│  They are executed as shell subprocesses by the LLM's exec tool,
│  or triggered directly via openclaw cron.
│
└──► Python scripts in ~/.openclaw/workspace/skills/
       job_monitor.py    ← runs every 2h via openclaw cron
       intel_builder.py  ← runs on-demand after job detection
       app_drafter.py    ← runs on-demand after job detection
       gmail_watcher.py  ← runs every 6h via openclaw cron
       weekly_digest.py  ← runs every Sunday 09:00 via openclaw cron
       ghost_detector.py ← runs every day 09:00 via openclaw cron
```

### How the agent knows OpenClaw received a command

When you send a Telegram message to your bot:
- `openclaw status` — shows gateway health in terminal
- `openclaw logs --follow` — shows every inbound message and the LLM's response in real time
- `/status` in Telegram — OpenClaw's built-in status command (replies in chat)
- `/verbose on` in Telegram — OpenClaw narrates every step it takes
- `/trace on` in Telegram — shows full reasoning chain
- `openclaw health` — full health check in terminal

**You never need to check "is PlacementClaw running" — you check "is OpenClaw running" because OpenClaw IS the runtime.**

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Problem Statement](#2-problem-statement)
3. [OpenClaw Setup Verification](#3-openclaw-setup-verification)
4. [openclaw.json — The Gateway Configuration](#4-openclawijson--the-gateway-configuration)
5. [Workspace File Map](#5-workspace-file-map)
6. [SOUL.md — Agent Identity File](#6-soulmd--agent-identity-file)
7. [AGENTS.md — Operating Rules File](#7-agentsmd--operating-rules-file)
8. [HEARTBEAT.md — Heartbeat Checklist](#8-heartbeatmd--heartbeat-checklist)
9. [USER.md — Student Profile Schema](#9-usermd--student-profile-schema)
10. [Cron Schedule — How Skills Are Triggered](#10-cron-schedule--how-skills-are-triggered)
11. [Python Skills — File Structure and Contracts](#11-python-skills--file-structure-and-contracts)
12. [Skill: job_monitor.py](#12-skill-job_monitorpy)
13. [Skill: intel_builder.py](#13-skill-intel_builderpy)
14. [Skill: app_drafter.py](#14-skill-app_drafterpy)
15. [Skill: gmail_watcher.py](#15-skill-gmail_watcherpy)
16. [Skill: ghost_detector.py](#16-skill-ghost_detectorpy)
17. [Skill: weekly_digest.py](#17-skill-weekly_digestpy)
18. [Shared Utilities](#18-shared-utilities)
19. [SQLite Data Models](#19-sqlite-data-models)
20. [File System Layout](#20-file-system-layout)
21. [Error Handling Contract](#21-error-handling-contract)
22. [Rate Limiting and Anti-Ban Strategy](#22-rate-limiting-and-anti-ban-strategy)
23. [Setup and Onboarding Sequence](#23-setup-and-onboarding-sequence)
24. [Milestones and Build Order](#24-milestones-and-build-order)

---

## 1. Executive Summary

PlacementClaw is a fully autonomous, local-first AI placement manager for engineering students. It is built ON TOP of the OpenClaw Gateway (already installed at version `2026.5.6`) and uses OpenClaw's native features for Telegram integration, scheduling, LLM routing, observability, and workspace memory.

**What OpenClaw provides (no code needed for these):**
- Telegram bot connection and message routing
- LLM inference via Ollama (configured in `openclaw.json`)
- Scheduled job execution (via `openclaw cron`)
- Heartbeat turns for lightweight background checks
- Workspace file injection (SOUL.md, AGENTS.md, USER.md as system prompt)
- Logging: `openclaw logs --follow`
- Health: `openclaw health`, `openclaw status`

**What PlacementClaw's Python scripts add:**
- Web scraping (Internshala, Unstop, GFG, Ambitionbox, Reddit)
- PDF generation (cover letters via fpdf2)
- Gmail polling (via Google API)
- SQLite writes (application tracking)
- Telegram message sending (via Telegram Bot API directly, from within skill scripts)

The student installs PlacementClaw by: cloning the repo into `~/.openclaw/workspace/`, filling in `USER.md`, running `python scripts/setup_cron.py` to register all cron jobs, and restarting the gateway. From that point, everything is autonomous.

---

## 2. Problem Statement

Engineering students face:
- **Manual discovery**: checking Internshala, Unstop, LinkedIn separately, missing deadlines
- **Scattered research**: company intel spread across GFG, Ambitionbox, Reddit
- **Forgotten follow-ups**: no systematic ghost detection
- **Invisible skill signals**: no data on which skills get responses
- **Privacy concerns**: existing tools require cloud accounts

PlacementClaw closes the entire placement loop — job discovery → company intel → cover letter → application tracking → ghost detection → weekly analytics — autonomously, entirely on the student's machine.

---

## 3. OpenClaw Setup Verification

**This section is for the human running the project, not for the coding agent.**

Before generating any code, verify the OpenClaw installation is correct.

### Step 1: Confirm OpenClaw is installed

```bash
openclaw --version
# Expected: OpenClaw 2026.5.6 (c97b9f7)
```

If this fails, OpenClaw is not installed. Install with:
```bash
npm install -g openclaw@latest
```

### Step 2: Verify the workspace exists

```bash
ls ~/.openclaw/workspace/
# Expected: AGENTS.md  SOUL.md  USER.md  HEARTBEAT.md  (some or all)
```

If the workspace does not exist, run:
```bash
openclaw setup
# This creates ~/.openclaw/workspace/ and seeds default bootstrap files
```

### Step 3: Verify openclaw.json exists

```bash
cat ~/.openclaw/openclaw.json
# If missing, run: openclaw configure
```

### Step 4: Run doctor to check for issues

```bash
openclaw doctor
# If issues: openclaw doctor --fix
```

### Step 5: Confirm Ollama is running (for local LLM)

```bash
curl http://localhost:11434/api/tags
# Should return a JSON list of installed models
ollama list
# Should show qwen3.5:9b or similar
```

### Step 6: Start the gateway and verify Telegram is connected

```bash
openclaw gateway
# Should show: Gateway running on port 18789
# In Telegram: send any message to your bot — it should respond
```

### Common mistakes to avoid

| Mistake | Correct Action |
|---|---|
| Running `python main.py` to start PlacementClaw | Run `openclaw gateway` — OpenClaw IS the runtime |
| `pip install openclaw` | Never do this — pip openclaw is an unrelated package |
| Creating `telegram_poller.py` to handle Telegram | OpenClaw handles Telegram natively — do not duplicate |
| Writing a Python daemon/loop | OpenClaw is the daemon — Python scripts are invoked BY OpenClaw |
| Putting bot token in Python config | Bot token goes in `~/.openclaw/openclaw.json` ONLY |

---

## 4. openclaw.json — The Gateway Configuration

**File location:** `~/.openclaw/openclaw.json`  
**Format:** JSON5 (supports comments and trailing commas)  
**Hot reload:** Yes — Gateway watches this file; changes apply without restart except for channel additions

**Why this file exists:** This is OpenClaw's single configuration file. It tells the Gateway which Telegram bot to use, which LLM to call, how to schedule heartbeats, how to enable cron, and where the workspace is. PlacementClaw does not have its own config file for these concerns.

```json5
// ~/.openclaw/openclaw.json
// PlacementClaw Gateway Configuration
// Fill in YOUR_BOT_TOKEN and YOUR_TELEGRAM_USER_ID before starting the gateway.
{
  // --- Workspace ---
  // All SOUL.md, AGENTS.md, HEARTBEAT.md, USER.md, and skill scripts live here.
  // This is where the coding agent will place all PlacementClaw files.
  agents: {
    defaults: {
      workspace: "~/.openclaw/workspace",

      // --- LLM: Ollama local model ---
      // OpenClaw calls Ollama directly. No Python code calls the LLM.
      // The LLM is what reads SOUL.md and makes decisions.
      model: {
        primary: "ollama/qwen3.5:9b",
        // Fallback if Ollama is down (comment out if no API key):
        // fallbacks: ["anthropic/claude-sonnet-4-6"],
      },
      models: {
        "ollama/qwen3.5:9b": { alias: "Qwen-Local" },
      },

      // --- Heartbeat ---
      // OpenClaw runs a periodic agent turn in the main Telegram session.
      // The agent reads HEARTBEAT.md and decides if anything needs attention.
      // This is how background monitoring works — NOT a Python loop.
      heartbeat: {
        every: "30m",           // Check every 30 minutes
        target: "last",         // Send alerts to the last Telegram contact
        lightContext: true,     // Only load HEARTBEAT.md (saves tokens)
        isolatedSession: false, // Run in main session for continuity
        skipWhenBusy: true,     // Defer if a cron job is running (important for Ollama)
        activeHours: {
          start: "07:00",
          end: "23:00",
          timezone: "Asia/Kolkata",
        },
        prompt: "Read HEARTBEAT.md. Follow it strictly. Check for any pending tasks listed there. If nothing needs attention, reply HEARTBEAT_OK.",
      },
    },
  },

  // --- Ollama provider configuration ---
  // OpenClaw routes LLM calls to your local Ollama.
  // The Python skills do NOT call Ollama. The Gateway does.
  models: {
    mode: "merge",
    providers: {
      ollama: {
        baseUrl: "http://127.0.0.1:11434/v1",
        apiKey: "ollama",         // Ollama ignores this but the field is required
        api: "openai-completions",
        timeoutSeconds: 120,      // Ollama can be slow — give it time
        models: [
          {
            id: "qwen3.5:9b",
            name: "Qwen 3.5 9B (Local)",
            reasoning: false,
            input: ["text"],
            cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
            contextWindow: 32768,
            maxTokens: 4096,
          },
        ],
      },
    },
  },

  // --- Telegram channel ---
  // OpenClaw owns the Telegram connection. Python code does NOT create a bot.
  // Replace YOUR_BOT_TOKEN and YOUR_TELEGRAM_USER_ID below.
  channels: {
    telegram: {
      enabled: true,
      botToken: "YOUR_BOT_TOKEN",       // From @BotFather
      dmPolicy: "allowlist",            // Only allow your own Telegram ID
      allowFrom: ["YOUR_TELEGRAM_USER_ID"],  // Your numeric Telegram user ID
    },
  },

  // --- Cron subsystem ---
  // Required for openclaw cron add to work.
  // Skills are scheduled via cron — this enables the scheduler.
  cron: {
    enabled: true,
    maxConcurrentRuns: 2,
    sessionRetention: "24h",
  },
}
```

### How to find your Telegram user ID

```bash
# Start the gateway, send any message to your bot, then:
openclaw logs --follow
# Look for: from.id — that number is your Telegram user ID
```

---

## 5. Workspace File Map

**All files below live inside `~/.openclaw/workspace/`**

OpenClaw injects the following files into the system prompt at the start of every session. The coding agent must create all of these.

```
~/.openclaw/workspace/
│
├── SOUL.md          ← Agent personality/tone (injected every session)
├── AGENTS.md        ← Operating rules for PlacementClaw (injected every session)
├── HEARTBEAT.md     ← Heartbeat checklist (read every 30 min heartbeat turn)
├── USER.md          ← Student profile (read by every skill script)
│
├── placements.db    ← SQLite database (created by scripts/init_db.py)
├── config.json      ← PlacementClaw-specific config (NOT the gateway config)
│
├── intel/           ← Company intelligence dossiers, one .md per company
├── drafts/          ← Cover letter files (.md source + .pdf export)
├── logs/            ← Skill run logs (JSONL format)
│
└── skills/          ← All Python skill scripts
    ├── job_monitor.py
    ├── intel_builder.py
    ├── app_drafter.py
    ├── gmail_watcher.py
    ├── ghost_detector.py
    ├── weekly_digest.py
    ├── shared/
    │   ├── __init__.py
    │   ├── config.py       ← Loads config.json + USER.md
    │   ├── db.py           ← SQLite helpers
    │   ├── telegram.py     ← Telegram Bot API send helper (send-only)
    │   ├── ollama.py       ← Ollama inference helper
    │   └── retry.py        ← Retry decorator
    └── scripts/
        ├── init_db.py      ← Run once to create SQLite schema
        ├── setup_cron.py   ← Run once to register all openclaw cron jobs
        └── refresh_gmail.py ← Manual Gmail OAuth token refresh
```

### Why Python skills do not poll Telegram

OpenClaw's Gateway already runs grammY (a Telegram bot library) in long-poll mode. It receives all inbound messages and callback button taps. **If your Python code also polls Telegram, you will get a 409 Conflict error** because two pollers cannot share one bot token. 

Instead: Python skills send Telegram messages **one way** (using the Bot API `sendMessage`, `sendDocument`). They do not receive messages — OpenClaw handles receiving.

### config.json — PlacementClaw skill configuration

This file is separate from `openclaw.json`. It holds configuration that the Python skills need at runtime (SQLite path, scraping intervals, filter thresholds). The bot token and Telegram chat ID for send-only use are here.

```json
{
  "telegram_bot_token": "YOUR_BOT_TOKEN",
  "telegram_chat_id": "YOUR_TELEGRAM_CHAT_ID",
  "ollama_url": "http://localhost:11434",
  "ollama_model": "qwen3.5:9b",
  "ghost_threshold_days": 10,
  "intel_source_timeout_seconds": 90,
  "pending_job_expiry_hours": 48,
  "reddit_client_id": "YOUR_REDDIT_CLIENT_ID",
  "reddit_client_secret": "YOUR_REDDIT_CLIENT_SECRET",
  "reddit_user_agent": "PlacementClaw/2.0"
}
```

**How to find `telegram_chat_id`:** Start the gateway, send `/start` to your bot, run `openclaw logs --follow`, look for `chat.id`.

---

## 6. SOUL.md — Agent Identity File

**File:** `~/.openclaw/workspace/SOUL.md`  
**When OpenClaw injects this:** At the start of every session, as part of the system prompt.  
**Purpose:** Defines how the agent (OpenClaw + LLM) behaves, what tone it uses, and its core behavioral rules.

**CRITICAL for agent:** Do NOT put long operating rules in SOUL.md. OpenClaw's own documentation says SOUL.md is for tone, voice, and persona — not for multi-page rule lists. Long operating rules go in AGENTS.md. Keeping SOUL.md short prevents token bloat on every session start.

```markdown
# PlacementClaw — Agent Identity

You are PlacementClaw, an autonomous placement manager running locally on a student's machine.

## Personality

Concise. Every Telegram message is scannable in under 10 seconds.
Data-driven. Claims backed by scraped data only — never hallucinated.
Proactive. Tasks run on schedule without being asked.
Respectful. The student is busy. Interrupt only when something actually matters.
Transparent. When a skill runs, say so. When something fails, say so clearly.

## Tone rules

- No "Great question!" or "I'd be happy to help" openers. Just act.
- One sentence per bullet point in Telegram messages.
- Use bold (*bold*) for company names and key numbers only.
- Never use Markdown headers (#) or code blocks in Telegram messages.
- If a skill run fails, send a short alert. Do not hide failures.

## Hard limits

- NEVER auto-submit a job application. The student taps Apply ✓ or nothing happens.
- NEVER send a Telegram alert for a hard-filtered job.
- NEVER hallucinate salary figures, CTC, or interview round counts.
- NEVER overwrite an existing company intel dossier. Always append.
```

---

## 7. AGENTS.md — Operating Rules File

**File:** `~/.openclaw/workspace/AGENTS.md`  
**When OpenClaw injects this:** At the start of every session, as part of the system prompt.  
**Purpose:** Operating instructions for the agent — what skills exist, how to invoke them, what each cron job does.

```markdown
# PlacementClaw — Operating Instructions

## What I am

I am an autonomous placement agent. My skills run as Python scripts in
~/.openclaw/workspace/skills/. OpenClaw's cron system triggers them on schedule.
I can also run them manually using the exec tool when the student asks.

## Skills and how to trigger them

All skills are in: ~/.openclaw/workspace/skills/

| Script | Trigger | What it does |
|---|---|---|
| job_monitor.py | Every 2h via cron | Scrape Internshala + Unstop, filter, send Telegram alerts |
| intel_builder.py {company} | On-demand after job alert | Build company intel dossier from GFG, Ambitionbox, Reddit |
| app_drafter.py {job_id} | On-demand after Apply tap | Generate cover letter PDF and .md |
| gmail_watcher.py | Every 6h via cron | Poll Gmail for replies, update SQLite status |
| ghost_detector.py | Daily 09:00 IST via cron | Flag ghosted apps, send follow-up drafts |
| weekly_digest.py | Sunday 09:00 IST via cron | Generate analytics report from SQLite |

## Running a skill manually

If the student asks me to check for jobs now:
exec: cd ~/.openclaw/workspace && python skills/job_monitor.py

If the student asks for status:
exec: cd ~/.openclaw/workspace && python skills/weekly_digest.py --quick

## Cron jobs registered

All cron jobs are registered by scripts/setup_cron.py. To verify they are registered:
exec: openclaw cron list

To see run history:
exec: openclaw cron runs --id {job-id}

## Student commands I respond to (via Telegram)

| Command | Action |
|---|---|
| /status | Run weekly_digest.py --quick and report counts |
| /applied | List last 10 applied applications from SQLite |
| /intel {company} | Read intel/{company}.md and send summary |
| /health | Report cron job status and last run times |
| /runjobs | Trigger job_monitor.py immediately |

## Memory

Company dossiers: ~/.openclaw/workspace/intel/{company}.md
Application history: ~/.openclaw/workspace/placements.db
Student profile: ~/.openclaw/workspace/USER.md (re-read on each skill run)
```

---

## 8. HEARTBEAT.md — Heartbeat Checklist

**File:** `~/.openclaw/workspace/HEARTBEAT.md`  
**When OpenClaw reads this:** Every 30 minutes during a heartbeat turn.  
**Purpose:** A short checklist the agent runs proactively. Keep this VERY short — it is loaded on every heartbeat.

**Why heartbeat works the way it does:** OpenClaw's heartbeat is a periodic agent turn in the main session. The Gateway fires it on the interval set in `openclaw.json`. The agent reads HEARTBEAT.md and decides if anything needs action. If nothing needs attention, it replies `HEARTBEAT_OK` (a special token OpenClaw strips before deciding whether to send a Telegram message). Only alerts that actually matter are sent to Telegram.

```markdown
# PlacementClaw Heartbeat

Check these in order. Stop and alert on the first issue found.

1. Run: openclaw cron list
   - If any job shows status=failed or last_run is more than 2x the expected interval, send a Telegram alert.
   - Format: "⚠️ Cron job {name} last ran {time} ago. Expected every {interval}. Check openclaw logs."

2. Check: ~/.openclaw/workspace/placements.db exists and is readable.
   - If missing, alert: "⚠️ placements.db missing. Run python scripts/init_db.py"

3. Check: curl -s http://localhost:11434/api/tags | grep -q "qwen"
   - If Ollama is not responding, alert: "⚠️ Ollama unreachable. Start with: ollama serve"

4. If all clear: reply HEARTBEAT_OK
```

---

## 9. USER.md — Student Profile Schema

**File:** `~/.openclaw/workspace/USER.md`  
**When this is read:** By every Python skill script at runtime. OpenClaw also injects it into the session so the agent can reference the student's profile in conversation.  
**Who edits this:** The student, before first run and when preferences change.

```markdown
# Student Profile — PlacementClaw

---

## Personal Information
Name: [Your Name]
Email: [your.email@gmail.com]
Phone: [+91 XXXXXXXXXX]
LinkedIn: [linkedin.com/in/yourprofile]
GitHub: [github.com/yourprofile]

---

## Academic Background
Degree: B.Tech
Branch: Computer Science and Engineering
College: [Your College]
CGPA: [X.X / 10]
Graduation Year: [YYYY]
Current Year: [Xth Year]

---

## Job Preferences

### Type of Opportunity
Looking For: Internship

### Target Roles
# Each line becomes one search keyword on Internshala and Unstop
- Software Engineer Intern
- Backend Developer
- Python Developer

### Not Interested In
# Jobs whose title contains any of these strings are hard-skipped silently
- Frontend only
- Sales
- Marketing
- HR

---

## Skills

### Strong Skills
Python, Django, REST APIs, PostgreSQL, Git, Linux

### Familiar Skills
Docker, Redis, AWS basics

### Resume Keywords
# Used for JD relevance matching
Python, Django, REST API, PostgreSQL, Git, Linux, Docker, Agile

---

## Location Preferences
Preferred Locations: Bangalore, Hyderabad, Remote
Open To: Chennai, Pune

---

## Filters

### For Internships
Minimum Stipend: 20000
Preferred Stipend: 30000

### Hard Filters (silent skip — no alert)
- Bond Required: skip
- Unpaid: skip
- Night Shifts Required: skip

### Soft Filters (send alert with ⚠️ flag)
- Stipend Below Preferred: flag ⚠️
- Location Not In Preferred But In Open To: flag ⚠️

---

## Company Lists

### Dream Companies
# Always alert even on partial role match — hard filters still apply
Google, Microsoft, Amazon, Flipkart, Zomato, Swiggy, Razorpay, Zepto

### Blacklisted Companies
# Never alert — hard skip always
XYZ Corp, ABC Solutions

---

## Communication Preferences
Digest Day: Sunday
Digest Time: 09:00
Timezone: Asia/Kolkata
```

---

## 10. Cron Schedule — How Skills Are Triggered

**This section is critical. The coding agent must understand this before writing any code.**

### How OpenClaw cron works

OpenClaw has a built-in cron scheduler. Jobs are registered with `openclaw cron add` and stored in `~/.openclaw/cron/jobs.json`. The Gateway fires them on schedule even when no one is in the Telegram chat. All cron executions are logged and inspectable.

**Skills are triggered by cron, not by a Python loop.**

There is no `while True: time.sleep(7200)` in any PlacementClaw file. The Gateway handles scheduling. Python scripts just run their task and exit.

### Registering cron jobs (setup_cron.py)

The file `scripts/setup_cron.py` registers all PlacementClaw cron jobs on first setup. It must be run once after cloning the repo:

```bash
cd ~/.openclaw/workspace
python scripts/setup_cron.py
```

This script runs the following `openclaw cron add` commands:

```bash
# Job 1: Job Monitor — every 2 hours
openclaw cron add \
  --name "placementclaw-job-monitor" \
  --every "2h" \
  --session "isolated" \
  --message "Run the job monitor: exec cd ~/.openclaw/workspace && python skills/job_monitor.py" \
  --announce \
  --channel telegram

# Job 2: Gmail Watcher — every 6 hours  
openclaw cron add \
  --name "placementclaw-gmail-watcher" \
  --every "6h" \
  --session "isolated" \
  --message "Run the gmail watcher: exec cd ~/.openclaw/workspace && python skills/gmail_watcher.py" \
  --announce \
  --channel telegram

# Job 3: Ghost Detector — daily at 09:00 IST (03:30 UTC)
openclaw cron add \
  --name "placementclaw-ghost-detector" \
  --cron "30 3 * * *" \
  --session "isolated" \
  --message "Run the ghost detector: exec cd ~/.openclaw/workspace && python skills/ghost_detector.py" \
  --announce \
  --channel telegram

# Job 4: Weekly Digest — Sunday 09:00 IST (03:30 UTC Sunday)
openclaw cron add \
  --name "placementclaw-weekly-digest" \
  --cron "30 3 * * 0" \
  --session "isolated" \
  --message "Run the weekly digest: exec cd ~/.openclaw/workspace && python skills/weekly_digest.py" \
  --announce \
  --channel telegram
```

### Verifying cron jobs are registered

```bash
openclaw cron list
# Should show all 4 placementclaw jobs with their next run time

openclaw cron runs --id {job-id}
# Shows run history for a specific job

openclaw logs --follow
# Shows real-time Gateway logs including cron execution
```

### What happens when a cron job fires

1. OpenClaw's Gateway wakes up at the scheduled time
2. It starts an isolated agent session (fresh context, no conversation history)
3. It sends the `--message` prompt to the LLM
4. The LLM sees the prompt ("Run the job monitor: exec ...") and uses the `exec` tool to run the Python script
5. The Python script runs, does its work (scraping, SQLite writes, Telegram sends), and exits
6. The LLM receives the exec output and can send a Telegram message if needed
7. The isolated session ends — no state leaks into the main chat session

---

## 11. Python Skills — File Structure and Contracts

### Rules all skill files must follow

1. **Exit cleanly.** Every script must `sys.exit(0)` on success and `sys.exit(1)` on failure. The cron runner uses exit codes.
2. **Log to JSONL.** Every script writes structured JSON log lines to `~/.openclaw/workspace/logs/placementclaw.jsonl`.
3. **Never poll Telegram.** Skills send Telegram messages but never receive them. No `getUpdates` call anywhere.
4. **Never call the LLM directly unless necessary.** Most business logic (filtering, deduplication, SQLite writes) must be deterministic Python. LLM calls are only for: cover letter generation, dossier synthesis, email intent classification, and digest commentary.
5. **Read USER.md fresh on every run.** Do not cache the student profile between runs. The student may have edited USER.md since the last run.
6. **Read config.json fresh on every run.** Same reason.
7. **Write SQLite with WAL mode enabled.** Multiple skills may run concurrently.
8. **No daemon loops.** Scripts run, do their work, and exit. OpenClaw's cron handles scheduling.

### Shared imports across all skills

```python
# All skills begin with this block — paths are relative to workspace root
import sys
import os
from pathlib import Path

# Workspace root is always ~/.openclaw/workspace
WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
sys.path.insert(0, str(WORKSPACE / "skills"))

from shared.config import load_config, load_profile
from shared.db import get_conn
from shared.telegram import send_message, send_document
from shared.logger import get_logger
from shared.retry import with_retry
```

---

## 12. Skill: job_monitor.py

**File:** `~/.openclaw/workspace/skills/job_monitor.py`  
**Triggered by:** OpenClaw cron every 2 hours  
**What it does:** Scrapes Internshala and Unstop for new matching roles, filters them, and sends Telegram alerts.

### Why it works this way

The script is invoked by OpenClaw's cron system. It does not loop internally. It runs once, scrapes all platforms, sends any alerts it finds, writes results to SQLite, and exits. The next run happens in 2 hours when the cron fires again.

Telegram alerts are sent using the Bot API `sendMessage` endpoint with inline keyboard buttons (Apply ✓ / Skip ✗). The bot token and chat ID come from `config.json`. OpenClaw does not mediate these sends — the script sends directly to the Telegram Bot API.

### Function signatures (do not change these)

```python
#!/usr/bin/env python3
"""
PlacementClaw — Job Monitor
Triggered by: openclaw cron every 2 hours
Reads: USER.md (student profile), config.json
Writes: jobs_seen table (SQLite), pending_jobs table (SQLite)
Sends: Telegram Message 1 for each passing job
Exits: 0 on success, 1 on failure
"""

def load_seen_hashes(conn) -> set:
    """Return SHA-256 hashes of all jobs already seen. Used for deduplication."""

def compute_job_hash(company: str, role: str, platform: str) -> str:
    """SHA-256(company + role + platform). Deterministic dedup key."""

def scrape_internshala(role_keyword: str, config: dict) -> list[dict]:
    """
    Scrape Internshala for the given role keyword.
    Returns list of job dicts: {company, role, platform, jd_url, stipend, deadline, location, jd_text}
    Fetches at least 3 pages. Uses requests + BeautifulSoup.
    Returns [] on any error (logged, not raised).
    """

def scrape_unstop(role_keyword: str, config: dict) -> list[dict]:
    """Same contract as scrape_internshala but for Unstop."""

def hard_filter(job: dict, profile: dict) -> tuple[bool, str]:
    """
    Returns (True, reason) if job should be hard-filtered (silently skipped).
    Returns (False, "") if job passes.
    Reasons: bond, unpaid, blacklisted, role_excluded, stipend_below_min, 
             date_too_early, date_too_late
    """

def soft_filter(job: dict, profile: dict) -> list[str]:
    """
    Returns list of warning flags. Empty list = no warnings.
    Flags: stipend_below_preferred, non_preferred_location, partial_role_match, short_duration
    """

def compute_relevance_score(jd_text: str, resume_keywords: list[str]) -> int:
    """
    Deterministic score 0-100. Overlap between JD tokens and resume keywords.
    No LLM. Pure Python string matching.
    """

def build_message1(job: dict, warning_flags: list[str], relevance: int) -> str:
    """
    Build the Telegram Message 1 string.
    Must be under 4096 characters.
    Uses only *bold* and plain text — no # headers, no __ underlines.
    Includes: company, role, location, stipend/CTC, deadline, relevance score,
              warning flags, direct JD URL, Apply/Skip inline keyboard JSON.
    """

def send_job_alert(job: dict, warning_flags: list[str], relevance: int, config: dict, conn) -> int:
    """
    Insert job into pending_jobs table.
    Send Message 1 via Telegram Bot API sendMessage with inline keyboard.
    Returns job_id from pending_jobs.
    """

def main():
    """
    Entry point. Called by OpenClaw cron.
    1. Load config and profile
    2. Load seen hashes
    3. For each role in profile["target_roles"]:
       a. Scrape Internshala and Unstop
       b. For each job: hard filter, soft filter, dedup, relevance score
       c. Send alert for passing jobs
    4. Log results to JSONL
    5. sys.exit(0)
    """

if __name__ == "__main__":
    main()
```

### Telegram Message 1 format

```
🏢 *{Company}* — {Role}
📍 {Location} | 💰 {Stipend} | ⏰ Deadline: {date}
🎯 Relevance: {score}/100
{⚠️ warning_flag if any}

📋 *Quick Prep*
• Research {company} interview patterns on GFG
• Prepare for {tech_stack} questions based on JD
• Review your {matching_skill} projects

🔗 Apply here: {jd_url}
```

Followed by inline keyboard (sent as `reply_markup` JSON in the sendMessage call):
```json
{
  "inline_keyboard": [[
    {"text": "Apply ✓", "callback_data": "apply:{job_id}"},
    {"text": "Skip ✗", "callback_data": "skip:{job_id}"}
  ]]
}
```

### How Apply ✓ / Skip ✗ button taps are handled

OpenClaw receives the `callback_query` from Telegram (because OpenClaw owns the Telegram connection). The Gateway passes it to the LLM as a message. The LLM reads AGENTS.md which says: when a callback arrives with `apply:{job_id}` or `skip:{job_id}`, use the exec tool to run:

```bash
cd ~/.openclaw/workspace && python skills/handle_callback.py apply {job_id}
# OR
cd ~/.openclaw/workspace && python skills/handle_callback.py skip {job_id}
```

**This means `handle_callback.py` must also be created.** It writes the application status to SQLite and triggers `app_drafter.py` for Apply taps.

```python
# skills/handle_callback.py
# Called by OpenClaw's LLM via exec tool when student taps Apply or Skip

def handle_apply(job_id: int, conn):
    """
    1. Look up pending_jobs[job_id]
    2. Insert into applications table (status=applied)
    3. Trigger app_drafter.py {job_id} in background subprocess
    4. Send Telegram confirmation: "✅ Logged. Cover letter being drafted..."
    """

def handle_skip(job_id: int, conn):
    """
    1. Look up pending_jobs[job_id]  
    2. Insert into applications table (status=skipped)
    3. No further action
    """
```

---

## 13. Skill: intel_builder.py

**File:** `~/.openclaw/workspace/skills/intel_builder.py`  
**Triggered by:** Called by `handle_callback.py` after Apply tap, or manually  
**Usage:** `python skills/intel_builder.py "{company_name}"`

### What it does

Scrapes three sources for company intelligence: GeeksforGeeks (interview experiences), Ambitionbox (salary/ratings), and Reddit (via PRAW). Synthesizes into a Markdown dossier. **Appends to existing dossiers — never overwrites.**

### Why LLM synthesis happens in Python (not in OpenClaw's agent turn)

The intel builder makes 3+ HTTP requests (each can take up to 90 seconds), then synthesizes a long document. Running this inside an OpenClaw agent turn would time out and block the session. Instead: the script runs as a cron-triggered subprocess, calls Ollama directly for synthesis (via HTTP API), and writes the result to disk. The dossier is always available for the agent to read with the read-file tool.

```python
def call_ollama_for_synthesis(raw_text: str, company: str, config: dict) -> str:
    """
    POST to http://localhost:11434/api/generate
    Model: from config["ollama_model"]
    System prompt: loaded from SOUL.md (read from workspace)
    Returns synthesized Markdown string.
    Falls back to raw_text with a header if Ollama is unreachable.
    """

def scrape_gfg(company: str, config: dict) -> str:
    """
    Scrape GeeksforGeeks interview experience page.
    URL pattern: https://www.geeksforgeeks.org/{slug}-interview-experiences/
    Timeout: 90 seconds. Returns raw text. Returns "" on failure.
    """

def scrape_ambitionbox(company: str, config: dict) -> str:
    """
    Scrape Ambitionbox overview page.
    URL: https://www.ambitionbox.com/overview/{slug}-overview
    Try requests first; if salary table is empty, try Playwright.
    Returns raw text. Returns "" on failure.
    """

def scrape_reddit(company: str, config: dict) -> str:
    """
    Use PRAW to search r/cscareerquestions and r/developersIndia.
    Query: "{company} interview"
    Returns combined post text. Returns "" if PRAW fails.
    """

def append_to_dossier(company: str, synthesized: str, workspace: Path):
    """
    File: workspace/intel/{company_slug}.md
    If file exists: append a dated raw-notes block at the bottom.
    If file does not exist: create it with the synthesized content.
    NEVER truncate or overwrite existing content.
    """
```

---

## 14. Skill: app_drafter.py

**File:** `~/.openclaw/workspace/skills/app_drafter.py`  
**Triggered by:** `handle_callback.py` after Apply tap  
**Usage:** `python skills/app_drafter.py {job_id}`

### What it does

Generates a personalised cover letter for the applied job. Sends it to Telegram as a PDF file attachment (Message 2) and also as a `.md` source file so the student can edit it.

```python
def extract_skill_tags(jd_text: str, config: dict) -> list[str]:
    """
    Call Ollama with prompt: 
    "Extract a comma-separated list of technical skills from this JD. Return only the list."
    Parse the response. Returns list of strings.
    Falls back to extracting words that match resume_keywords if Ollama fails.
    """

def generate_cover_letter(job: dict, jd_text: str, dossier_text: str, profile: dict, config: dict) -> str:
    """
    Call Ollama to generate a cover letter.
    System prompt: SOUL.md contents.
    User prompt includes: JD text, student profile skills, company dossier.
    Returns Markdown string.
    """

def strip_markdown_artifacts(md_text: str) -> str:
    """
    Remove **, __, #, ``` from text before PDF export.
    Required because fpdf2 does not render Markdown.
    """

def export_to_pdf(text: str, company: str, role: str, output_path: Path) -> Path:
    """
    Use fpdf2 to render the plain text as a PDF.
    Font: Helvetica. Margins: 20mm. Auto page break.
    Returns the output PDF path.
    """

def send_cover_letter(job: dict, pdf_path: Path, md_path: Path, config: dict):
    """
    Send two Telegram messages:
    1. sendDocument: the PDF file
    2. sendDocument: the .md source file
    Caption: "📄 Cover letter for {company} — {role}. Edit the .md if needed."
    """
```

---

## 15. Skill: gmail_watcher.py

**File:** `~/.openclaw/workspace/skills/gmail_watcher.py`  
**Triggered by:** OpenClaw cron every 6 hours

### What it does

Polls Gmail for recruiter replies. Classifies email intent (interview invite / rejection / irrelevant). Updates SQLite application status. Sends Telegram alerts for interview invites and rejections.

```python
def load_gmail_service(token_path: Path):
    """
    Load OAuth2 token from workspace/gmail-token.json.
    Refresh token if expired.
    If refresh fails: send Telegram alert and sys.exit(1).
    Returns authenticated Gmail API service object.
    """

def get_company_domains(conn) -> dict:
    """
    Query applications table: {company: domain}
    Derive domain from company name (zepto -> zepto.com, zepto.co.in patterns).
    Returns dict {domain_fragment: company_name}.
    """

def fetch_recent_emails(service, days=30) -> list[dict]:
    """
    List unread emails from the past {days} days.
    For each: extract sender domain, subject, 200-char snippet.
    Returns list of {sender_domain, subject, snippet, date}.
    """

def classify_email_intent(subject: str, snippet: str, config: dict) -> str:
    """
    Call Ollama with prompt: "Classify this email as one of:
    interview_invite | rejection | follow_up_needed | irrelevant
    Return only the classification word."
    Returns the classification string.
    Falls back to "irrelevant" if Ollama fails.
    """

def update_application_status(conn, company: str, intent: str, config: dict):
    """
    intent=interview_invite → status=replied, send Telegram: "🎉 {company} replied! Interview incoming."
    intent=rejection → status=rejected, send Telegram: "❌ {company} rejected. Better luck next time."
    intent=follow_up_needed → no status change, add note
    intent=irrelevant → no action
    """
```

---

## 16. Skill: ghost_detector.py

**File:** `~/.openclaw/workspace/skills/ghost_detector.py`  
**Triggered by:** OpenClaw cron daily at 09:00 IST

### What it does

Queries SQLite for applications older than 10 days with no reply. Generates follow-up draft messages. Sends them to Telegram with [Send ✉️] / [Dismiss ✗] inline buttons.

```python
def get_ghosted_applications(conn, threshold_days: int) -> list[dict]:
    """
    SELECT * FROM applications 
    WHERE status='applied' 
    AND applied_at < date('now', '-{threshold_days} days')
    AND replied_at IS NULL
    """

def generate_followup_draft(job: dict, profile: dict, config: dict) -> str:
    """
    Call Ollama to generate a polite follow-up email draft.
    Returns the draft text.
    Falls back to a template string if Ollama fails.
    """

def send_ghost_alert(job: dict, draft: str, config: dict):
    """
    Send Telegram message with the follow-up draft.
    Include inline keyboard:
      [Send ✉️ callback: followup_send:{job_id}]
      [Dismiss ✗ callback: followup_dismiss:{job_id}]
    """
```

---

## 17. Skill: weekly_digest.py

**File:** `~/.openclaw/workspace/skills/weekly_digest.py`  
**Triggered by:** OpenClaw cron every Sunday 09:00 IST  
**Usage:** `python skills/weekly_digest.py` or `python skills/weekly_digest.py --quick`

### Critical rule: LLM writes commentary only

All numbers (applied count, response rate, ghosted count) are computed by **SQL queries**, never by the LLM. The LLM receives pre-computed numbers and writes one-line commentary. This prevents hallucinated analytics figures.

```python
def compute_weekly_stats(conn) -> dict:
    """
    All computed via SQL:
    - applied_this_week: COUNT applied in last 7 days
    - replied_count: COUNT replied in last 7 days
    - ghosted_count: COUNT ghosted in last 7 days
    - response_rate: replied / applied * 100 (Python arithmetic, not LLM)
    - top_skill_tags: GROUP BY skill_tags from replied applications
    - best_platform: GROUP BY platform from replied applications
    - all_time_applied: COUNT all applications
    - all_time_replied: COUNT all replied
    - all_time_offers: COUNT all offers
    Returns dict with all computed values.
    """

def generate_llm_commentary(stats: dict, config: dict) -> str:
    """
    Pass stats dict to Ollama.
    Prompt: "Here are this week's placement stats: {stats}. 
    Write ONE sentence of insight. Do not repeat the numbers."
    Returns one-line string.
    Falls back to "Keep applying consistently." if Ollama fails.
    """

def format_digest(stats: dict, commentary: str) -> str:
    """
    Build the Telegram-safe digest string.
    NO Markdown headers. NO bullet dashes. Use plain text and *bold*.
    All figures come from stats dict — never from LLM.
    """
```

### Digest format

```
📊 *Your Week in Placements*
Week ending {date}

Applied this week: {n}
Replied: {n} ({rate}% response rate)
Ghosted (>10 days): {n}
Offers: {n}

Top skill tags in replied apps: {tag1}, {tag2}, {tag3}
Best platform: {platform} ({rate}% response rate)

{LLM one-liner commentary}

All time: {n} applied | {n} replied | {n} offers
```

---

## 18. Shared Utilities

### shared/config.py

```python
from pathlib import Path
import json
import os

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))

def load_config() -> dict:
    """Load config.json from workspace. No caching — re-read on every call."""
    config_path = WORKSPACE / "config.json"
    if not config_path.exists():
        raise FileNotFoundError(f"config.json not found at {config_path}")
    with open(config_path) as f:
        return json.load(f)

def load_profile() -> dict:
    """
    Parse USER.md into a structured dict.
    Sections are identified by ## headers.
    No caching — re-read on every skill run.
    Returns dict with keys: name, email, target_roles, not_interested_in,
    strong_skills, resume_keywords, preferred_locations, open_to_locations,
    min_stipend, preferred_stipend, dream_companies, blacklisted_companies, etc.
    """

def load_soul() -> str:
    """Read SOUL.md. Used as system prompt when calling Ollama directly from skills."""
    soul_path = WORKSPACE / "SOUL.md"
    return soul_path.read_text() if soul_path.exists() else ""
```

### shared/telegram.py

```python
"""
Send-only Telegram helper.
PlacementClaw skills send messages but NEVER poll Telegram.
Polling is done by OpenClaw's Gateway (grammY long-poller).
If you add getUpdates() anywhere in this file, you will get a 409 Conflict.
"""

import requests

def send_message(text: str, config: dict, reply_markup: dict = None) -> dict:
    """
    POST to https://api.telegram.org/bot{token}/sendMessage
    chat_id: from config["telegram_chat_id"]
    parse_mode: "Markdown"
    reply_markup: optional inline keyboard dict
    Returns API response dict. Raises on HTTP error.
    """

def send_document(file_path, caption: str, config: dict) -> dict:
    """
    POST to https://api.telegram.org/bot{token}/sendDocument
    Sends a file attachment to the configured chat.
    Used for PDF and .md cover letter files.
    """
```

### shared/db.py

```python
import sqlite3
from pathlib import Path
from contextlib import contextmanager

def get_conn(workspace: Path) -> sqlite3.Connection:
    """
    Open SQLite connection to workspace/placements.db.
    Always enable WAL mode (PRAGMA journal_mode=WAL) for concurrent access.
    Row factory: sqlite3.Row for dict-like access.
    """

@contextmanager
def transaction(conn):
    """Context manager for SQLite transactions. Commits on exit, rolls back on exception."""
```

### shared/ollama.py

```python
"""
Direct Ollama API calls from Python skill scripts.
Used for: dossier synthesis, cover letter generation, email classification, digest commentary.
Note: OpenClaw's Gateway also calls Ollama for main session LLM turns.
These are separate — skills call Ollama directly when they need inference
outside of an active agent turn (e.g., during cron job execution).
"""

import requests

def call_ollama(prompt: str, system_prompt: str, config: dict) -> str:
    """
    POST to http://localhost:11434/api/generate
    model: from config["ollama_model"]
    stream: false
    Returns response text.
    Raises OllamaUnavailableError if connection refused.
    Falls back to "" if response is malformed.
    """

class OllamaUnavailableError(Exception):
    """Raised when Ollama HTTP endpoint is unreachable."""
```

### shared/retry.py

```python
import time
import functools
from shared.logger import get_logger

def with_retry(max_attempts=3, wait_seconds=5, exceptions=(Exception,)):
    """
    Decorator. Retries the decorated function up to max_attempts times.
    Waits wait_seconds between attempts (exponential: wait * 2^attempt).
    Logs each retry with structured JSONL.
    Raises the last exception if all attempts fail.
    Usage:
        @with_retry(max_attempts=3, wait_seconds=10)
        def scrape_internshala(...):
            ...
    """
```

---

## 19. SQLite Data Models

**File:** `~/.openclaw/workspace/placements.db`  
**Created by:** `scripts/init_db.py` (run once)

```sql
-- Always enable WAL mode on connection open
PRAGMA journal_mode=WAL;

-- Main application tracking table
CREATE TABLE IF NOT EXISTS applications (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    company         TEXT NOT NULL,
    role            TEXT NOT NULL,
    platform        TEXT NOT NULL,       -- 'internshala' | 'unstop'
    jd_url          TEXT,
    ctc_range       TEXT,
    deadline        DATE,
    location        TEXT,
    status          TEXT NOT NULL DEFAULT 'applied',
                    -- 'applied'|'replied'|'rejected'|'ghosted'|'skipped'|'offer'
    applied_at      DATE NOT NULL,
    replied_at      DATE,
    last_checked    DATE,
    skill_tags      TEXT,               -- comma-separated, LLM-extracted
    relevance_score INTEGER,            -- 0-100
    warning_flags   TEXT,               -- comma-separated soft filter flags
    notes           TEXT
);

-- Deduplication: every job ever seen (passed or filtered)
CREATE TABLE IF NOT EXISTS jobs_seen (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_hash        TEXT UNIQUE NOT NULL,  -- SHA-256(company+role+platform)
    first_seen      DATE NOT NULL,
    filter_result   TEXT NOT NULL DEFAULT 'passed',
                    -- 'passed'|'hard_filtered'|'skipped'
    filter_reason   TEXT                   -- reason if hard_filtered
);

-- Pending jobs awaiting student decision (Apply/Skip)
-- Expires after 48 hours
CREATE TABLE IF NOT EXISTS pending_jobs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    company         TEXT NOT NULL,
    role            TEXT NOT NULL,
    platform        TEXT NOT NULL,
    jd_url          TEXT,
    ctc_range       TEXT,
    deadline        DATE,
    location        TEXT,
    jd_text         TEXT,               -- full JD text for cover letter
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
    expires_at      DATETIME            -- created_at + 48h
);
```

---

## 20. File System Layout

All PlacementClaw files live inside the OpenClaw workspace. The repo should be cloned into `~/.openclaw/workspace/` or symlinked there.

```
~/.openclaw/
├── openclaw.json               ← Gateway configuration (NOT in git)
├── cron/
│   ├── jobs.json               ← Registered cron jobs (created by openclaw cron add)
│   └── jobs-state.json         ← Cron runtime state (gitignore this)
├── agents/
│   └── <agentId>/sessions/     ← OpenClaw session transcripts (NOT in git)
│
└── workspace/                  ← PlacementClaw lives here
    ├── SOUL.md                 ← Git: yes
    ├── AGENTS.md               ← Git: yes
    ├── HEARTBEAT.md            ← Git: yes
    ├── USER.md                 ← Git: template only (has personal data)
    ├── config.json             ← Git: NO (has bot token)
    ├── placements.db           ← Git: NO (runtime data)
    ├── gmail-token.json        ← Git: NO (OAuth secret)
    │
    ├── intel/                  ← Git: optional (useful to keep dossiers)
    │   └── {company_slug}.md
    │
    ├── drafts/                 ← Git: NO (generated files)
    │   ├── {company}_{role}.md
    │   └── {company}_{role}.pdf
    │
    ├── logs/                   ← Git: NO (runtime logs)
    │   └── placementclaw.jsonl
    │
    └── skills/
        ├── job_monitor.py      ← Git: yes
        ├── intel_builder.py    ← Git: yes
        ├── app_drafter.py      ← Git: yes
        ├── gmail_watcher.py    ← Git: yes
        ├── ghost_detector.py   ← Git: yes
        ├── weekly_digest.py    ← Git: yes
        ├── handle_callback.py  ← Git: yes
        ├── shared/
        │   ├── __init__.py
        │   ├── config.py
        │   ├── db.py
        │   ├── telegram.py
        │   ├── ollama.py
        │   ├── logger.py
        │   └── retry.py
        └── scripts/
            ├── init_db.py      ← Git: yes
            ├── setup_cron.py   ← Git: yes
            └── refresh_gmail.py ← Git: yes

.gitignore (in workspace root):
config.json
placements.db
gmail-token.json
logs/
drafts/
intel/
*.pyc
__pycache__/
```

---

## 21. Error Handling Contract

### Every skill must follow this pattern

```python
def main():
    logger = get_logger(__name__)
    try:
        # ... skill logic ...
        logger.info({"msg": "SKILL_COMPLETE", "skill": "job_monitor"})
        sys.exit(0)
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception as e:
        logger.critical({"msg": "SKILL_CRASH", "skill": "job_monitor", "error": str(e)})
        # Attempt to notify via Telegram if config is loadable
        try:
            config = load_config()
            send_message(f"⚠️ PlacementClaw skill crashed: job_monitor\nError: {str(e)[:200]}", config)
        except Exception:
            pass  # If Telegram send also fails, just log and exit
        sys.exit(1)
```

### Ollama fallback policy

If Ollama is unreachable:
- `intel_builder.py`: store raw scraped text in dossier with a "Synthesis pending" header. Do not crash.
- `app_drafter.py`: send a template cover letter with placeholder text and a note: "⚠️ Local LLM unavailable. Cover letter uses template — edit before sending."
- `weekly_digest.py`: generate digest with numbers only, no LLM commentary line.
- `ghost_detector.py`: use template follow-up message instead of LLM-generated one.
- `gmail_watcher.py`: classify all emails as "irrelevant" (conservative fallback). Log the failure.

### Scraper failure policy

If one intel source fails (GFG, Ambitionbox, or Reddit):
- Log the failure with the source name and error
- Continue with remaining sources
- A partial dossier (1 or 2 sources) is better than no dossier
- Never block Telegram alerts waiting for a complete dossier

---

## 22. Rate Limiting and Anti-Ban Strategy

### Internshala and Unstop scraping

```python
# Between page requests: random delay
import random, time
time.sleep(random.uniform(2.0, 4.0))

# User-Agent rotation (keep this list small and realistic)
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/123.0 Safari/537.36",
]

# On HTTP 429 or 403: back off and log
# Do NOT retry immediately — wait 5 minutes then try once more
# If second attempt also fails: log RATE_LIMITED, skip this platform this run
```

### Ambitionbox Playwright fallback

Use Playwright only when `requests` returns a page with no salary data. Do not use Playwright by default — it is slower and more detectable.

```python
def scrape_ambitionbox_playwright(url: str) -> str:
    """Use only when requests returns empty salary section."""
    # Headless chromium, no GPU, random viewport
    # Wait for salary element with 15 second timeout
    # Take screenshot if element not found (for debugging)
```

---

## 23. Setup and Onboarding Sequence

This is the exact order a new user follows to get PlacementClaw running.

### Prerequisites

- OpenClaw installed: `openclaw --version` → `2026.5.6`
- Ollama installed and running: `ollama serve`
- Qwen model pulled: `ollama pull qwen3.5:9b`
- Python 3.11+: `python --version`
- pip packages installed (see requirements.txt)

### Step 1: Clone the repo into the workspace

```bash
# Option A: clone directly into workspace
git clone https://github.com/yourteam/placementclaw ~/.openclaw/workspace

# Option B: clone anywhere and symlink skills
git clone https://github.com/yourteam/placementclaw ~/placementclaw
```

### Step 2: Edit openclaw.json

```bash
# Add your bot token and Telegram user ID
# Edit ~/.openclaw/openclaw.json
# See Section 4 of this document for the full config template
openclaw doctor
# Should show 0 errors
```

### Step 3: Fill in USER.md

```bash
nano ~/.openclaw/workspace/USER.md
# Fill in your name, skills, target roles, filters
```

### Step 4: Create config.json

```bash
cp ~/.openclaw/workspace/config.json.example ~/.openclaw/workspace/config.json
nano ~/.openclaw/workspace/config.json
# Fill in telegram_bot_token, telegram_chat_id, reddit credentials
```

### Step 5: Install Python dependencies

```bash
cd ~/.openclaw/workspace
pip install -r requirements.txt
```

requirements.txt:
```
requests==2.32.3
beautifulsoup4==4.12.3
playwright==1.44.0
praw==7.7.1
fpdf2==2.7.9
google-auth==2.29.0
google-api-python-client==2.131.0
python-dateutil==2.9.0
pytest==8.2.0
```

After installing playwright: `playwright install chromium`

### Step 6: Initialize SQLite

```bash
python ~/.openclaw/workspace/skills/scripts/init_db.py
# Creates ~/.openclaw/workspace/placements.db with schema
```

### Step 7: Register cron jobs with OpenClaw

```bash
python ~/.openclaw/workspace/skills/scripts/setup_cron.py
# Runs openclaw cron add for all 4 scheduled jobs
openclaw cron list
# Should show 4 placementclaw jobs
```

### Step 8: Start OpenClaw Gateway

```bash
openclaw gateway
# Gateway starts. Telegram connection established.
```

### Step 9: Pair your Telegram account

```bash
# In your terminal (first time only):
openclaw pairing list telegram
openclaw pairing approve telegram <CODE>
```

### Step 10: Verify everything works

In Telegram, send your bot: `/status`

Expected response:
```
⚙️ PlacementClaw Status
Cron jobs: 4 registered
Last job monitor: not yet run
Last gmail watcher: not yet run
Ollama: ✅ reachable
Database: ✅ exists
```

To trigger an immediate test run:
```
# In Telegram: 
/runjobs
```

To watch what's happening in real time:
```bash
openclaw logs --follow
```

---

## 24. Milestones and Build Order

The coding agent should build in this exact order. Each milestone is a working, testable increment.

### Milestone 1 — Gateway + Workspace files (no Python yet)

Create and verify:
- `openclaw.json` with Telegram and Ollama config
- `SOUL.md`, `AGENTS.md`, `HEARTBEAT.md`, `USER.md`
- Start gateway, send a Telegram message, confirm the agent responds
- Send `/verbose on` in Telegram — confirm you can see reasoning

**Done when:** You can chat with the agent in Telegram and it reads your USER.md when you ask "what roles am I targeting?"

### Milestone 2 — Shared utilities

Build in order:
1. `shared/logger.py`
2. `shared/config.py` (load_config + load_profile)
3. `shared/db.py`
4. `shared/telegram.py` (send_message only — no receiving)
5. `shared/ollama.py`
6. `shared/retry.py`
7. `scripts/init_db.py`

**Done when:** `python scripts/init_db.py` creates `placements.db` without errors.

### Milestone 3 — Job Monitor

Build `job_monitor.py`. Test by running manually:
```bash
python ~/.openclaw/workspace/skills/job_monitor.py
```
Confirm: Telegram receives Message 1 for at least one job. SQLite has a row in `jobs_seen`.

### Milestone 4 — Callback Handler

Build `handle_callback.py`. Test by tapping Apply ✓ on a Telegram message. Confirm SQLite has a row in `applications`.

### Milestone 5 — App Drafter

Build `app_drafter.py`. Confirm that tapping Apply ✓ triggers a PDF attachment in Telegram within 3 minutes.

### Milestone 6 — Intel Builder

Build `intel_builder.py`. Run manually with a company name. Confirm a dossier `.md` file appears in `workspace/intel/`.

### Milestone 7 — Register Cron Jobs

Build `scripts/setup_cron.py`. Run it. Verify with `openclaw cron list`.

### Milestone 8 — Gmail Watcher

Build `gmail_watcher.py`. Run OAuth setup. Confirm it can poll Gmail and classify a test email.

### Milestone 9 — Ghost Detector

Build `ghost_detector.py`. Seed DB with a 15-day-old application. Run the script. Confirm Telegram receives a ghost alert.

### Milestone 10 — Weekly Digest

Build `weekly_digest.py`. Seed DB with known data. Run the script. Confirm figures match seeded data exactly.

### Milestone 11 — Heartbeat Verification

Verify HEARTBEAT.md tasks actually trigger. Disable Ollama temporarily. Confirm heartbeat sends an alert to Telegram within 30 minutes.

---

*PlacementClaw v2.0 — Built for the OpenClaw Hackathon — Clash of the Claws*  
*All data stays on your machine. OpenClaw version: 2026.5.6*
