from __future__ import annotations

import os
import re
import resource
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import easyocr
import requests

if TYPE_CHECKING:
    from rtl_wrapper import Rtl

LM_STUDIO_URL = os.getenv(
    "LM_STUDIO_URL", "http://localhost:1234/v1/chat/completions"
)
MODEL = os.getenv("LM_STUDIO_MODEL", "translategemma-4b-it")

DPI = 240
MIN_FONT = 6
MAX_FONT = 48
JPEG_QUALITY = 92
OCR_BATCH = 8
WORKERS = 4
OCR_GPU = True
MAX_TOKENS = 1024
REQUEST_TIMEOUT = 180
REQUEST_RETRIES = 3

CODE_ONLY_RE = re.compile(r"^[A-Z0-9\-_./]{5,}$")
NOISE_ONLY_RE = re.compile(r"^[\W_]+$")
ENGLISH_WORD_RE = re.compile(r"[A-Za-z]+(?:['’\-][A-Za-z]+)*")
PERSIAN_CHAR_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
MULTI_SPACE_RE = re.compile(r"[ \t\f\v]{2,}")

CACHE_FILE = Path("translation_cache_fa_v3.json")
PROJECT_ROOT = Path(__file__).resolve().parent
FONT_DIR = PROJECT_ROOT / "font"
FONTS = sorted(p for p in FONT_DIR.glob("*") if p.suffix.lower() in {".ttf", ".otf", ".ttc"})
DEFAULT_FONT = FONTS[0] if FONTS else None
VERSION_FILE = PROJECT_ROOT / "VERSION"
__version__ = VERSION_FILE.read_text(encoding="utf-8").strip() if VERSION_FILE.is_file() else "1.0.0"

TRANSLATE_PROMPT_TEMPLATE = (
    "Translate the following English text into natural Persian. "
    "Output ONLY the Persian translation, no explanations.\n\n"
    "{text}"
)

BAD_OUTPUT_MARKERS = (
    "you are a professional english",
    "please translate the following",
    "produce only the persian translation",
    "your goal is to accurately convey",
    "use these consistent",
    "garment ->",
    "english (en) to persian (fa)",
    "cultural sensitivities",
    "without any additional explanations",
    "متخصص ترجمه",
    "دستورالعمل ترجمه",
)

PROMPT_LEAK_PATTERNS = (
    "you are a professional",
    "english (en) to persian",
    "translate the following",
    "produce only the persian",
    "without any additional explanations",
    "cultural sensitivities",
    "system prompt",
    "as an ai",
    "دستورالعمل",
    "متخصص ترجمه",
    "ترجمه زیر را",
)

# Runtime state
rtl_renderer: Rtl | None = None
ocr_reader: easyocr.Reader | None = None
ocr_reader_lock = threading.Lock()
cache: dict[str, str] = {}
cache_dirty = False
cache_lock = threading.RLock()
session_local = threading.local()
sessions: list[requests.Session] = []
sessions_lock = threading.Lock()
llm_semaphore = threading.BoundedSemaphore(2)

def bump_nofile_limit() -> None:
    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        target = min(hard, max(soft, 65536))
        if target > soft:
            resource.setrlimit(resource.RLIMIT_NOFILE, (target, hard))
    except OSError as exc:
        print(f"Warning: could not raise RLIMIT_NOFILE: {exc}", file=sys.stderr)
