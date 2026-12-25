"""Translate English text in a PDF to Persian and render a Persian PDF.

The output pages are rasterized images. Work is checkpointed page-by-page so
an interrupted run can resume without translating already completed pages.
"""

from __future__ import annotations

import warnings

warnings.filterwarnings(
    "ignore",
    message=r".*torch\.quantize_per_tensor.*",
    category=UserWarning,
)
import argparse
import gc
import sys
import time
import traceback
from pathlib import Path

import pymupdf as fitz
import requests
from PIL import Image

import config
from checkpoint import (
    atomic_write_json,
    build_output_pdf,
    file_fingerprint,
    load_or_create_manifest,
    save_page_checkpoint,
)
from renderer import process_page
from rtl_wrapper import Rtl, RtlError
from translator import close_sessions, load_cache, resolve_font, save_cache


def format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Translate English PDF text into Persian using local LM Studio."
    )
    parser.add_argument("input", nargs="?", default=config.DEFAULT_INPUT_PDF)
    parser.add_argument("output", nargs="?", default=config.DEFAULT_OUTPUT_PDF)
    parser.add_argument("--dpi", type=int, default=config.DPI)
    parser.add_argument("--workers", type=int, default=config.WORKERS)
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Ignore the previous page checkpoint and start processing from page 1.",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Reprocess pages recorded as failed in an existing checkpoint.",
    )
    return parser.parse_args()

def main() -> int:
    config.bump_nofile_limit()
    args = parse_args()
    input_path = Path(args.input).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()
    dpi = max(72, int(args.dpi))
    workers = max(1, min(16, int(args.workers)))

    if not input_path.is_file():
        print(f"Input PDF does not exist: {input_path}", file=sys.stderr)
        return 2
    if input_path == output_path:
        print("Input and output paths must be different.", file=sys.stderr)
        return 2

    font_path = resolve_font()
    print(f"Font: {font_path}")
    print(f"Model: {config.MODEL}")
    print(f"LM Studio endpoint: {config.LM_STUDIO_URL}")
    print(f"Workers: {workers} | DPI: {dpi}")

    config.cache = load_cache()
    config.cache_dirty = False

    output_path.parent.mkdir(parents=True, exist_ok=True)
    work_directory = output_path.parent / f".{output_path.stem}.pdf_trans_work"
    page_directory = work_directory / "pages"
    manifest_path = work_directory / "manifest.json"
    page_directory.mkdir(parents=True, exist_ok=True)

    source: fitz.Document | None = None
    start_time = time.perf_counter()
    completed_ok = False
    interrupted = False

    try:
        config.rtl_renderer = Rtl(font_path)
        source = fitz.open(str(input_path))
        total_pages = len(source)
        if total_pages == 0:
            raise RuntimeError("The input PDF contains no pages")

        fingerprint = file_fingerprint(input_path, dpi)
        manifest = load_or_create_manifest(
            manifest_path,
            fingerprint,
            total_pages,
            reset=args.no_resume,
        )
        completed = {int(value) for value in manifest.get("completed_pages", [])}
        failed_pages = manifest.get("failed_pages", {})

        print(f"Pages: {total_pages}")
        print(f"Already checkpointed: {len(completed)}/{total_pages}")
        processed_this_run = 0

        for page_number, page in enumerate(source, start=1):
            page_path = page_directory / f"page_{page_number:06d}.jpg"
            already_done = page_number in completed and page_path.is_file()
            was_failed = str(page_number) in failed_pages

            if already_done and not (args.retry_failed and was_failed):
                print(f"{page_number}/{total_pages} | checkpoint exists; skipped")
                continue

            page_start = time.perf_counter()
            original: Image.Image | None = None
            detected_count = 0
            try:
                pixmap = page.get_pixmap(dpi=dpi, alpha=False, colorspace=fitz.csRGB)
                original = Image.frombytes(
                    "RGB",
                    (pixmap.width, pixmap.height),
                    pixmap.samples,
                )
                translated_image, detected_count = process_page(page, original, workers=workers)
                save_page_checkpoint(translated_image, page_path)
                if original is not None:
                    original.close()
                if translated_image is not None:
                    translated_image.close()
                if page_number % 25 == 0:
                    gc.collect()
                manifest.setdefault("failed_pages", {}).pop(str(page_number), None)

            except KeyboardInterrupt:
                raise
            except (OSError, RuntimeError, RtlError, ValueError, requests.RequestException) as exc:
                print(f"\nPage {page_number} failed; preserving its original rendering: {exc}")
                traceback.print_exc()
                try:
                    if original is None:
                        pixmap = page.get_pixmap(dpi=dpi, alpha=False, colorspace=fitz.csRGB)
                        original = Image.frombytes(
                            "RGB",
                            (pixmap.width, pixmap.height),
                            pixmap.samples,
                        )
                    save_page_checkpoint(original, page_path)
                except Exception as save_exc:
                    raise RuntimeError(
                        f"Could not checkpoint page {page_number}: {save_exc}"
                    ) from save_exc
                manifest.setdefault("failed_pages", {})[str(page_number)] = str(exc)

            completed.add(page_number)
            processed_this_run += 1
            manifest["completed_pages"] = sorted(completed)
            manifest["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            atomic_write_json(manifest_path, manifest)
            save_cache()

            elapsed_page = time.perf_counter() - page_start
            elapsed_total = time.perf_counter() - start_time
            remaining = max(0, total_pages - len(completed))
            average = elapsed_total / max(1, processed_this_run)
            eta = remaining * average
            status_line = (
                f"\r{page_number}/{total_pages} | regions {detected_count} "
                f"| page {format_duration(elapsed_page)} "
                f"| total {format_duration(elapsed_total)} "
                f"| ETA {format_duration(eta)}"
            )
            print(f"{status_line:<90}", flush=True)

        print()
        save_cache(force=True)
        build_output_pdf(source, page_directory, output_path)
        completed_ok = True
        print(f"Saved: {output_path}")
        if manifest.get("failed_pages"):
            print("Some pages were saved in original form after processing errors:")
            for page_no, reason in sorted(
                manifest["failed_pages"].items(), key=lambda item: int(item[0])
            ):
                print(f"  Page {page_no}: {reason}")
        print(f"Total elapsed: {format_duration(time.perf_counter() - start_time)}")

    except KeyboardInterrupt:
        interrupted = True
        print("\nInterrupted. Completed pages and translation cache have been checkpointed.")
        save_cache(force=True)
        return_code = 130
    except (OSError, RuntimeError, RtlError, ValueError, requests.RequestException) as exc:
        print(f"\nFatal error: {exc}", file=sys.stderr)
        traceback.print_exc()
        save_cache(force=True)
        return_code = 1
    else:
        return_code = 0
    finally:
        if source is not None:
            source.close()
        close_sessions()
        if config.rtl_renderer is not None:
            config.rtl_renderer.shutdown()
            config.rtl_renderer = None

    if interrupted:
        print(f"Resume checkpoint: {work_directory}")
    elif not completed_ok:
        print(f"Checkpoint retained for recovery: {work_directory}")
    return return_code

if __name__ == "__main__":
    raise SystemExit(main())
