from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import pymupdf as fitz
from PIL import Image

import config


def file_fingerprint(path: Path, dpi: int) -> dict[str, Any]:
    stat = path.stat()
    return {
        "input_path": str(path.resolve()),
        "input_size": stat.st_size,
        "input_mtime_ns": stat.st_mtime_ns,
        "dpi": dpi,
        "jpeg_quality": config.JPEG_QUALITY,
    }

def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=path.name + ".",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path and temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass

def load_or_create_manifest(
    manifest_path: Path,
    fingerprint: dict[str, Any],
    page_count: int,
    reset: bool,
) -> dict[str, Any]:
    if reset and manifest_path.exists():
        manifest_path.unlink()

    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Checkpoint manifest is unreadable: {manifest_path}. "
                "Use --no-resume to start a new checkpoint."
            ) from exc

        if manifest.get("fingerprint") != fingerprint or manifest.get("page_count") != page_count:
            raise RuntimeError(
                "The existing checkpoint belongs to a different PDF or DPI setting. "
                "Use --no-resume to create a fresh checkpoint."
            )
        return manifest
    manifest = {
        "fingerprint": fingerprint,
        "page_count": page_count,
        "completed_pages": [],
        "failed_pages": {},
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    atomic_write_json(manifest_path, manifest)
    return manifest

def save_page_checkpoint(image: Image.Image, page_path: Path) -> None:
    page_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = page_path.with_suffix(page_path.suffix + ".tmp")
    try:
        with open(temp_path, "wb") as handle:
            image.save(
                handle,
                format="JPEG",
                quality=config.JPEG_QUALITY,
                subsampling=0,
                optimize=True,
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, page_path)
    except Exception:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass
        raise

def build_output_pdf(
    source_pdf: fitz.Document,
    page_directory: Path,
    output_path: Path,
) -> None:
    output = fitz.open()
    temporary_output = output_path.with_name(output_path.stem + ".building.pdf")
    try:
        for page_index, source_page in enumerate(source_pdf):
            image_path = page_directory / f"page_{page_index + 1:06d}.jpg"
            if not image_path.is_file():
                raise FileNotFoundError(f"Checkpoint page is missing: {image_path}")

            new_page = output.new_page(
                width=source_page.rect.width,
                height=source_page.rect.height,
            )
            new_page.insert_image(new_page.rect, filename=str(image_path))

        if temporary_output.exists():
            temporary_output.unlink()
        output.save(str(temporary_output), garbage=3, deflate=True)
        output.close()
        os.replace(temporary_output, output_path)

    except Exception:
        output.close()
        if temporary_output.exists():
            try:
                temporary_output.unlink()
            except OSError:
                pass
        raise
