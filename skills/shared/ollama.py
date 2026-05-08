"""
Direct Ollama API calls from Python skill scripts.
Used for: dossier synthesis, cover letter generation, email classification, digest commentary.
"""

import requests


class OllamaUnavailableError(Exception):
    """Raised when Ollama HTTP endpoint is unreachable."""


def call_ollama(prompt: str, system_prompt: str, config: dict) -> str:
    """
    Call the Ollama generate API.
    Returns response text; raises OllamaUnavailableError on connection failure.
    """
    base_url = config.get("ollama_url", "http://localhost:11434").rstrip("/")
    url = f"{base_url}/api/generate"
    payload = {
        "model": config.get("ollama_model", "qwen3.5:9b"),
        "prompt": prompt,
        "system": system_prompt,
        "stream": False,
    }
    try:
        response = requests.post(url, json=payload, timeout=120)
    except requests.RequestException as exc:
        raise OllamaUnavailableError(str(exc)) from exc

    response.raise_for_status()
    try:
        data = response.json()
    except ValueError:
        return ""
    return data.get("response", "") or ""
