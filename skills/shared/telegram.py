"""
Send-only Telegram helper.
PlacementClaw skills send messages but NEVER poll Telegram.
If you add getUpdates() anywhere in this file, you will get a 409 Conflict.
"""

import json
import requests


def send_message(text: str, config: dict, reply_markup: dict = None) -> dict:
    """
    Send a Telegram text message.
    Returns response dict; raises requests.HTTPError on non-200 status.
    """
    token = config.get("telegram_bot_token")
    chat_id = config.get("telegram_chat_id")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "Markdown",
    }
    if reply_markup:
        payload["reply_markup"] = json.dumps(reply_markup)
    response = requests.post(url, data=payload, timeout=30)
    response.raise_for_status()
    return response.json()


def send_document(file_path, caption: str, config: dict) -> dict:
    """
    Send a Telegram document attachment.
    Returns response dict; raises requests.HTTPError on non-200 status.
    """
    token = config.get("telegram_bot_token")
    chat_id = config.get("telegram_chat_id")
    url = f"https://api.telegram.org/bot{token}/sendDocument"
    with open(file_path, "rb") as handle:
        files = {"document": handle}
        data = {
            "chat_id": chat_id,
            "caption": caption,
            "parse_mode": "Markdown",
        }
        response = requests.post(url, data=data, files=files, timeout=60)
    response.raise_for_status()
    return response.json()
