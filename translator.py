from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter

import config

# ---------------------------------------------------------------------------
# Font & HTTP Sessions
# ---------------------------------------------------------------------------

def resolve_font() -> str:
    for candidate in config.FONT_CANDIDATES:
        path = Path(candidate).expanduser()
        if path.is_file():
            return str(path.resolve())
    raise FileNotFoundError(
        "No Persian font found. Install Vazirmatn or Noto Naskh Arabic, "
        "or place Vazirmatn-Regular.ttf beside main.py."
    )


def get_session() -> requests.Session:
    session = getattr(config.session_local, "session", None)
    if session is None:
        session = requests.Session()
        adapter = HTTPAdapter(pool_connections=4, pool_maxsize=8, max_retries=0)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        session.headers.update({
            "Content-Type": "application/json",
            "Connection": "close",
        })
        config.session_local.session = session
        with config.sessions_lock:
            config.sessions.append(session)
    return session


def close_sessions() -> None:
    with config.sessions_lock:
        active = list(config.sessions)
        config.sessions.clear()
    for session in active:
        try:
            session.close()
        except OSError as exc:
            print(f"Warning: failed to close session: {exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Filtering, Cleaning & Cache
# ---------------------------------------------------------------------------

def is_bad_translation(value: str) -> bool:
    if not isinstance(value, str) or not value.strip():
        return True

    lowered = value.lower()
    if any(marker.lower() in lowered for marker in config.BAD_OUTPUT_MARKERS):
        return True
    if any(pat in lowered for pat in config.PROMPT_LEAK_PATTERNS):
        return True
    if any(0xFB50 <= ord(char) <= 0xFEFF for char in value):
        return True

    return not bool(config.PERSIAN_CHAR_RE.search(value))


def is_code_like(text: str) -> bool:
    cleaned = text.strip()
    if not cleaned:
        return False
    compact = re.sub(r"\s+", "", cleaned)
    has_lower = any(ch.islower() for ch in cleaned)
    has_digit = any(ch.isdigit() for ch in compact)
    if config.CODE_ONLY_RE.fullmatch(compact) and not has_lower:
        return True
    tokens = cleaned.split()
    return bool(
        len(tokens) <= 3 and not has_lower and has_digit and all(len(t) >= 2 for t in tokens)
    )


def load_cache() -> dict[str, str]:
    if not config.CACHE_FILE.is_file():
        return {}

    try:
        data = json.loads(config.CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Warning: could not read translation cache: {exc}")
        return {}

    if not isinstance(data, dict):
        return {}

    cleaned: dict[str, str] = {}
    dropped = 0
    for key, value in data.items():
        if isinstance(key, str) and isinstance(value, str) and not is_bad_translation(value):
            cleaned[key] = value
        else:
            dropped += 1

    if dropped:
        print(f"Cache: ignored {dropped} invalid entries")
    return cleaned


def save_cache(force: bool = False) -> None:
    with config.cache_lock:
        if not config.cache_dirty and not force:
            return
        payload = json.dumps(dict(config.cache), ensure_ascii=False, indent=2)

        config.CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        temp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=config.CACHE_FILE.parent,
                prefix=config.CACHE_FILE.name + ".",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temp_name = handle.name
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, config.CACHE_FILE)
            config.cache_dirty = False
        except OSError as exc:
            print(f"Warning: cache save failed: {exc}")
            if temp_name:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass


def clean_persian(raw: str) -> str:
    if not isinstance(raw, str):
        return ""

    text = raw.replace("\ufeff", "").strip()
    text = re.sub(r"```(?:[a-zA-Z0-9_-]+)?\s*|```", "", text)
    text = re.sub(r"(?im)^\s*(?:assistant|translation|persian translation)\s*:\s*", "", text)
    text = text.strip().strip('"\'`“”‘’')
    text = unicodedata.normalize("NFC", text)

    lowered = text.lower()
    if "translate the following" in lowered or "english (en) to persian" in lowered:
        prompt_leak_re = re.compile(
            r"(?is)^.*?(?:persian\s*:|translation\s*:|into persian\s*:)\s*"
        )
        text = prompt_leak_re.sub("", text).strip()

    text = config.MULTI_SPACE_RE.sub(" ", text)
    text = re.sub(r"\s*\n+\s*", " ", text)
    return text.strip()


def normalize_persian(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = text.replace(",", "،").replace("?", "؟").replace(";", "؛")
    text = re.sub(r"\s+([،؛؟.!:٪])", r"\1", text)
    text = re.sub(r"([،؛؟.!:٪])(?=\S)", r"\1 ", text)
    text = config.MULTI_SPACE_RE.sub(" ", text)
    return text.strip()


# ---------------------------------------------------------------------------
# LLM Client & Translation
# ---------------------------------------------------------------------------

def call_llm(source_text: str, retries: int = config.REQUEST_RETRIES) -> str:
    prompt = config.TRANSLATE_PROMPT_TEMPLATE.format(text=source_text.strip())
    payload = {
        "model": config.MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": config.MAX_TOKENS,
        "stream": False,
    }

    session = get_session()
    last_error: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            with config.llm_semaphore:
                response = session.post(
                    config.LM_STUDIO_URL,
                    json=payload,
                    timeout=config.REQUEST_TIMEOUT,
                )
            response.raise_for_status()
            body = response.json()
            choices = body.get("choices") or []
            if not choices:
                raise ValueError("LLM response has no choices")
            content = choices[0].get("message", {}).get("content", "")

            if isinstance(content, list):
                content = "".join(
                    part.get("text", "")
                    for part in content
                    if isinstance(part, dict)
                )
            if not isinstance(content, str):
                raise TypeError("LLM response content is not a string")
            return content.strip()

        except requests.RequestException as exc:
            last_error = exc
            print(f"\nLLM request failed ({attempt}/{retries}): {exc}")
            if attempt < retries:
                time.sleep(min(2.0 * attempt, 6.0))

    if last_error:
        print(f"\nTranslation request exhausted retries: {last_error}")
    return ""


def translate_text(source_text: str) -> str:
    key = source_text.strip()
    if not key or config.NOISE_ONLY_RE.fullmatch(key):
        return ""
    if is_code_like(key):
        return key
    letters = re.findall(r"[A-Za-z]", key)
    if len(letters) < 2:
        return key

    with config.cache_lock:
        cached = config.cache.get(key)
    if cached and not is_bad_translation(cached):
        return cached

    raw = call_llm(key)
    translated = clean_persian(raw)

    if is_bad_translation(translated):
        print(f"\nInvalid translation; retrying: {key[:90]}")
        raw = call_llm(key, retries=2)
        translated = clean_persian(raw)

    if is_bad_translation(translated):
        print(f"\nTranslation rejected: {key[:90]}")
        return ""

    translated = normalize_persian(translated)
    if is_bad_translation(translated):
        return ""

    with config.cache_lock:
        config.cache[key] = translated
        config.cache_dirty = True

    return translated

