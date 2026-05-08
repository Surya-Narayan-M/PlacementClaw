import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# Force UTF-8 stdout on Windows to avoid charmap encoding errors with emoji
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
LOG_FILE = WORKSPACE / "logs" / "placementclaw.jsonl"


def _now_str() -> str:
    """Return current local time as HH:MM:SS. Returns a string; never raises."""
    return datetime.now().strftime("%H:%M:%S")


def _now_iso() -> str:
    """Return current UTC time as ISO-8601 string. Returns a string; never raises."""
    return datetime.now(timezone.utc).isoformat()


class SkillLogger:
    """
    Two-layer logger: human-readable stdout + structured JSONL file.
    Returns None for all methods; never raises on logging failures.
    """

    def __init__(self, skill_name: str, verbose: bool = False):
        """Create a logger for a given skill name. Returns None; raises on invalid paths."""
        self.skill = skill_name
        self.verbose = verbose
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

    def _stdout(self, level: str, step: str, message: str) -> None:
        """Print a formatted line to stdout. Returns None; never raises."""
        prefix = f"[{_now_str()}] [{self.skill.upper()}] [{step}]"
        try:
            print(f"{prefix} {message}", flush=True)
        except UnicodeEncodeError:
            safe = message.encode("ascii", errors="replace").decode("ascii")
            print(f"{prefix} {safe}", flush=True)

    def _jsonl(self, level: str, msg: str, **extra) -> None:
        """Append a JSONL entry to the log file. Returns None; ignores write errors."""
        entry = {
            "ts": _now_iso(),
            "level": level,
            "skill": self.skill,
            "msg": msg,
        }
        entry.update(extra)
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry) + "\n")
        except Exception:
            pass

    def info(self, step: str, message: str, **extra) -> None:
        """Log an info message. Returns None; never raises."""
        self._stdout("INFO", step, message)
        self._jsonl("INFO", step, **extra)

    def verbose_info(self, step: str, message: str, **extra) -> None:
        """Log extra detail if verbose is set. Returns None; never raises."""
        if self.verbose:
            self._stdout("VERBOSE", step, message)
        self._jsonl("INFO", step, **{"_verbose": True, **extra})

    def warn(self, step: str, message: str, **extra) -> None:
        """Log a warning message. Returns None; never raises."""
        self._stdout("WARN", step, message)
        self._jsonl("WARNING", step, **extra)

    def error(self, step: str, message: str, **extra) -> None:
        """Log an error message. Returns None; never raises."""
        self._stdout("ERROR", step, message)
        self._jsonl("ERROR", step, **extra)

    def critical(self, step: str, message: str, **extra) -> None:
        """Log a critical message. Returns None; never raises."""
        self._stdout("CRITICAL", step, message)
        self._jsonl("CRITICAL", step, **extra)

    def dry_run(self, what: str, detail: str) -> None:
        """Print a dry-run message. Returns None; never raises."""
        try:
            print(f"[{_now_str()}] [{self.skill.upper()}] [DRY RUN] Would {what}:", flush=True)
            print(f"  {detail}", flush=True)
        except UnicodeEncodeError:
            safe_what = what.encode("ascii", errors="replace").decode("ascii")
            safe_detail = detail.encode("ascii", errors="replace").decode("ascii")
            print(f"[{_now_str()}] [{self.skill.upper()}] [DRY RUN] Would {safe_what}:", flush=True)
            print(f"  {safe_detail}", flush=True)

    def section(self, title: str) -> None:
        """Print a visual separator with a title. Returns None; never raises."""
        line = "-" * 60
        print(f"\n{line}", flush=True)
        print(f"[{_now_str()}] [{self.skill.upper()}] -- {title}", flush=True)
        print(f"{line}", flush=True)


def get_logger(skill_name: str, verbose: bool = False) -> SkillLogger:
    """Return a SkillLogger instance. Returns SkillLogger; raises on invalid paths."""
    return SkillLogger(skill_name, verbose=verbose)
