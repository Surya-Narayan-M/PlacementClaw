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
