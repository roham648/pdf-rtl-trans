# PDF Translator RTL

<p align="center">
  <strong>Translate English PDFs into Persian while preserving their original visual layout.</strong>
  <br>
  Native RTL text rendering powered by Pango, Cairo, and local LLMs.
</p>

<p align="center">
  <a href="https://github.com/roham648/pdf-translator-rtl/stargazers"><img src="https://img.shields.io/github/stars/roham648/pdf-translator-rtl?style=for-the-badge" alt="GitHub Stars"></a>
  <a href="https://github.com/roham648/pdf-translator-rtl/blob/main/LICENSE"><img src="https://img.shields.io/github/license/roham648/pdf-translator-rtl?style=for-the-badge" alt="License"></a>
  <a href="https://github.com/roham648/pdf-translator-rtl"><img src="https://img.shields.io/github/last-commit/roham648/pdf-translator-rtl?style=for-the-badge" alt="Last Commit"></a>
</p>

---

## Overview

**PDF Translator RTL** is an open-source Python application that translates English PDF documents into Persian while preserving their original visual appearance.

Unlike ordinary text extraction and translation tools, it works with rendered PDF pages, detects text regions, translates their content, masks the original text, and renders Persian translations using a native right-to-left text engine.

The project combines:

- Python-based PDF processing
- PyMuPDF text extraction
- EasyOCR fallback for scanned documents
- Local LLM translation through OpenAI-compatible APIs
- Native Persian text shaping using Pango and Cairo
- Page-level checkpoints for interrupted jobs

The goal is to make translated Persian PDFs easier to read without losing the original document's visual structure.

## Features

- **Layout-preserving translation:** Replaces detected text while retaining the original page appearance.
- **Native Persian RTL rendering:** Uses Pango, Cairo, and Fontconfig through a native C library.
- **OCR fallback:** Uses EasyOCR when text extraction is unavailable.
- **Local LLM support:** Connects to LM Studio through an OpenAI-compatible API.
- **Translation caching:** Stores valid translations to reduce repeated requests.
- **Smart text filtering:** Skips code-like content and filters malformed translation responses.
- **Crash-safe checkpoints:** Saves processed pages and resumes interrupted jobs.
- **Failed-page retry:** Allows previously failed pages to be processed again.
- **Configurable processing:** Supports custom DPI and worker counts.

## How It Works

```text
             Input PDF
                 |
                 v
          PDF Page Rendering
                 |
                 v
          Text Extraction
                 |
          +------+------+
          |             |
       Extracted       OCR
          Text       (EasyOCR)
          |             |
          +------+------+
                 |
                 v
          Text Filtering
                 |
                 v
         Translation Cache
                 |
                 v
          Local LLM API
                 |
                 v
          Persian Translation
                 |
                 v
          Original Text Masking
                 |
                 v
        Native RTL Text Rendering
            (Pango + Cairo)
                 |
                 v
         Page Checkpointing
                 |
                 v
          Final PDF Output
```

## Requirements

### Python

- Python 3.10 or newer
- PyMuPDF
- Pillow
- NumPy
- Requests
- EasyOCR

### Native Dependencies

The native renderer requires:

- GCC or a compatible C compiler
- Make
- pkg-config
- Cairo
- Pango
- PangoCairo
- Fontconfig

### Persian Font

A Persian-compatible TrueType or OpenType font is required.

Place your font file in the project's `font/` directory.

For example:

```text
font/
└── Vazirmatn-Regular.ttf
```

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/roham648/pdf-translator-rtl.git
cd pdf-translator-rtl
```

### 2. Install system dependencies

On Ubuntu or Debian:

```bash
sudo apt update

sudo apt install -y \
    build-essential \
    make \
    pkg-config \
    libcairo2-dev \
    libpango1.0-dev \
    libfontconfig1-dev
```

### 3. Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

On Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### 4. Install Python dependencies

```bash
python -m pip install --upgrade pip

pip install \
    pymupdf \
    pillow \
    numpy \
    requests \
    easyocr
```

### 5. Build the native RTL renderer

```bash
make
```

Make sure the native library is built successfully before running the application.

## Configuration

The application uses an OpenAI-compatible chat completions endpoint.

By default, it expects LM Studio at:

```text
http://localhost:1234/v1/chat/completions
```

Environment variables:

| Variable | Default | Description |
|---|---|---|
| `LM_STUDIO_URL` | `http://localhost:1234/v1/chat/completions` | Chat completions endpoint |
| `LM_STUDIO_MODEL` | `translategemma-4b-it` | Translation model name |

Example:

```bash
export LM_STUDIO_URL="http://localhost:1234/v1/chat/completions"
export LM_STUDIO_MODEL="translategemma-4b-it"
```

On Windows PowerShell:

```powershell
$env:LM_STUDIO_URL="http://localhost:1234/v1/chat/completions"
$env:LM_STUDIO_MODEL="translategemma-4b-it"
```

Make sure your local model server is running and the selected model is available.

## Usage

Basic usage:

```bash
python main.py input.pdf output.pdf
```

### Command-line options

| Option | Default | Description |
|---|---:|---|
| `--dpi` | 240 | PDF page rendering resolution |
| `--workers` | 4 | Number of translation worker threads |
| `--no-resume` | False | Ignore existing checkpoints |
| `--retry-failed` | False | Retry previously failed pages |

Example:

```bash
python main.py input.pdf output.pdf --dpi 240 --workers 4
```

To retry failed pages:

```bash
python main.py input.pdf output.pdf --retry-failed
```

To start without previous checkpoints:

```bash
python main.py input.pdf output.pdf --no-resume
```

## Checkpoint and Recovery

Long PDF translation jobs can be interrupted.

PDF Translator RTL saves completed pages and a manifest containing processing information.

When the application runs again, it can reuse completed pages instead of translating everything from scratch.

This makes processing large documents more reliable and reduces unnecessary translation requests.

## Project Structure

```text
pdf-translator-rtl/
│
├── native/
│   └── rtl.c
│
├── font/
│
├── main.py
├── config.py
├── translator.py
├── extractor.py
├── renderer.py
├── checkpoint.py
├── rtl_wrapper.py
│
├── Makefile
├── VERSION
├── LICENSE
└── README.md
```

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Main application |
| PyMuPDF | PDF processing and text extraction |
| EasyOCR | OCR fallback |
| Pillow | Image processing |
| NumPy | Image data handling |
| Requests | Translation API communication |
| C | Native rendering integration |
| Pango | Text shaping and layout |
| Cairo | Native text rendering |
| Fontconfig | Font discovery and configuration |
| LM Studio | Local LLM inference |

## Limitations

- The current translation prompt targets English-to-Persian translation.
- Translation quality depends on the selected language model.
- OCR accuracy depends on document quality and layout.
- Complex tables and multi-column layouts may require additional improvements.
- The current output is raster-based, so translated text is not inherently selectable or searchable.
- Native rendering dependencies must be installed before running the application.

## Roadmap

Planned improvements:

- [ ] Searchable PDF output
- [ ] Improved OCR for mixed digital and scanned pages
- [ ] Better table and multi-column handling
- [ ] Automated tests for RTL rendering
- [ ] Improved Windows compatibility
- [ ] Docker support
- [ ] Graphical user interface
- [ ] More language pairs
- [ ] Translation quality reports
- [ ] Performance optimizations

## Contributing

Contributions are welcome!

If you find a bug or have an idea for improvement:

1. Open an issue describing the problem or suggestion.
2. Fork the repository.
3. Create a feature branch.
4. Submit a pull request.

For substantial changes, please open an issue first to discuss the proposed implementation.

## License

This project is licensed under the MIT License.

See [LICENSE](LICENSE) for details.

---

<p align="center">
  Made for better Persian PDF translation.
  <br>
  <strong>PDF Translator RTL</strong>
</p>
