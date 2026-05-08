#!/usr/bin/env python3
"""
PlacementClaw — Intel Builder
Triggered by: handle_callback.py after Apply tap, or manual run
Reads: config.json, SOUL.md
Writes: intel/{company_slug}.md
Exits: 0 on success, 1 on failure
"""

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

WORKSPACE = Path(os.environ.get("OPENCLAW_WORKSPACE", Path.home() / ".openclaw" / "workspace"))
sys.path.insert(0, str(WORKSPACE / "skills"))

from shared.config import load_config, load_soul
from shared.logger import SkillLogger
from shared.ollama import call_ollama, OllamaUnavailableError
from shared.retry import with_retry

LOG = None
ARGS = None

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/123.0 Safari/537.36",
]


def parse_args():
    """Parse CLI args. Returns argparse.Namespace; never raises."""
    parser = argparse.ArgumentParser(description="PlacementClaw — Intel Builder")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all logic but skip file writes. Prints what would happen instead.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print extra detail: HTTP URLs, raw responses, Ollama prompts.",
    )
    parser.add_argument("company", help="Company name to build dossier for")
    return parser.parse_args()


def _slugify(value: str) -> str:
    """Convert a string into a URL-friendly slug. Returns string; never raises."""
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _headers() -> dict:
    """Return randomized HTTP headers. Returns dict; never raises."""
    return {"User-Agent": USER_AGENTS[0]}


def _fetch_text(url: str, timeout: int) -> str:
    """
    Fetch a URL and return extracted text.
    Returns text; returns "" on HTTP errors.
    """
    LOG.verbose_info("HTTP", f"GET {url}", url=url)
    try:
        response = requests.get(url, headers=_headers(), timeout=timeout)
    except requests.RequestException as exc:
        LOG.warn("HTTP", f"Request failed: {exc}", url=url)
        return ""

    LOG.verbose_info(
        "HTTP",
        f"Response {response.status_code} ({len(response.content)} bytes)",
        status=response.status_code,
        bytes=len(response.content),
    )

    if response.status_code >= 400:
        LOG.warn("HTTP", f"HTTP {response.status_code}", url=url)
        return ""

    soup = BeautifulSoup(response.text, "html.parser")
    return soup.get_text(separator=" ", strip=True)


@with_retry(max_attempts=2, wait_seconds=10)
def scrape_gfg(company: str, config: dict) -> str:
    """
    Scrape GeeksforGeeks interview experiences.
    Returns raw text; returns "" on failure.
    """
    slug = _slugify(company)
    url = f"https://www.geeksforgeeks.org/{slug}-interview-experiences/"
    timeout = int(config.get("intel_source_timeout_seconds", 90))
    LOG.info("SCRAPE", f"GFG -> {company}")
    return _fetch_text(url, timeout)


@with_retry(max_attempts=2, wait_seconds=10)
def scrape_ambitionbox(company: str, config: dict) -> str:
    """
    Scrape Ambitionbox overview page.
    Returns raw text; returns "" on failure.
    """
    slug = _slugify(company)
    url = f"https://www.ambitionbox.com/overview/{slug}-overview"
    timeout = int(config.get("intel_source_timeout_seconds", 90))
    LOG.info("SCRAPE", f"Ambitionbox -> {company}")
    text = _fetch_text(url, timeout)

    if "salary" in text.lower() or "salaries" in text.lower():
        return text

    LOG.warn("SCRAPE", "Salary section empty, trying Playwright fallback")
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        LOG.warn("SCRAPE", f"Playwright unavailable: {exc}")
        return text

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.goto(url, timeout=15000)
            page.wait_for_timeout(3000)
            content = page.content()
            browser.close()
            soup = BeautifulSoup(content, "html.parser")
            return soup.get_text(separator=" ", strip=True)
    except Exception as exc:
        LOG.warn("SCRAPE", f"Playwright failed: {exc}")
        return text


@with_retry(max_attempts=2, wait_seconds=10)
def scrape_reddit(company: str, config: dict) -> str:
    """
    Scrape Reddit using PRAW.
    Returns raw text; returns "" on failure.
    """
    try:
        import praw
    except Exception as exc:
        LOG.warn("SCRAPE", f"PRAW unavailable: {exc}")
        return ""

    client_id = config.get("reddit_client_id")
    client_secret = config.get("reddit_client_secret")
    user_agent = config.get("reddit_user_agent", "PlacementClaw/2.0")

    if (
        not client_id
        or not client_secret
        or "YOUR_REDDIT_CLIENT_ID" in client_id
        or "YOUR_REDDIT_CLIENT_SECRET" in client_secret
    ):
        LOG.warn("SCRAPE", "Reddit credentials missing or placeholder; skipping Reddit")
        return ""

    LOG.info("SCRAPE", f"Reddit -> {company}")
    reddit = praw.Reddit(
        client_id=client_id,
        client_secret=client_secret,
        user_agent=user_agent,
    )

    query = f"{company} interview"
    texts = []
    for subreddit in ["cscareerquestions", "developersIndia"]:
        try:
            for post in reddit.subreddit(subreddit).search(query, limit=5):
                title = post.title or ""
                body = post.selftext or ""
                texts.append(f"{title}\n{body}")
        except Exception as exc:
            LOG.warn("SCRAPE", f"Reddit search failed: {exc}")

    return "\n\n".join(texts)


def call_ollama_for_synthesis(raw_text: str, company: str, config: dict) -> str:
    """
    Call Ollama to synthesize the dossier.
    Returns Markdown string; returns raw text with header on failure.
    """
    if not raw_text.strip():
        return f"# {company}\n\nNo source data found."

    prompt = (
        f"Synthesize a concise company intel dossier for {company}. "
        "Use short sections: Interview Patterns, Compensation, Culture, Tips. "
        "Base only on the provided raw notes.\n\n"
        f"RAW NOTES:\n{raw_text}"
    )

    LOG.info("OLLAMA", f"Calling {config.get('ollama_model')} — prompt: {len(prompt)} chars")
    try:
        response = call_ollama(prompt, load_soul(), config)
        if response:
            return response
    except OllamaUnavailableError as exc:
        LOG.warn("OLLAMA", f"Ollama unavailable: {exc}")

    return f"# {company}\n\nSynthesis pending.\n\n{raw_text}"


def append_to_dossier(company: str, synthesized: str, workspace: Path, dry_run: bool) -> Path:
    """
    Append synthesized text to the company dossier.
    Returns Path; does not overwrite existing content.
    """
    intel_dir = workspace / "intel"
    intel_dir.mkdir(parents=True, exist_ok=True)
    slug = _slugify(company)
    dossier_path = intel_dir / f"{slug}.md"

    if dry_run:
        LOG.dry_run("write dossier", str(dossier_path))
        return dossier_path

    if dossier_path.exists():
        stamp = datetime.utcnow().strftime("%Y-%m-%d")
        with open(dossier_path, "a", encoding="utf-8") as handle:
            handle.write("\n\n---\n\n")
            handle.write(f"## Update {stamp}\n\n")
            handle.write(synthesized.strip() + "\n")
    else:
        dossier_path.write_text(synthesized.strip() + "\n", encoding="utf-8")

    return dossier_path


def main() -> None:
    """Main entry point. Returns None; exits with code 0 on success, 1 on failure."""
    global LOG
    global ARGS

    ARGS = parse_args()
    LOG = SkillLogger("intel_builder", verbose=ARGS.verbose)

    LOG.section("PlacementClaw -- Intel Builder")
    LOG.info("START", f"company={ARGS.company}, dry_run={ARGS.dry_run}, verbose={ARGS.verbose}")

    try:
        config = load_config()
        company = ARGS.company.strip()

        gfg_text = scrape_gfg(company, config)
        ab_text = scrape_ambitionbox(company, config)
        reddit_text = scrape_reddit(company, config)

        raw_chunks = []
        if gfg_text:
            raw_chunks.append("[GFG]\n" + gfg_text)
        else:
            LOG.warn("SCRAPE", "GFG returned no data")
        if ab_text:
            raw_chunks.append("[Ambitionbox]\n" + ab_text)
        else:
            LOG.warn("SCRAPE", "Ambitionbox returned no data")
        if reddit_text:
            raw_chunks.append("[Reddit]\n" + reddit_text)
        else:
            LOG.warn("SCRAPE", "Reddit returned no data")

        raw_text = "\n\n".join(raw_chunks)
        synthesized = call_ollama_for_synthesis(raw_text, company, config)
        dossier_path = append_to_dossier(company, synthesized, WORKSPACE, ARGS.dry_run)

        LOG.info("DONE", f"Dossier ready: {dossier_path}")
        sys.exit(0)
    except KeyboardInterrupt:
        LOG.info("INTERRUPTED", "Ctrl+C received, exiting cleanly")
        sys.exit(0)
    except Exception as exc:
        LOG.critical("SKILL_CRASH", f"{type(exc).__name__}: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
