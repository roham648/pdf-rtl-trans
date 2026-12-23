# pdf_trans
Translate English PDFs into Persian while preserving visual layout using local LLM endpoints (OpenAI-compatible / LM Studio), OCR fallback, page-level checkpoints, and a native Pango/Cairo RTL renderer.

## Features
- **Layout-preserving raster translation:** Renders pages to RGB images, detects text via PyMuPDF (with `EasyOCR` fallback for scanned/image-heavy pages), masks original boxes, and renders shaped Persian text.
- **Native RTL shaping:** Uses C (`Cairo` + `Pango` + `Fontconfig`) exposed through a thread-safe `ctypes` wrapper (`rtl_wrapper.py`).
- **Smart filtering & caching:** Skips code-like tokens and noise, rejects leaked prompts or malformed outputs, normalizes Persian characters, and persists valid translations in JSON.
- **Crash-safe checkpoints:** Saves pages atomically as JPEG alongside `manifest.json` so interrupted runs can resume or retry failed pages.

## Project Structure
```text
pdf_trans/
├── native/
│   └── rtl.c
├── rtl_wrapper.py
├── config.py
├── translator.py
├── extractor.py
├── renderer.py
├── checkpoint.py
├── main.py
├── Makefile
└── .gitignore
```

## Useful Flags

- --dpi <int>: Page rasterization resolution (default: 240).
- --workers <int>: Translation worker threads (default: 4).
- --no-resume: Ignore existing page checkpoints and start from page 1.
- --retry-failed: Reprocess pages recorded as failed in manifest.json.

## Environment Variables

- LM_STUDIO_URL (default: http://localhost:1234/v1/chat/completions)
- LM_STUDIO_MODEL (default: translategemma-4b-it)

## Setup & Build

1.Create and activate a virtual environment, then install Python dependencies:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install pymupdf pillow numpy requests easyocr
```
2.Build the native RTL library:
```bash
make
```

## Requirements
 System / Native (for building rtl.so)
- gcc (or compatible C compiler)
- pkg-config
- cairo, pango, pangocairo, fontconfig development libraries
- A Persian TrueType font such as Vazirmatn
 Python
- pymupdf
- pillow
- numpy
- requests

## Author
Created and maintained by **Roham Heydari**.

## License
This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.
