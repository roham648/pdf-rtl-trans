"""ctypes wrapper for the Pango/Cairo-based Persian text renderer."""

from __future__ import annotations

import ctypes
import os
import threading
from ctypes import POINTER, byref, c_char_p, c_double, c_int, c_void_p
from pathlib import Path
from typing import Self

import numpy as np

from config import DEFAULT_FONT, FONT_DIR

# ============================================================================
# Neaded
# ============================================================================
_lib_name = "rtl.dll" if os.name == "nt" else "librtl.so"
_lib_path = Path(__file__).resolve().parent / _lib_name
lib = ctypes.CDLL(str(_lib_path))
def _register_fonts() -> None:
    if not DEFAULT_FONT or not DEFAULT_FONT.is_file():
        return
    if os.name == "nt":
        FR_PRIVATE = 0x10
        ctypes.windll.gdi32.AddFontResourceExW(str(DEFAULT_FONT), FR_PRIVATE, 0)
    elif hasattr(lib, "rtl_register_font_dir"):
        lib.rtl_register_font_dir.argtypes = [ctypes.c_char_p]
        lib.rtl_register_font_dir.restype = ctypes.c_int
        lib.rtl_register_font_dir(str(FONT_DIR.resolve()).encode("utf-8"))
_register_fonts()

# ============================================================================
# Exceptions
# ============================================================================

class RtlError(RuntimeError):
    """Raised when the native RTL renderer reports an error."""


# ============================================================================
# Native Renderer Wrapper
# ============================================================================

class Rtl:
    """Thread-safe Python wrapper around the compiled rtl shared library."""

    def __init__(self, font_path: str | Path, library_path: str | Path | None = None):
        base_dir = Path(__file__).resolve().parent
        so_path = Path(library_path) if library_path else base_dir / "rtl.so"
        if not so_path.is_file():
            raise FileNotFoundError(
                f"Native renderer not found: {so_path}. Build rtl.so first."
            )

        self._lock = threading.RLock()
        self.lib = ctypes.CDLL(str(so_path))
        self._closed = False
        self._configure_signatures()

        font = Path(font_path).expanduser().resolve()
        if not font.is_file():
            raise FileNotFoundError(f"Persian font not found: {font}")

        with self._lock:
            rc = self.lib.rtl_init(str(font).encode("utf-8"))
            if rc != 0:
                raise RtlError(f"rtl_init failed (code {rc}): {font}")

    # ------------------------------------------------------------------------
    # Library Binding & Lifecycle
    # ------------------------------------------------------------------------

    def _configure_signatures(self) -> None:
        lib = self.lib
        lib.rtl_init.argtypes = [c_char_p]
        lib.rtl_init.restype = c_int

        lib.rtl_shutdown.argtypes = []
        lib.rtl_shutdown.restype = None

        lib.rtl_measure.argtypes = [c_char_p, c_double, POINTER(c_double)]
        lib.rtl_measure.restype = c_int

        lib.rtl_render.argtypes = [
            c_void_p,
            c_int,
            c_int,
            c_int,
            c_char_p,
            c_double,
            c_int,
            c_int,
            c_int,
            c_int,
            c_int,
            c_int,
            c_int,
        ]
        lib.rtl_render.restype = c_int

        lib.rtl_wrap.argtypes = [
            c_char_p,
            c_double,
            c_double,
            POINTER(POINTER(c_char_p)),
            POINTER(c_int),
        ]
        lib.rtl_wrap.restype = c_int

        lib.rtl_fit_font.argtypes = [
            c_char_p,
            c_int,
            c_int,
            POINTER(POINTER(c_char_p)),
            POINTER(c_int),
            c_double,
            c_double,
        ]
        lib.rtl_fit_font.restype = c_double

        lib.rtl_free_lines.argtypes = [POINTER(c_char_p), c_int]
        lib.rtl_free_lines.restype = None

    def shutdown(self) -> None:
        with self._lock:
            if not self._closed:
                self.lib.rtl_shutdown()
                self._closed = True

    def __enter__(self) -> Self:
        self._ensure_open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.shutdown()

    # ------------------------------------------------------------------------
    # Helpers & Validation
    # ------------------------------------------------------------------------

    @staticmethod
    def _encode(text: str) -> bytes:
        if not isinstance(text, str):
            raise TypeError("text must be str")
        return text.encode("utf-8")

    @staticmethod
    def _decode_lines(lines_ptr: POINTER(c_char_p), count: int) -> list[str]:
        if not lines_ptr or count <= 0:
            return []
        return [
            lines_ptr[i].decode("utf-8", errors="replace")
            for i in range(count)
            if lines_ptr[i] is not None
        ]

    @staticmethod
    def _validate_rgb_array(rgb: np.ndarray) -> None:
        if not isinstance(rgb, np.ndarray):
            raise TypeError("rgb must be a NumPy array")
        if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3:
            raise ValueError("rgb must have shape (height, width, 3) and dtype uint8")
        if not rgb.flags.writeable:
            raise ValueError("rgb array must be writeable")
        if rgb.strides[2] != 1 or rgb.strides[1] != 3:
            raise ValueError("rgb must use packed RGB pixels (last strides must be 3, 1)")

    def _ensure_open(self) -> None:
        if self._closed:
            raise RtlError("RTL renderer is already shut down")

    # ------------------------------------------------------------------------
    # Text Layout & Measurement
    # ------------------------------------------------------------------------

    def measure(self, text: str, font_size: float) -> float:
        with self._lock:
            self._ensure_open()
            width = c_double(0.0)
            rc = self.lib.rtl_measure(
                self._encode(text),
                float(font_size),
                byref(width),
            )
            if rc != 0:
                raise RtlError(f"rtl_measure failed (code {rc})")
            return float(width.value)

    def wrap(self, text: str, font_size: float, max_width: float) -> list[str]:
        with self._lock:
            self._ensure_open()
            lines_ptr = POINTER(c_char_p)()
            count = c_int(0)
            rc = self.lib.rtl_wrap(
                self._encode(text),
                float(font_size),
                float(max_width),
                byref(lines_ptr),
                byref(count),
            )
            if rc != 0:
                raise RtlError(f"rtl_wrap failed (code {rc})")
            try:
                return self._decode_lines(lines_ptr, count.value)
            finally:
                self.lib.rtl_free_lines(lines_ptr, count.value)

    def fit(
        self,
        text: str,
        box_width: int,
        box_height: int,
        min_font: float = 8.0,
        max_font: float = 64.0,
    ) -> tuple[float, list[str]]:
        with self._lock:
            self._ensure_open()
            lines_ptr = POINTER(c_char_p)()
            count = c_int(0)
            size = self.lib.rtl_fit_font(
                self._encode(text),
                int(box_width),
                int(box_height),
                byref(lines_ptr),
                byref(count),
                float(min_font),
                float(max_font),
            )
            try:
                lines = self._decode_lines(lines_ptr, count.value)
            finally:
                self.lib.rtl_free_lines(lines_ptr, count.value)
            return float(size), lines

    # ------------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------------

    def render(
        self,
        rgb: np.ndarray,
        text: str,
        font_size: float,
        x_right: int,
        y_top: int,
        box_width: int,
        box_height: int,
        fg: tuple[int, int, int],
    ) -> None:
        with self._lock:
            self._ensure_open()
            self._validate_rgb_array(rgb)

            copied = not rgb.flags.c_contiguous
            target = np.ascontiguousarray(rgb) if copied else rgb
            height, width = target.shape[:2]
            red, green, blue = (int(v) for v in fg)

            rc = self.lib.rtl_render(
                target.ctypes.data_as(c_void_p),
                int(width),
                int(height),
                int(target.strides[0]),
                self._encode(text),
                float(font_size),
                int(x_right),
                int(y_top),
                int(box_width),
                int(box_height),
                red,
                green,
                blue,
            )
            if rc != 0:
                raise RtlError(f"rtl_render failed (code {rc})")

            if copied:
                rgb[...] = target
