"""Local offline OCR wrapper backed by rapidocr-onnxruntime."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

# Arknights digits often render '0' as a clean circle that OCR may misread as O/o/。
_DIGIT_TRANSLATION = str.maketrans(
    {
        "O": "0",
        "o": "0",
        "○": "0",
        "。": "0",
        "D": "0",
        "Q": "0",
        "l": "1",
        "I": "1",
        "|": "1",
        "S": "5",
        "s": "5",
        "B": "8",
        "Z": "2",
    }
)


@dataclass(slots=True)
class OcrItem:
    """Single recognized text span inside a cropped image."""

    text: str
    score: float
    cx: float
    cy: float
    bbox: list[list[float]]


class LocalOcrEngine:
    """Lazy-loaded offline RapidOCR wrapper with helpers for digits and strips."""

    def __init__(self) -> None:
        self._engine: Any = None

    def _get_engine(self) -> Any:
        if self._engine is None:
            from rapidocr_onnxruntime import RapidOCR

            self._engine = RapidOCR()
        return self._engine

    @staticmethod
    def _prepare(
        bgr_crop: np.ndarray,
        *,
        pad: int = 0,
        scale: float = 1.0,
        max_height: int = 0,
    ) -> np.ndarray:
        img = bgr_crop
        if img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        eff_scale = scale
        if max_height > 0 and img.shape[0] * eff_scale > max_height:
            eff_scale = max_height / float(img.shape[0])
        if abs(eff_scale - 1.0) > 1e-3:
            img = cv2.resize(
                img,
                (
                    max(1, int(round(img.shape[1] * eff_scale))),
                    max(1, int(round(img.shape[0] * eff_scale))),
                ),
                interpolation=cv2.INTER_AREA if eff_scale < 1.0 else cv2.INTER_CUBIC,
            )
        if pad > 0:
            img = cv2.copyMakeBorder(
                img, pad, pad, pad, pad, cv2.BORDER_REPLICATE
            )
        return img, eff_scale

    def read_items(
        self,
        bgr_crop: np.ndarray,
        *,
        use_det: bool = True,
        pad: int = 0,
        scale: float = 1.0,
        max_height: int = 72,
    ) -> list[OcrItem]:
        """Run RapidOCR on a BGR crop and return normalized OcrItem records."""
        if bgr_crop is None or bgr_crop.size == 0:
            return []
        prepared, eff_scale = self._prepare(
            bgr_crop,
            pad=pad,
            scale=scale,
            max_height=(max_height if use_det else 0),
        )
        engine = self._get_engine()
        result, _ = engine(prepared, use_det=use_det, use_cls=False, use_rec=True)
        if not result:
            return []

        items: list[OcrItem] = []
        if use_det:
            for entry in result:
                if len(entry) < 3:
                    continue
                bbox, text, score = entry[0], str(entry[1]), float(entry[2])
                xs = [float(pt[0]) for pt in bbox]
                ys = [float(pt[1]) for pt in bbox]
                cx = ((min(xs) + max(xs)) / 2.0 - pad) / eff_scale
                cy = ((min(ys) + max(ys)) / 2.0 - pad) / eff_scale
                items.append(OcrItem(text=text.strip(), score=score, cx=cx, cy=cy, bbox=bbox))
        else:
            h, w = bgr_crop.shape[:2]
            for entry in result:
                if len(entry) < 2:
                    continue
                text, score = str(entry[0]), float(entry[1])
                items.append(
                    OcrItem(
                        text=text.strip(),
                        score=score,
                        cx=w / 2.0,
                        cy=h / 2.0,
                        bbox=[[0.0, 0.0], [float(w), 0.0], [float(w), float(h)], [0.0, float(h)]],
                    )
                )
        return items

    def read_text(
        self,
        bgr_crop: np.ndarray,
        *,
        use_det: bool = True,
        pad: int = 0,
        scale: float = 1.0,
        max_height: int = 72,
        min_score: float = 0.35,
    ) -> str:
        items = self.read_items(
            bgr_crop, use_det=use_det, pad=pad, scale=scale, max_height=max_height
        )
        parts = [it.text for it in items if it.text and it.score >= min_score]
        return " ".join(parts).strip()

    @staticmethod
    def parse_digits(raw: str) -> int | None:
        """Parse an integer from OCR text, tolerating Arknights circular '0' -> 'O'/'。'."""
        if not raw:
            return None
        translated = raw.strip().translate(_DIGIT_TRANSLATION)
        m = re.search(r"\d+", translated)
        if not m:
            return None
        return int(m.group(0))

    def read_int(
        self,
        bgr_crop: np.ndarray,
        *,
        prefer_rec_only: bool = False,
        allow_det_fallback: bool = True,
        min_val: int = 0,
        max_val: int = 9999,
    ) -> int | None:
        """Read an integer from a tight crop, trying rec-only and optional det fallback."""
        if prefer_rec_only:
            modes = (False, True) if allow_det_fallback else (False,)
        else:
            modes = (True, False)
        for use_det in modes:
            items = self.read_items(bgr_crop, use_det=use_det)
            for item in items:
                val = self.parse_digits(item.text)
                if val is not None and min_val <= val <= max_val:
                    return val
        return None
