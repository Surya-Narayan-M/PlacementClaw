import json
import os
from pathlib import Path

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))


def load_config() -> dict:
    """Load config.json from workspace. Returns dict; raises FileNotFoundError on missing file."""
    config_path = WORKSPACE / "config.json"
    if not config_path.exists():
        raise FileNotFoundError(f"config.json not found at {config_path}")
    with open(config_path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _split_list(value: str) -> list:
    """Split a comma-separated string into a list. Returns list; returns [] on empty input."""
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def _parse_int(value: str) -> int:
    """Parse an integer from a string. Returns int; returns 0 on failure."""
    try:
        return int("".join(ch for ch in value if ch.isdigit()))
    except Exception:
        return 0


def load_profile() -> dict:
    """
    Parse USER.md into a structured dict.
    Returns dict with profile fields; raises FileNotFoundError on missing USER.md.
    """
    profile_path = WORKSPACE / "USER.md"
    if not profile_path.exists():
        raise FileNotFoundError(f"USER.md not found at {profile_path}")

    data = {
        "name": "",
        "email": "",
        "phone": "",
        "linkedin": "",
        "github": "",
        "degree": "",
        "branch": "",
        "college": "",
        "cgpa": "",
        "graduation_year": "",
        "current_year": "",
        "looking_for": "",
        "target_roles": [],
        "not_interested_in": [],
        "strong_skills": [],
        "familiar_skills": [],
        "resume_keywords": [],
        "preferred_locations": [],
        "open_to_locations": [],
        "min_stipend": 0,
        "preferred_stipend": 0,
        "hard_filters": [],
        "soft_filters": [],
        "dream_companies": [],
        "blacklisted_companies": [],
        "digest_day": "",
        "digest_time": "",
        "timezone": "",
    }

    current_list = None

    with open(profile_path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            # Check ### subsections first (before ## or # would match)
            if line.startswith("### "):
                current_list = line[4:].strip()
                continue
            # ## headers reset list context but don't set one
            if line.startswith("## "):
                current_list = None
                continue
            # Skip bare # comments (inline comments in USER.md like "# Each line becomes...")
            if line.startswith("#"):
                continue
            if line.startswith("- ") and current_list:
                item = line[2:].strip()
                if current_list == "Target Roles":
                    data["target_roles"].append(item)
                elif current_list == "Not Interested In":
                    data["not_interested_in"].append(item)
                elif current_list == "Hard Filters (silent skip — no alert)":
                    data["hard_filters"].append(item)
                elif current_list == "Soft Filters (send alert with ⚠️ flag)":
                    data["soft_filters"].append(item)
                continue

            if ":" in line:
                key, value = [part.strip() for part in line.split(":", 1)]
                if key == "Name":
                    data["name"] = value
                elif key == "Email":
                    data["email"] = value
                elif key == "Phone":
                    data["phone"] = value
                elif key == "LinkedIn":
                    data["linkedin"] = value
                elif key == "GitHub":
                    data["github"] = value
                elif key == "Degree":
                    data["degree"] = value
                elif key == "Branch":
                    data["branch"] = value
                elif key == "College":
                    data["college"] = value
                elif key == "CGPA":
                    data["cgpa"] = value
                elif key == "Graduation Year":
                    data["graduation_year"] = value
                elif key == "Current Year":
                    data["current_year"] = value
                elif key == "Looking For":
                    data["looking_for"] = value
                elif key == "Strong Skills":
                    data["strong_skills"] = _split_list(value)
                elif key == "Familiar Skills":
                    data["familiar_skills"] = _split_list(value)
                elif key == "Resume Keywords":
                    data["resume_keywords"] = _split_list(value)
                elif key == "Preferred Locations":
                    data["preferred_locations"] = _split_list(value)
                elif key == "Open To":
                    data["open_to_locations"] = _split_list(value)
                elif key == "Minimum Stipend":
                    data["min_stipend"] = _parse_int(value)
                elif key == "Preferred Stipend":
                    data["preferred_stipend"] = _parse_int(value)
                elif key == "Dream Companies":
                    data["dream_companies"] = _split_list(value)
                elif key == "Blacklisted Companies":
                    data["blacklisted_companies"] = _split_list(value)
                elif key == "Digest Day":
                    data["digest_day"] = value
                elif key == "Digest Time":
                    data["digest_time"] = value
                elif key == "Timezone":
                    data["timezone"] = value

    return data


def load_soul() -> str:
    """Read SOUL.md text. Returns content string; returns empty string if missing."""
    soul_path = WORKSPACE / "SOUL.md"
    return soul_path.read_text(encoding="utf-8") if soul_path.exists() else ""
