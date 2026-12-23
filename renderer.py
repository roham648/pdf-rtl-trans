from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pymupdf as fitz
from PIL import Image
import config
from extractor import extract_text_items
from translator import is_bad_translation, is_code_like, translate_text

def box_iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0

    intersection = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(1, (ax1 - ax0) * (ay1 - ay0))
    area_b = max(1, (bx1 - bx0) * (by1 - by0))
    union = max(1, area_a + area_b - intersection)
    return intersection / union

def background_color(
    image_array: np.ndarray,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
) -> tuple[int, int, int]:
    height, width = image_array.shape[:2]
    x0, x1 = max(0, x0), min(width, x1)
    y0, y1 = max(0, y0), min(height, y1)
    if x1 <= x0 or y1 <= y0:
        return (255, 255, 255)

    region = image_array[y0:y1, x0:x1]
    if region.size == 0:
        return (255, 255, 255)

    border = max(1, min(3, (x1 - x0) // 8, (y1 - y0) // 8))
    samples = [
        region[:border, :, :].reshape(-1, 3),
        region[-border:, :, :].reshape(-1, 3),
        region[:, :border, :].reshape(-1, 3),
        region[:, -border:, :].reshape(-1, 3),
    ]
    pixels = np.concatenate([sample for sample in samples if sample.size], axis=0)
    if pixels.size == 0:
        pixels = region.reshape(-1, 3)

    median = np.median(pixels, axis=0)
    return tuple(int(np.clip(value, 0, 255)) for value in median)

def process_page(
    page: fitz.Page,
    image: Image.Image,
    workers: int = config.WORKERS,
) -> tuple[Image.Image, int]:
    rtl = config.rtl_renderer
    if rtl is None:
        raise RuntimeError("RTL renderer has not been initialized")

    image_array = np.array(image.convert("RGB"), dtype=np.uint8, copy=True)
    image_array = np.ascontiguousarray(image_array)
    image_array.flags.writeable = True
    background_ref = image_array.copy()
    image_height, image_width = image_array.shape[:2]
    text_items = extract_text_items(page, image_array)

    if not text_items:
        return Image.fromarray(image_array), 0

    unique_texts = list(dict.fromkeys(item[0] for item in text_items))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        translated_values = list(pool.map(translate_text, unique_texts))
    translations = dict(zip(unique_texts, translated_values))

    prepared: list[tuple[str, int, int, int, int, tuple[int, int, int], tuple[int, int, int]]] = []
    for original_text, x0, y0, x1, y1 in text_items:
        if is_code_like(original_text):
            continue
        raw_translated = translations.get(original_text, "").strip()
        if is_bad_translation(raw_translated):
            continue
        pad_x = max(1, int((x1 - x0) * 0.012))
        pad_y = max(1, int((y1 - y0) * 0.04))
        rx0 = max(0, x0 - pad_x)
        ry0 = max(0, y0 - pad_y)
        rx1 = min(image_width, x1 + pad_x)
        ry1 = min(image_height, y1 + pad_y)
        current_box = (rx0, ry0, rx1, ry1)
        if any(box_iou(current_box, item[1:5]) > 0.25 for item in prepared):
            continue
        bg = background_color(background_ref, rx0, ry0, rx1, ry1)
        luminance = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
        foreground = (0, 0, 0) if luminance >= 128 else (255, 255, 255)
        prepared.append((raw_translated, rx0, ry0, rx1, ry1, bg, foreground))

    for _, rx0, ry0, rx1, ry1, bg, _ in prepared:
        image_array[ry0:ry1, rx0:rx1] = bg

    for translated, rx0, ry0, rx1, ry1, _, foreground in prepared:
        box_width = rx1 - rx0
        box_height = ry1 - ry0
        if box_width < 2 or box_height < 2:
            continue

        font_size, lines = rtl.fit(
            translated,
            box_width,
            box_height,
            config.MIN_FONT,
            config.MAX_FONT,
        )
        if not lines or font_size <= 0:
            continue

        line_count = len(lines)
        natural_height = max(1, int(round(font_size * 1.35)))
        if natural_height * line_count <= box_height:
            line_height = natural_height
        else:
            line_height = max(1, box_height // line_count)

        total_height = line_height * line_count
        y = ry0 + max(0, (box_height - total_height) // 2)

        for line in lines:
            if y >= ry1:
                break
            slice_h = min(line_height, ry1 - y)
            if slice_h <= 0:
                break
            rtl.render(
                image_array,
                line,
                font_size,
                rx1,
                y,
                box_width,
                slice_h,
                foreground,
            )
            y += line_height
    return Image.fromarray(image_array), len(text_items)
