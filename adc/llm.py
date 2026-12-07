"""Optional LLM layer. OFF by default, and never the source of a number.

Phase 1 writes its summary from computed values with fixed templates. This
module exists so a later phase can improve the *wording* without changing the
facts: it receives the numbers as a JSON block and is only allowed to rewrite
sentences. If no key is configured, or the call fails, the app falls back to the
rule-based text and nothing breaks.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

SYSTEM_PROMPT = (
    "You rewrite an executive summary for a business owner in plain Egyptian Arabic. "
    "You may only rephrase the facts given to you. Never add a number, a claim, a "
    "prediction or a recommendation that is not in the input. Keep it short."
)


def enabled() -> bool:
    """The user must opt in with an environment variable, and supply a key."""
    return os.environ.get("ADC_LLM_ENABLED", "0") == "1"


def available() -> bool:
    if not enabled():
        return False
    return bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("ADC_LLM_BASE_URL"))


def enhance(summary_markdown: str, facts: dict) -> str | None:
    """Return rewritten text, or None to keep the rule-based summary.

    Works with any OpenAI-compatible endpoint. No key is shipped, nothing is
    called unless the user turns it on.
    """
    if not available():
        return None
    base_url = os.environ.get("ADC_LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("ADC_LLM_MODEL", "gpt-4o-mini")
    payload = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "FACTS:\n" + json.dumps(facts, ensure_ascii=False, default=str)
                + "\n\nDRAFT:\n" + summary_markdown,
            },
        ],
    }
    request = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {os.environ.get('OPENAI_API_KEY', '')}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.loads(response.read().decode("utf-8"))
        return body["choices"][0]["message"]["content"].strip()
    except (urllib.error.URLError, KeyError, IndexError, json.JSONDecodeError, TimeoutError):
        return None
