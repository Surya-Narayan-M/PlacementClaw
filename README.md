# PlacementClaw

## Problem
Engineering students miss deadlines and waste time across multiple job boards, have no centralized tracking, and forget follow-ups.

## Solution
PlacementClaw is a local-first placement agent built on OpenClaw that automates job discovery, relevance ranking, application tracking, follow-ups, and weekly analytics, all via Telegram.

## Setup
1. Install OpenClaw (Node.js gateway) and verify:
   - `openclaw --version`
2. Create the OpenClaw workspace:
   - `openclaw setup`
3. Copy this repository into the OpenClaw workspace:
   - `C:\Users\<you>\.openclaw\workspace\`
4. Configure the OpenClaw gateway in `~/.openclaw/openclaw.json`:
   - Telegram bot token
   - Allowed Telegram user ID
   - Workspace path
5. Create `config.json` in the workspace:
   - Copy from `config.json.example` and fill credentials
6. Initialize the database:
   - `python .\skills\scripts\init_db.py`
7. Register cron jobs:
   - `python .\skills\scripts\setup_cron.py`
8. Start the gateway:
   - `openclaw gateway`

## Instructions
- Telegram commands:
  - `/status` - Quick weekly digest summary
  - `/applied` - Last 10 applications
  - `/intel {company}` - Company dossier summary
  - `/health` - Cron and system status
  - `/runjobs` - Trigger job monitor now

- Inline buttons:
  - Apply / Skip on job alerts

## Usage
1. Start OpenClaw gateway.
2. Use `/runjobs` to fetch and rank jobs.
3. Tap Apply/Skip on alerts.
4. Use `/status` for digest metrics and `/health` for system checks.

## Demo Video
- Link: [ADD_DEMO_VIDEO_LINK]

## Project Resources
- PPT: [ADD_PPT_LINK_OR_PATH]
- Public Repo: [ADD_PUBLIC_REPO_URL]
- Team Name: [COLLEGE_TEAMNAME]

## AI Disclosure
See [AI_DISCLOSURE.md](AI_DISCLOSURE.md).
