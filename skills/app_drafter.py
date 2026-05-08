#!/usr/bin/env python3
"""
PlacementClaw — App Drafter
Triggered by: handle_callback.py after Apply tap
Reads: config.json, USER.md, pending_jobs (SQLite), intel dossier
Writes: drafts/{company}_{role}.md and .pdf
Sends: Telegram documents for PDF and Markdown
Exits: 0 on success, 1 on failure
"""

import argparse
import os
import re
import sys
from pathlib import Path

from fpdf import FPDF

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
sys.path.insert(0, str(WORKSPACE / "skills"))

from shared.config import load_config, load_profile, load_soul
from shared.db import get_conn
from shared.logger import SkillLogger
from shared.ollama import call_ollama, OllamaUnavailableError
from shared.telegram import send_document, send_message


def parse_args():
    """Parse CLI args. Returns argparse.Namespace; never raises."""
    parser = argparse.ArgumentParser(description="PlacementClaw — App Drafter")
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
    parser.add_argument("job_id", type=int, help="Pending job ID")
    return parser.parse_args()


def _slugify(value: str) -> str:
    """Convert a string into a safe filename slug. Returns string; never raises."""
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def _fetch_pending_job(conn, job_id: int) -> dict | None:
    """Fetch a pending job by ID. Returns dict or None; returns None if missing."""
    row = conn.execute("SELECT * FROM pending_jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(row) if row else None


def extract_skill_tags(jd_text: str, config: dict, log: SkillLogger) -> list[str]:
    """
    Call Ollama to extract skill tags.
    Returns list of strings; returns [] if Ollama fails.
    """
    prompt = "Extract a comma-separated list of technical skills from this JD. Return only the list.\n\n" + jd_text
    log.info("OLLAMA", f"Calling {config.get('ollama_model')} — prompt: {len(prompt)} chars")
    try:
        response = call_ollama(prompt, load_soul(), config)
    except OllamaUnavailableError as exc:
        log.warn("OLLAMA", f"Ollama unavailable: {exc}")
        return []

    if log.verbose:
        print(f"\n--- OLLAMA RESPONSE ---\n{response[:500]}\n---", flush=True)

    tags = [t.strip() for t in response.split(",") if t.strip()]
    return tags


def generate_cover_letter(job: dict, jd_text: str, dossier_text: str, profile: dict, config: dict, log: SkillLogger) -> str:
    """
    Call Ollama to generate a cover letter.
    Returns Markdown string; returns template on Ollama failure.
    """
    prompt = (
        "Write a concise cover letter for the following role.\n"
        f"Company: {job.get('company')}\n"
        f"Role: {job.get('role')}\n\n"
        f"Student Profile: {profile}\n\n"
        f"Job Description: {jd_text}\n\n"
        f"Company Intel: {dossier_text}\n"
    )
    log.info("OLLAMA", f"Calling {config.get('ollama_model')} — prompt: {len(prompt)} chars")
    try:
        response = call_ollama(prompt, load_soul(), config)
        if response:
            return response
    except OllamaUnavailableError as exc:
        log.warn("OLLAMA", f"Ollama unavailable: {exc}")

    return (
        "⚠️ Local LLM unavailable. Cover letter uses template — edit before sending.\n\n"
        "Dear Hiring Manager,\n\n"
        f"I am excited to apply for the {job.get('role')} role at {job.get('company')}. "
        "I bring hands-on experience with backend development and a strong foundation in Python. "
        "I am eager to contribute and grow with your team.\n\n"
        "Sincerely,\n"
        f"{profile.get('name') or 'Your Name'}"
    )


def strip_markdown_artifacts(md_text: str) -> str:
    """
    Remove Markdown artifacts for PDF export.
    Returns plain text; returns input if parsing fails.
    """
    text = md_text.replace("**", "").replace("__", "").replace("```", "")
    text = re.sub(r"^#+\s+", "", text, flags=re.MULTILINE)
    return text


def export_to_pdf(text: str, company: str, role: str, output_path: Path) -> Path:
    """
    Export plain text to PDF using fpdf2.
    Returns output path; raises on file write errors.
    """
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    for line in text.splitlines():
        pdf.multi_cell(0, 8, line)
    pdf.output(str(output_path))
    return output_path


def send_cover_letter(job: dict, pdf_path: Path, md_path: Path, config: dict, log: SkillLogger, dry_run: bool) -> None:
    """
    Send PDF and Markdown via Telegram.
    Returns None; raises requests.HTTPError on send failure.
    """
    caption = f"📄 Cover letter for {job.get('company')} — {job.get('role')}. Edit the .md if needed."
    if dry_run:
        log.dry_run("send Telegram document", str(pdf_path))
        log.dry_run("send Telegram document", str(md_path))
        return

    send_document(pdf_path, caption, config)
    send_document(md_path, caption, config)


def main() -> None:
    """Main entry point. Returns None; exits with code 0 on success, 1 on failure."""
    args = parse_args()
    log = SkillLogger("app_drafter", verbose=args.verbose)

    log.section("PlacementClaw -- App Drafter")
    log.info("START", f"job_id={args.job_id}, dry_run={args.dry_run}, verbose={args.verbose}")

    try:
        config = load_config()
        profile = load_profile()
        conn = get_conn(WORKSPACE)
        job = _fetch_pending_job(conn, args.job_id)
        if not job:
            log.error("NOT_FOUND", f"pending_jobs id={args.job_id} not found")
            sys.exit(0)

        dossier_path = WORKSPACE / "intel" / f"{_slugify(job.get('company', 'company'))}.md"
        dossier_text = dossier_path.read_text(encoding="utf-8") if dossier_path.exists() else ""
        jd_text = job.get("jd_text") or ""

        skill_tags = extract_skill_tags(jd_text, config, log)
        cover_md = generate_cover_letter(job, jd_text, dossier_text, profile, config, log)
        cover_plain = strip_markdown_artifacts(cover_md)

        drafts_dir = WORKSPACE / "drafts"
        drafts_dir.mkdir(parents=True, exist_ok=True)
        filename_base = f"{_slugify(job.get('company', 'company'))}_{_slugify(job.get('role', 'role'))}"
        md_path = drafts_dir / f"{filename_base}.md"
        pdf_path = drafts_dir / f"{filename_base}.pdf"

        if args.dry_run:
            log.dry_run("write markdown", str(md_path))
            log.dry_run("write pdf", str(pdf_path))
        else:
            md_path.write_text(cover_md, encoding="utf-8")
            export_to_pdf(cover_plain, job.get("company"), job.get("role"), pdf_path)

        send_cover_letter(job, pdf_path, md_path, config, log, args.dry_run)

        log.info("DONE", "Cover letter generated and sent")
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
                    f"⚠️ PlacementClaw skill crashed: app_drafter\nError: {str(exc)[:200]}",
                    config,
                )
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
