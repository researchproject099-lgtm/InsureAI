"""Optional LLM (Anthropic Claude). Without ANTHROPIC_API_KEY the personas fall back to deterministic templates."""
import os
import time

import httpx

KEY = os.getenv("ANTHROPIC_API_KEY", "")
MODEL = os.getenv("CORELAY_MODEL", "claude-haiku-5-5")


def enabled():
    return bool(KEY)


def complete(system, prompt, max_tokens=300):
    """Return (text, latency_ms, model, tokens_in, tokens_out), or None when there's no key or the call fails."""
    if not KEY:
        return None
    t0 = time.time()
    try:
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": MODEL, "max_tokens": max_tokens, "system": system,
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=30,
        )
        r.raise_for_status()
        d = r.json()
        text = "".join(b.get("text", "") for b in d.get("content", []))
        u = d.get("usage", {})
        return text.strip(), int((time.time() - t0) * 1000), MODEL, u.get("input_tokens", 0), u.get("output_tokens", 0)
    except Exception as e:  # fail open to deterministic template
        print("LLM call failed:", e)
        return None
