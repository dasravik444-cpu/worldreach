"""The two models the team uses. Claude is not called here: it only builds and checks this code.

    local()   Ollama on the laptop's graphics card (default qwen3:4b): the researcher, the qualifier and the checker.
              Free, nothing leaves the laptop.
    gemini()  Google's Gemini Flash API: the writer only (a few short calls per business, fractions of a cent).

Settings (environment; ~/.config/robots/env on the laptop):
    LOCAL_AI_URL         Ollama, e.g. http://127.0.0.1:11434
    TEAM_LOCAL_MODEL     default qwen3:4b
    TEAM_WRITER_MODEL    default gemini-flash-latest
    GEMINI_API_KEY       the key itself, or
    TEAM_GEMINI_ENV_FILE a file that holds GEMINI_API_KEY=... (the key is read from it, never printed or logged)
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
USAGE = {"local_calls": 0, "local_seconds": 0.0, "gemini_calls": 0, "gemini_in_tokens": 0, "gemini_out_tokens": 0}


class ModelError(RuntimeError):
    pass


def local_model() -> str:
    return os.environ.get("TEAM_LOCAL_MODEL", "").strip() or "qwen3:4b"


def writer_model() -> str:
    return os.environ.get("TEAM_WRITER_MODEL", "").strip() or "gemini-flash-latest"


def _json_from(text: str) -> dict:
    text = _THINK.sub("", text or "").strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ModelError(f"no JSON in the answer: {text[:120]!r}")
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as exc:
        raise ModelError(f"bad JSON: {exc}") from exc


def local(system: str, prompt: str, *, timeout: float = 120) -> dict:
    """One answer from the laptop's model, as a JSON object."""
    url = (os.environ.get("LOCAL_AI_URL", "").strip() or "http://127.0.0.1:11434").rstrip("/") + "/api/chat"
    payload = {"model": local_model(), "stream": False, "think": False, "format": "json",
               "options": {"temperature": 0, "num_ctx": 8192},
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    t0 = time.time()
    try:
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.load(r)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise ModelError(f"local model: {exc}") from exc
    finally:
        USAGE["local_calls"] += 1
        USAGE["local_seconds"] += time.time() - t0
    return _json_from((out.get("message") or {}).get("content", ""))


def writer_backend() -> str:
    """TEAM_WRITER=local makes the laptop's model write too (no Gemini); default gemini."""
    return os.environ.get("TEAM_WRITER", "").strip().lower() or "gemini"


def _gemini_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return key
    path = os.environ.get("TEAM_GEMINI_ENV_FILE", "").strip()
    if path and os.path.isfile(path):
        for line in open(path, encoding="utf-8"):
            m = re.match(r"\s*(?:export\s+)?GEMINI_API_KEY\s*=\s*['\"]?([^'\"\s#]+)", line)
            if m:
                return m.group(1)
    return ""


def gemini_ready() -> bool:
    return bool(_gemini_key())


def gemini(prompt: str, *, timeout: float = 60) -> dict:
    """One answer from Gemini Flash, as a JSON object (the writer)."""
    key = _gemini_key()
    if not key:
        raise ModelError("no Gemini key (GEMINI_API_KEY or TEAM_GEMINI_ENV_FILE)")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{writer_model()}:generateContent"
    payload = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
               "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json"}}
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    last = None
    for wait in (0, 5, 20):
        time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = json.load(r)
            break
        except urllib.error.HTTPError as exc:          # 429 / 5xx: wait and try again; the key is never in the error
            try:
                reason = json.loads(exc.read().decode("utf-8", "replace"))["error"]["message"][:90]
            except Exception:  # noqa: BLE001
                reason = ""
            last = f"HTTP {exc.code} {reason}".strip()
            if exc.code not in (429, 500, 502, 503, 504) or "free tier is not available" in reason:
                raise ModelError(f"Gemini: {last}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = str(exc)
    else:
        raise ModelError(f"Gemini: {last}")
    USAGE["gemini_calls"] += 1
    meta = out.get("usageMetadata") or {}
    USAGE["gemini_in_tokens"] += int(meta.get("promptTokenCount") or 0)
    USAGE["gemini_out_tokens"] += int(meta.get("candidatesTokenCount") or 0)
    try:
        text = "".join(p.get("text", "") for p in out["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError) as exc:
        raise ModelError("Gemini: empty answer") from exc
    return _json_from(text)
