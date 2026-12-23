from __future__ import annotations
from typing import Any
import easyocr
import numpy as np
import pymupdf as fitz
import config

def get_ocr_reader() -> easyocr.Reader:
    with config.ocr_reader_lock:
        if config.ocr_reader is None:
            print("Initializing English OCR engine...")
            config.ocr_reader = easyocr.Reader(["en"], gpu=config.OCR_GPU, verbose=False)
    return config.ocr_reader

def join_pdf_spans(spans: list[dict[str, Any]]) -> str:
    if not spans:
        return ""

    ordered = sorted(spans, key=lambda span: float(span.get("bbox", [0])[0]))
    pieces: list[str] = []
    previous_text = ""
    previous_x1: float | None = None

    for span in ordered:
        part = str(span.get("text", ""))
        if not part:
            continue

        bbox = span.get("bbox", (0, 0, 0, 0))
        x0 = float(bbox[0]) if len(bbox) >= 4 else 0.0
        x1 = float(bbox[2]) if len(bbox) >= 4 else x0
        font_size = float(span.get("size", 10.0) or 10.0)

        if pieces:
            already_spaced = previous_text.endswith((" ", "\t")) or part.startswith((" ", "\t"))
            gap = x0 - (previous_x1 if previous_x1 is not None else x0)
            likely_space = gap > max(1.0, font_size * 0.18)
            if not already_spaced and likely_space:
                pieces.append(" ")
        pieces.append(part)
        previous_text = part
        previous_x1 = x1

    return "".join(pieces).strip()

def merge_line_boxes(items: list[tuple[str, int, int, int, int]]) -> list[tuple[str, int, int, int, int]]:
    if not items:
        return []

    items = sorted(items, key=lambda item: ((item[2] + item[4]) / 2.0, item[1]))
    merged: list[tuple[str, int, int, int, int]] = []

    for text, x0, y0, x1, y1 in items:
        height = max(1, y1 - y0)
        if not merged:
            merged.append((text, x0, y0, x1, y1))
            continue

        old_text, old_x0, old_y0, old_x1, old_y1 = merged[-1]
        old_height = max(1, old_y1 - old_y0)
        overlap_y = min(y1, old_y1) - max(y0, old_y0)
        same_line = overlap_y >= 0.50 * min(height, old_height)
        gap_x = x0 - old_x1
        max_gap = max(8, int(0.65 * min(height, old_height)))

        if same_line and -8 <= gap_x <= max_gap:
            merged[-1] = (
                f"{old_text} {text}".strip(),
                min(old_x0, x0),
                min(old_y0, y0),
                max(old_x1, x1),
                max(old_y1, y1),
            )
        else:
            merged.append((text, x0, y0, x1, y1))
    return merged

def extract_text_items(
    page: fitz.Page,
    image_array: np.ndarray,
) -> list[tuple[str, int, int, int, int]]:
    image_height, image_width = image_array.shape[:2]
    scale_x = image_width / max(1.0, float(page.rect.width))
    scale_y = image_height / max(1.0, float(page.rect.height))

    text_items: list[tuple[str, int, int, int, int]] = []
    text_dict = page.get_text("dict")

    for block in text_dict.get("blocks", []):
        if block.get("type") != 0:
            continue

        for line in block.get("lines", []):
            line_text = join_pdf_spans(line.get("spans", []))
            if not line_text or not config.ENGLISH_WORD_RE.search(line_text):
                continue

            bx0, by0, bx1, by1 = line.get("bbox", (0, 0, 0, 0))
            x0 = max(0, int(round(bx0 * scale_x)))
            y0 = max(0, int(round(by0 * scale_y)))
            x1 = min(image_width, int(round(bx1 * scale_x)))
            y1 = min(image_height, int(round(by1 * scale_y)))

            if x1 - x0 >= 4 and y1 - y0 >= 4:
                text_items.append((line_text, x0, y0, x1, y1))

    if text_items:
        return text_items

    reader = get_ocr_reader()
    results = reader.readtext(image_array, batch_size=config.OCR_BATCH)
    ocr_items: list[tuple[str, int, int, int, int]] = []

    for bbox, text, probability in results:
        text = str(text).strip()
        if probability < 0.35 or not config.ENGLISH_WORD_RE.search(text):
            continue

        x0 = max(0, int(min(point[0] for point in bbox)))
        y0 = max(0, int(min(point[1] for point in bbox)))
        x1 = min(image_width, int(max(point[0] for point in bbox)))
        y1 = min(image_height, int(max(point[1] for point in bbox)))

        if x1 - x0 >= 4 and y1 - y0 >= 4:
            ocr_items.append((text, x0, y0, x1, y1))

    return merge_line_boxes(ocr_items)

