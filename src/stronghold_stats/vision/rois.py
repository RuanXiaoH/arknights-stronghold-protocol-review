"""Calibrated normalized ROIs and official Stronghold Protocol dictionaries.

Baseline resolution: 2560 x 1440 (16:9) from live PC Arknights.exe capture.
All coordinates are normalized to [0.0, 1.0] so they scale across 1080p/2K/4K.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from stronghold_stats.vision import RoiBox

BASE_W = 2560.0
BASE_H = 1440.0

CORE_COVENANTS: tuple[str, ...] = (
    "萨尔贡",
    "维多利亚",
    "谢拉格",
    "阿戈尔",
    "伊比利亚",
    "炎",
    "叙拉古",
    "卡西米尔",
    "乌萨斯",
    "莱塔尼亚",
)

EXTRA_COVENANTS: tuple[str, ...] = (
    "精准",
    "灵巧",
    "远见",
    "投资人",
    "突袭",
    "调和",
    "协防干员",
    "独行",
    "绝技",
    "聚合",
    "奥术",
    "迅捷",
    "坚守",
    "助力",
    "奇迹",
    "不屈",
)

ALL_COVENANTS: tuple[str, ...] = CORE_COVENANTS + EXTRA_COVENANTS

# Covenants without a stack counter on the top HUD (skip number OCR to avoid icon misreads)
NON_STACKING_COVENANTS: frozenset[str] = frozenset({"协防干员", "独行", "绝技", "调和"})

DIFFICULTY_NAMES: tuple[str, ...] = (
    "终极模拟",
    "绝境模拟",
    "险境模拟",
    "标准模拟",
    "常规模拟",
    "超约模拟",
    "极速模拟",
)

_OCR_COVENANT_ALIASES: dict[str, str] = {
    "协防千员": "协防干员",
    "协防于员": "协防干员",
    "协防员": "协防干员",
    "萨尔页": "萨尔贡",
    "萨尔责": "萨尔贡",
    "维多利业": "维多利亚",
    "伊比利业": "伊比利亚",
    "卡西米": "卡西米尔",
    "莱塔尼业": "莱塔尼亚",
    "迅使": "迅捷",
    "迅睫": "迅捷",
    "灵现": "灵巧",
    "精淮": "精准",
    "远现": "远见",
    "远贝": "远见",
    "投盗人": "投资人",
    "绝拉": "绝技",
    "不居": "不屈",
    "不屌": "不屈",
    "不屋": "不屈",
    "奥木": "奥术",
    "惠术": "奥术",
    "坚宁": "坚守",
    "炎国": "炎",
    "火": "炎",
}


def _box(x: float, y: float, w: float, h: float) -> RoiBox:
    return RoiBox(x / BASE_W, y / BASE_H, w / BASE_W, h / BASE_H)


DEFAULT_ROIS: dict[str, RoiBox] = {
    # Opening 1/3, 2/3, 3/3 screens
    "opening_step_banner": _box(700, 15, 520, 105),
    "difficulty_badge": _box(175, 25, 325, 70),
    "opening_boss_name": _box(1975, 640, 440, 145),
    "strategy_name_box": _box(2025, 725, 460, 95),
    # In-match top HUD (theme-independent geometry)
    "round_num_box": _box(992, 34, 70, 48),
    "round_header_box": _box(910, 28, 165, 58),
    "top_center_status": _box(1135, 12, 295, 76),
    "leak_badge_box": _box(1200, 70, 160, 42),
    "joint_defense_banner": _box(1155, 130, 250, 58),
    "top_covenants_strip": _box(720, 112, 1120, 140),
    # Spectate detection anchors
    "spectate_bottom_bar": _box(980, 1210, 600, 88),
    "return_battle_btn": _box(24, 765, 156, 155),
    # Boss-stage top-center-left red counter ('42/73', '61/169')
    "boss_counter_box": RoiBox(0.385, 0.020, 0.060, 0.038),
    # Top-left in-match difficulty label ('规程等级17', '终极模拟', '极速模拟')
    "in_match_difficulty_box": _box(240, 40, 220, 55),
    # Prep phase & shop anchors
    "ready_button_box": _box(2265, 175, 260, 78),
    "refresh_button_box": _box(2250, 905, 285, 105),
    "gold_box": _box(2305, 1062, 185, 64),
    "gold_number_box": _box(2365, 1064, 120, 58),
    "left_detail_panel": _box(20, 260, 560, 420),
    # Settlement screens (2287 personal & 2290 team summary)
    "settlement_title_box": _box(260, 410, 480, 130),
    "settlement_round_box": _box(55, 615, 240, 155),
    "settlement_team_title_box": _box(35, 1275, 350, 140),
}


@dataclass(frozen=True, slots=True)
class OpeningCircleSlot:
    row_type: str  # "core" or "extra"
    row_index: int
    col_index: int
    circle_roi: RoiBox
    label_roi: RoiBox


def opening_covenant_slots() -> list[OpeningCircleSlot]:
    """Return the 26 fixed covenant circle + label ROIs on the 1/3 opening screen."""
    x0 = 234.0
    dx = 154.8
    rx = 48.0
    ry = 48.0
    rows = [
        (434.0, 10, "core"),
        (812.0, 10, "extra"),
        (1072.0, 6, "extra"),
    ]
    slots: list[OpeningCircleSlot] = []
    for r_idx, (cy, count, row_type) in enumerate(rows):
        for c_idx in range(count):
            cx = x0 + c_idx * dx
            circle = _box(cx - rx, cy - ry, rx * 2.0, ry * 2.0)
            label = _box(cx - 74.0, cy + 56.0, 148.0, 52.0)
            slots.append(
                OpeningCircleSlot(
                    row_type=row_type,
                    row_index=r_idx,
                    col_index=c_idx,
                    circle_roi=circle,
                    label_roi=label,
                )
            )
    return slots


def solo_opening_covenant_slots(y_bar_px: float = 770.0) -> list[OpeningCircleSlot]:
    """Return the 26 solo 1/3 covenant circle + label ROIs anchored to the cyan card bar."""
    rx = 48.0
    ry = 48.0
    row_defs: tuple[tuple[int, str, float, tuple[float, ...]], ...] = (
        (0, "core", y_bar_px - 375.0, (368.0, 548.5, 729.0, 1141.5, 1322.5, 1503.5)),
        (1, "core", y_bar_px - 135.0, (458.5, 639.0, 1232.0, 1413.0)),
        (2, "extra", y_bar_px + 237.0, tuple(234.0 + i * 154.8 for i in range(10))),
        (3, "extra", y_bar_px + 498.0, tuple(234.0 + i * 154.8 for i in range(6))),
    )
    slots: list[OpeningCircleSlot] = []
    for r_idx, row_type, cy, cxs in row_defs:
        for c_idx, cx in enumerate(cxs):
            circle = _box(cx - rx, cy - ry, rx * 2.0, ry * 2.0)
            label = _box(cx - 74.0, cy + 56.0, 148.0, 52.0)
            slots.append(
                OpeningCircleSlot(
                    row_type=row_type,
                    row_index=r_idx,
                    col_index=c_idx,
                    circle_roi=circle,
                    label_roi=label,
                )
            )
    return slots


def shop_slot_count_for_tier(tier: int) -> int:
    """Number of shop card slots visible for shop tier 1..6."""
    if tier <= 1:
        return 4
    if tier <= 3:
        return 5
    return 6


def shop_slot_portrait_boxes(tier_or_slots: int, *, by_slots: bool = False) -> list[RoiBox]:
    """Return left-to-right portrait ROIs for shop slots strictly above frost crystals."""
    num_slots = tier_or_slots if by_slots else shop_slot_count_for_tier(tier_or_slots)
    x_right = 2212.0
    stride = 290.0
    card_w = 276.0
    margin_x = 18.0
    y_top = 1130.0
    y_h = 185.0  # y=1130..1315 stays strictly above frost overlay (y>1345)

    boxes: list[RoiBox] = []
    for k in range(num_slots - 1, -1, -1):
        slot_x2 = x_right - k * stride
        slot_x1 = slot_x2 - card_w
        boxes.append(_box(slot_x1 + margin_x, y_top, card_w - margin_x * 2.0, y_h))
    return boxes


def upgrade_card_box_for_slots(num_slots: int) -> RoiBox:
    """Outer bounding box of the '升级' card positioned directly left of the shop slots."""
    x_right = 2212.0
    stride = 290.0
    card_x2 = x_right - num_slots * stride - 12.0
    card_w = 205.0
    return _box(card_x2 - card_w, 1075.0, card_w, 345.0)


def upgrade_roman_box_for_slots(num_slots: int) -> RoiBox:
    """Tight ROI around the bold Roman numeral I..VI inside the '升级' card."""
    x_right = 2212.0
    stride = 290.0
    card_x2 = x_right - num_slots * stride - 12.0
    card_w = 205.0
    card_x1 = card_x2 - card_w
    return _box(card_x1 + 42.0, 1180.0, card_w - 84.0, 88.0)


def match_covenant_name(raw: str, *, pool: tuple[str, ...] = ALL_COVENANTS) -> str | None:
    """Normalize noisy OCR text to an official Stronghold Protocol covenant name."""
    cleaned = re.sub(r"[\s·•.,:;|/\\\[\]()【】0-9a-zA-Z_-]+", "", str(raw or "")).strip()
    if not cleaned:
        return None
    if cleaned in pool:
        return cleaned
    if cleaned in _OCR_COVENANT_ALIASES and _OCR_COVENANT_ALIASES[cleaned] in pool:
        return _OCR_COVENANT_ALIASES[cleaned]

    # Exact substring match (prefer longer official names first)
    for name in sorted(pool, key=len, reverse=True):
        if len(name) >= 2 and name in cleaned:
            return name

    # Fuzzy match for minor 1-character OCR slips
    if len(cleaned) >= 2:
        close = difflib.get_close_matches(cleaned, list(pool), n=1, cutoff=0.6)
        if close:
            return close[0]
    return None


def match_difficulty_name(raw: str) -> str | None:
    """Match noisy OCR text to a known Stronghold Protocol difficulty label."""
    cleaned = re.sub(r"\s+", "", str(raw or ""))
    if not cleaned:
        return None
    m = re.search(r"规程等级\d+", cleaned)
    if m:
        return m.group(0)
    if "极速" in cleaned:
        return "极速模拟"
    for name in DIFFICULTY_NAMES:
        if name in cleaned:
            return name
    close = difflib.get_close_matches(cleaned, list(DIFFICULTY_NAMES), n=1, cutoff=0.6)
    return close[0] if close else None
