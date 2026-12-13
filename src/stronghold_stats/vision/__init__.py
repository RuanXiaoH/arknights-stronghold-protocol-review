"""Vision ROI calibration schemas, local OCR engine, and Stronghold frame parser."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class RoiBox:
    """Normalized region of interest in client-area coordinates (0.0 to 1.0)."""

    x: float
    y: float
    w: float
    h: float

    def to_pixels(self, width: int, height: int) -> tuple[int, int, int, int]:
        """Convert normalized ROI to (x1, y1, x2, y2) clamped pixel coordinates."""
        x1 = max(0, min(width, int(round(self.x * width))))
        y1 = max(0, min(height, int(round(self.y * height))))
        x2 = max(x1, min(width, int(round((self.x + self.w) * width))))
        y2 = max(y1, min(height, int(round((self.y + self.h) * height))))
        return (x1, y1, x2, y2)


@dataclass(slots=True)
class CalibrationProfile:
    """Named ROI map calibrated for a given aspect ratio / UI layout."""

    name: str
    aspect_ratio: str = "16:9"
    rois: dict[str, RoiBox] = field(default_factory=dict)


from .ocr import LocalOcrEngine, OcrItem
from .parser import FrameObservation, FrameParser, GamePhase, OpeningInfoResult
from .rois import (
    ALL_COVENANTS,
    CORE_COVENANTS,
    DEFAULT_ROIS,
    DIFFICULTY_NAMES,
    EXTRA_COVENANTS,
    NON_STACKING_COVENANTS,
    match_covenant_name,
    match_difficulty_name,
    opening_covenant_slots,
    shop_slot_count_for_tier,
    shop_slot_portrait_boxes,
    solo_opening_covenant_slots,
    upgrade_card_box_for_slots,
)

__all__ = [
    "ALL_COVENANTS",
    "CORE_COVENANTS",
    "CalibrationProfile",
    "DEFAULT_ROIS",
    "DIFFICULTY_NAMES",
    "EXTRA_COVENANTS",
    "FrameObservation",
    "FrameParser",
    "GamePhase",
    "LocalOcrEngine",
    "NON_STACKING_COVENANTS",
    "OcrItem",
    "OpeningInfoResult",
    "RoiBox",
    "match_covenant_name",
    "match_difficulty_name",
    "opening_covenant_slots",
    "shop_slot_count_for_tier",
    "shop_slot_portrait_boxes",
    "solo_opening_covenant_slots",
    "upgrade_card_box_for_slots",
]
