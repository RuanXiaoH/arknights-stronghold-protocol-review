"""Stronghold Protocol frame parser: fast OpenCV/HSV phase detection + targeted RapidOCR."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

import cv2
import numpy as np

from stronghold_stats.vision import RoiBox
from stronghold_stats.vision.ocr import LocalOcrEngine
from stronghold_stats.vision.rois import (
    ALL_COVENANTS,
    CORE_COVENANTS,
    DEFAULT_ROIS,
    EXTRA_COVENANTS,
    NON_STACKING_COVENANTS,
    match_covenant_name,
    match_difficulty_name,
    opening_covenant_slots,
    solo_opening_covenant_slots,
    upgrade_card_box_for_slots,
)


class GamePhase(str, Enum):
    IDLE = "idle"
    OPENING_INFO = "opening_info"
    OPENING_STRATEGY = "opening_strategy"
    OPENING_SQUAD = "opening_squad"
    PREP = "prep"
    COMBAT = "combat"
    JOINT_DEFENSE = "joint_defense"
    SPECTATING = "spectating"
    SETTLEMENT = "settlement"


@dataclass(slots=True)
class OpeningInfoResult:
    """Parsed 1/3 opening screen data."""

    difficulty: str = ""
    boss_name: str = ""
    opening_covenants: list[str] = field(default_factory=list)
    banned_core_covenants: list[str] = field(default_factory=list)
    banned_extra_covenants: list[str] = field(default_factory=list)
    mode: str = ""
    is_selectable_core: bool = False

    @property
    def core_active_covenants(self) -> list[str]:
        return [c for c in self.opening_covenants if c in CORE_COVENANTS]

    @property
    def extra_active_covenants(self) -> list[str]:
        return [c for c in self.opening_covenants if c in EXTRA_COVENANTS]

    @property
    def has_complete_core(self) -> bool:
        return len(self.banned_core_covenants) == 5 and len(self.core_active_covenants) == 5

    @property
    def has_complete_extra(self) -> bool:
        return len(self.banned_extra_covenants) == 5 and len(self.extra_active_covenants) == 11

    @property
    def is_complete(self) -> bool:
        return (
            len(self.banned_core_covenants) == 5
            and len(self.banned_extra_covenants) == 5
            and len(self.opening_covenants) >= 12
        )

    def clone(self) -> OpeningInfoResult:
        return OpeningInfoResult(
            difficulty=self.difficulty,
            boss_name=self.boss_name,
            opening_covenants=list(self.opening_covenants),
            banned_core_covenants=list(self.banned_core_covenants),
            banned_extra_covenants=list(self.banned_extra_covenants),
            mode=self.mode,
            is_selectable_core=self.is_selectable_core,
        )


@dataclass(slots=True)
class FrameObservation:
    """Structured per-frame output produced by FrameParser."""

    phase: GamePhase
    round_num: int | None = None
    shop_open: bool = False
    ready_button_visible: bool = False
    left_overlay_open: bool = False
    gold: int | None = None
    shop_tier: int | None = None
    leaked_count: int = 0
    covenant_stacks: dict[str, int] | None = None
    opening_info: OpeningInfoResult | None = None
    strategy_name: str | None = None
    settlement_result: str | None = None
    settlement_round: int | None = None


def crop_roi(bgr: np.ndarray, roi: RoiBox) -> np.ndarray:
    h, w = bgr.shape[:2]
    x1, y1, x2, y2 = roi.to_pixels(w, h)
    return bgr[y1:y2, x1:x2]


class FrameParser:
    """Extracts Stronghold Protocol UI state from 16:9 PC screenshots."""

    def __init__(self, ocr: LocalOcrEngine | None = None) -> None:
        self.ocr = ocr or LocalOcrEngine()
        self.covenant_ocr_calls: int = 0
        self._last_round_crop: np.ndarray | None = None
        self._last_round_val: int | None = None
        self._last_spectate_crop: np.ndarray | None = None
        self._last_spectate_val: bool | None = None
        self._last_ret_btn_crop: np.ndarray | None = None
        self._last_ret_btn_val: bool | None = None
        self._last_jd_crop: np.ndarray | None = None
        self._last_jd_val: bool | None = None
        self._last_ready_crop: np.ndarray | None = None
        self._last_ready_val: bool | None = None
        self._last_status_crop: np.ndarray | None = None
        self._last_status_is_combat: bool | None = None
        self._last_scoreboard_crop: np.ndarray | None = None
        self._last_scoreboard_val: bool | None = None
        self._last_strategy_crop: np.ndarray | None = None
        self._last_strategy_val: str | None = None
        self._last_gold_crop: np.ndarray | None = None
        self._last_gold_val: int | None = None
        self._last_boss_crop: np.ndarray | None = None
        self._last_boss_val: bool | None = None
        self._last_opening_sig: np.ndarray | None = None
        self._last_opening_val: OpeningInfoResult | None = None

    # ------------------------------------------------------------------
    # Fast OpenCV/HSV pre-filters (< 2 ms)
    # ------------------------------------------------------------------
    def has_round_hud(self, bgr: np.ndarray) -> bool:
        """Detect in-match HUD via cyan round square OR theme-independent red top-left exit icon."""
        crop = crop_roi(bgr, DEFAULT_ROIS["round_num_box"])
        if crop.size > 0:
            hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
            cyan = (hsv[:, :, 0] >= 78) & (hsv[:, :, 0] <= 108) & (hsv[:, :, 1] >= 100) & (hsv[:, :, 2] >= 120)
            if float(np.mean(cyan)) > 0.22:
                return True

        # Fallback for non-cyan UI themes (e.g. Ursus): top-left red exit icon
        h, w = bgr.shape[:2]
        ey1, ey2 = int(round(32 * h / 1440.0)), int(round(140 * h / 1440.0))
        ex1, ex2 = int(round(45 * w / 2560.0)), int(round(155 * w / 2560.0))
        exit_patch = bgr[ey1:ey2, ex1:ex2]
        if exit_patch.size > 0:
            ehsv = cv2.cvtColor(exit_patch, cv2.COLOR_BGR2HSV)
            red = ((ehsv[:, :, 0] <= 10) | (ehsv[:, :, 0] >= 168)) & (ehsv[:, :, 1] >= 110) & (ehsv[:, :, 2] >= 90)
            if float(np.mean(red)) > 0.02:
                return True
        return False

    def is_spectating(self, bgr: np.ndarray) -> bool:
        """Detect teammate spectating via bottom cyan bar or left #4 '返回战场' button."""
        # 1. Bottom-center cyan spectate bar (< 👁 Teammate#xxxx)
        bar = crop_roi(bgr, DEFAULT_ROIS["spectate_bottom_bar"])
        if bar.size > 0:
            hsv = cv2.cvtColor(bar, cv2.COLOR_BGR2HSV)
            cyan = (hsv[:, :, 0] >= 80) & (hsv[:, :, 0] <= 108) & (hsv[:, :, 1] >= 105) & (hsv[:, :, 2] >= 100)
            if float(np.mean(cyan)) > 0.24:
                small = cv2.resize(cv2.cvtColor(bar, cv2.COLOR_BGR2GRAY), (64, 16), interpolation=cv2.INTER_AREA)
                if self._last_spectate_crop is not None and self._last_spectate_val is not None:
                    if float(np.mean(np.abs(small.astype(np.float32) - self._last_spectate_crop.astype(np.float32)))) < 4.0:
                        return self._last_spectate_val
                txt = self.ocr.read_text(bar, use_det=False, min_score=0.3)
                # Must actually contain a player name (rejects blank blue/cyan ice tiles on snow maps!)
                has_name = bool(re.search(r"[\u4e00-\u9fffA-Za-z0-9#]{2,}", txt))
                val = has_name and ("自己" not in txt)
                self._last_spectate_crop = small
                self._last_spectate_val = val
                return val

        # 2. Bottom-left avatar #4 replaced by light-gray '返回战场' button
        ret_btn = crop_roi(bgr, DEFAULT_ROIS["return_battle_btn"])
        if ret_btn.size > 0:
            hsv = cv2.cvtColor(ret_btn, cv2.COLOR_BGR2HSV)
            gray_btn = (hsv[:, :, 1] < 38) & (hsv[:, :, 2] > 145) & (hsv[:, :, 2] < 245)
            if float(np.mean(gray_btn)) > 0.45:
                rh = ret_btn.shape[0]
                text_band = ret_btn[int(rh * 0.56):int(rh * 0.96), :]
                small = cv2.resize(cv2.cvtColor(text_band, cv2.COLOR_BGR2GRAY), (48, 16), interpolation=cv2.INTER_AREA)
                if self._last_ret_btn_crop is not None and self._last_ret_btn_val is not None:
                    if float(np.mean(np.abs(small.astype(np.float32) - self._last_ret_btn_crop.astype(np.float32)))) < 4.0:
                        return self._last_ret_btn_val
                txt = self.ocr.read_text(text_band, use_det=False, min_score=0.25)
                val = "返回" in txt or "战场" in txt
                self._last_ret_btn_crop = small
                self._last_ret_btn_val = val
                if val:
                    return True
        if self.is_team_scoreboard_open(bgr):
            return True
        return False

    def is_team_scoreboard_open(self, bgr: np.ndarray) -> bool:
        """Detect 4-player co-op Team Overview scoreboard via top-left '前往观战' badges."""
        h, w = bgr.shape[:2]
        x1 = int(round(35.0 * w / 2560.0))
        x2 = int(round(180.0 * w / 2560.0))
        for y1n, y2n in ((312.0, 360.0), (468.0, 516.0)):
            y1 = int(round(y1n * h / 1440.0))
            y2 = int(round(y2n * h / 1440.0))
            patch = bgr[y1:y2, x1:x2]
            if patch.size == 0:
                continue
            hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
            light_gray = (hsv[:, :, 1] < 40) & (hsv[:, :, 2] > 165)
            if float(np.mean(light_gray)) > 0.35:
                small = cv2.resize(cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY), (48, 16), interpolation=cv2.INTER_AREA)
                if self._last_scoreboard_crop is not None and self._last_scoreboard_val is not None:
                    if float(np.mean(np.abs(small.astype(np.float32) - self._last_scoreboard_crop.astype(np.float32)))) < 4.0:
                        if self._last_scoreboard_val:
                            return True
                        continue
                txt = self.ocr.read_text(patch, use_det=False, min_score=0.25)
                val = ("观战" in txt) or ("前往" in txt)
                self._last_scoreboard_crop = small
                self._last_scoreboard_val = val
                if val:
                    return True
        return False

    def is_joint_defense(self, bgr: np.ndarray) -> bool:
        """Detect joint defense phase via white '层数叠加已禁用' text below top center."""
        banner = crop_roi(bgr, DEFAULT_ROIS["joint_defense_banner"])
        if banner.size == 0:
            return False
        hsv = cv2.cvtColor(banner, cv2.COLOR_BGR2HSV)
        white = (hsv[:, :, 1] < 45) & (hsv[:, :, 2] > 205)
        white_ratio = float(np.mean(white))
        if not (0.008 <= white_ratio <= 0.25):
            return False
        small = cv2.resize(cv2.cvtColor(banner, cv2.COLOR_BGR2GRAY), (64, 16), interpolation=cv2.INTER_AREA)
        if self._last_jd_crop is not None and self._last_jd_val is not None:
            if float(np.mean(np.abs(small.astype(np.float32) - self._last_jd_crop.astype(np.float32)))) < 4.0:
                return self._last_jd_val
        txt = self.ocr.read_text(banner, use_det=False, min_score=0.30)
        val = any(k in txt for k in ("层数", "叠加", "已禁用", "禁用", "联防"))
        self._last_jd_crop = small
        self._last_jd_val = val
        return val

    def is_shop_open(self, bgr: np.ndarray) -> bool:
        """Detect open prep shop via dark pill background + bright yellow gold (◆ N)."""
        crop = crop_roi(bgr, DEFAULT_ROIS["gold_box"])
        if crop.size == 0:
            return False
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        dark_bg = hsv[:, :, 2] < 65
        yellow = (hsv[:, :, 0] >= 16) & (hsv[:, :, 0] <= 36) & (hsv[:, :, 1] >= 120) & (hsv[:, :, 2] >= 180)
        # Gold pill has dark navy/black interior (>=35%) + vivid yellow diamond/digits (>=5%)
        # This strictly rejects bright desert/sand map terrain during combat!
        return float(np.mean(dark_bg)) >= 0.35 and float(np.mean(yellow)) >= 0.05

    def is_ready_button_visible(self, bgr: np.ndarray) -> bool:
        """Detect top-right '准备就绪' or '取消准备' button using fast HSV gate + rec-only OCR."""
        crop = crop_roi(bgr, DEFAULT_ROIS["ready_button_box"])
        if crop.size == 0:
            return False
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        # Accept red/pink '准备就绪', light-gray '取消准备', or cyan-themed ready button
        red_pink = ((hsv[:, :, 0] <= 12) | (hsv[:, :, 0] >= 155)) & (hsv[:, :, 1] >= 100) & (hsv[:, :, 2] >= 120)
        light_gray = (hsv[:, :, 1] < 45) & (hsv[:, :, 2] > 155)
        cyan_btn = (hsv[:, :, 0] >= 75) & (hsv[:, :, 0] <= 108) & (hsv[:, :, 1] >= 100) & (hsv[:, :, 2] >= 140)
        is_red_btn = float(np.mean(red_pink)) >= 0.35
        is_gray_btn = float(np.mean(light_gray)) >= 0.30
        is_cyan_btn = float(np.mean(cyan_btn)) >= 0.28
        if not (is_red_btn or is_gray_btn or is_cyan_btn):
            return False
        small = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (48, 16), interpolation=cv2.INTER_AREA)
        if self._last_ready_crop is not None and self._last_ready_val is not None:
            if float(np.mean(np.abs(small.astype(np.float32) - self._last_ready_crop.astype(np.float32)))) < 4.0:
                return self._last_ready_val
        txt = self.ocr.read_text(crop, use_det=False, min_score=0.25)
        val = ("准备" in txt) or ("就绪" in txt) or ("取消" in txt)
        self._last_ready_crop = small
        self._last_ready_val = val
        return val

    def has_left_detail_overlay(self, bgr: np.ndarray) -> bool:
        """Fast <0.5ms check for operator detail overlay on left side (blue HP bar + dark bg)."""
        crop = crop_roi(bgr, DEFAULT_ROIS["left_detail_panel"])
        if crop.size == 0:
            return False
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        if float(np.mean(gray < 65)) < 0.45:
            return False
        # Operator detail card always has a solid horizontal cyan/blue HP bar around y=420..520
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        blue_bar = (hsv[:, :, 0] >= 90) & (hsv[:, :, 0] <= 118) & (hsv[:, :, 1] >= 120) & (hsv[:, :, 2] >= 150)
        return float(np.mean(blue_bar)) > 0.025

    def is_boss_combat(self, bgr: np.ndarray) -> bool:
        """Detect R9/R14/R15 Boss-stage combat via red Boss bar 'X/Y' counter (<0.2ms outside Boss)."""
        crop = crop_roi(bgr, DEFAULT_ROIS["boss_counter_box"])
        if crop.size == 0:
            return False
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        red_pink = (
            ((hsv[:, :, 0] <= 15) | (hsv[:, :, 0] >= 150))
            & (hsv[:, :, 1] >= 70)
            & (hsv[:, :, 2] >= 80)
        )
        if float(np.mean(red_pink)) < 0.04:
            return False
        small = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (48, 16), interpolation=cv2.INTER_AREA)
        if self._last_boss_crop is not None and self._last_boss_val is not None:
            if float(np.mean(np.abs(small.astype(np.float32) - self._last_boss_crop.astype(np.float32)))) < 4.0:
                return self._last_boss_val
        h, w = crop.shape[:2]
        val = False
        for sub in (crop, crop[:, int(w * 0.20):]):
            txt = self.ocr.read_text(sub, use_det=False, min_score=0.20)
            if re.search(r"\d+\s*/\s*\d+", txt):
                val = True
                break
        self._last_boss_crop = small
        self._last_boss_val = val
        return val

    def parse_in_match_mode_difficulty(self, bgr: np.ndarray) -> tuple[str | None, str | None]:
        """Read top-left in-match difficulty label once per match to auto-detect solo vs coop."""
        crop = crop_roi(bgr, DEFAULT_ROIS["in_match_difficulty_box"])
        if crop.size == 0:
            return None, None
        raw = self.ocr.read_text(crop, use_det=False, min_score=0.20)
        txt = re.sub(r"\s+", "", raw or "")
        if not txt:
            return None, None
        if "规程" in txt:
            m = re.search(r"规程等级\d+", txt)
            return "solo", (m.group(0) if m else txt)
        if "极速" in txt:
            return "solo", "极速模拟"
        diff = match_difficulty_name(txt)
        if diff:
            if diff in ("终极模拟", "绝境模拟", "险境模拟"):
                return "coop", diff
            return None, diff
        return None, None

    # ------------------------------------------------------------------
    # Targeted ROI parsers
    # ------------------------------------------------------------------
    def parse_round_num(self, bgr: np.ndarray) -> int | None:
        crop = crop_roi(bgr, DEFAULT_ROIS["round_num_box"])
        if crop.size == 0:
            return None
        gray_small = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (48, 32), interpolation=cv2.INTER_AREA)
        if self._last_round_crop is not None and self._last_round_val is not None:
            diff = float(np.mean(np.abs(gray_small.astype(np.float32) - self._last_round_crop.astype(np.float32))))
            if diff < 3.5:
                return self._last_round_val

        parsed: int | None = None
        items = self.ocr.read_items(crop, use_det=False)
        for item in items:
            if "?" in item.text or "？" in item.text:
                parsed = 15
                break
            val = self.ocr.parse_digits(item.text)
            if val is not None and 1 <= val <= 15:
                parsed = val
                break

        if parsed is None:
            # Fallback: fast rec-only on full header "回合 N" (never stall with use_det=True)
            hdr = crop_roi(bgr, DEFAULT_ROIS["round_header_box"])
            txt = self.ocr.read_text(hdr, use_det=False, min_score=0.3)
            if "?" in txt or "？" in txt:
                parsed = 15
            else:
                val = self.ocr.parse_digits(txt)
                if val is not None and 1 <= val <= 15:
                    parsed = val

        if parsed is not None:
            self._last_round_crop = gray_small
            self._last_round_val = parsed
        return parsed

    def parse_gold(self, bgr: np.ndarray) -> int | None:
        crop = crop_roi(bgr, DEFAULT_ROIS["gold_number_box"])
        if crop.size == 0:
            return None
        small = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (40, 20), interpolation=cv2.INTER_AREA)
        if self._last_gold_crop is not None:
            if float(np.mean(np.abs(small.astype(np.float32) - self._last_gold_crop.astype(np.float32)))) < 2.5:
                return self._last_gold_val

        val = self.ocr.read_int(
            crop, prefer_rec_only=True, allow_det_fallback=True, min_val=0, max_val=999
        )
        if val is None:
            # Fallback: isolate yellow pixels into high-contrast black-on-white
            hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
            mask = (
                (hsv[:, :, 0] >= 14)
                & (hsv[:, :, 0] <= 38)
                & (hsv[:, :, 1] >= 80)
                & (hsv[:, :, 2] >= 140)
            )
            bw = np.where(mask, 0, 255).astype(np.uint8)
            bw_pad = cv2.copyMakeBorder(bw, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255)
            val = self.ocr.read_int(
                bw_pad, prefer_rec_only=True, allow_det_fallback=False, min_val=0, max_val=999
            )
        self._last_gold_crop = small
        self._last_gold_val = val
        return val

    def _detect_upgrade_slot_bucket(self, bgr: np.ndarray) -> int | None:
        """Locate the '升级' card across the 3 possible slot counts (4, 5, 6)."""
        h, w = bgr.shape[:2]
        candidates: list[tuple[int, float]] = []
        for num_slots in (6, 5, 4):
            card_box = upgrade_card_box_for_slots(num_slots)
            x1, y1, x2, y2 = card_box.to_pixels(w, h)
            # Upper bright white 'LEVEL' area occupies y ~ 20%..60% of the upgrade card
            cy1 = y1 + int((y2 - y1) * 0.22)
            cy2 = y1 + int((y2 - y1) * 0.58)
            cx1 = x1 + int((x2 - x1) * 0.12)
            cx2 = x2 - int((x2 - x1) * 0.12)
            patch = bgr[cy1:cy2, cx1:cx2]
            if patch.size == 0:
                continue
            hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
            # Upgrade card center has bright low-saturation white/light-gray box
            bright_neutral = (hsv[:, :, 1] < 55) & (hsv[:, :, 2] > 165)
            score = float(np.mean(bright_neutral))
            candidates.append((num_slots, score))

        candidates.sort(key=lambda pair: pair[1], reverse=True)
        if not candidates or candidates[0][1] < 0.22:
            return None

        # Verify top candidate has '升级' or 'LE' text (or clear separation)
        best_slots, best_score = candidates[0]
        if len(candidates) >= 2 and best_score - candidates[1][1] < 0.10:
            for num_slots, sc in candidates:
                if sc < 0.20:
                    continue
                card_crop = crop_roi(bgr, upgrade_card_box_for_slots(num_slots))
                txt = self.ocr.read_text(card_crop, use_det=False, min_score=0.3)
                if any(k in txt.upper() for k in ("升级", "LEVEL", "LEUEL", "MAX")):
                    return num_slots
        return best_slots

    def parse_shop_tier(self, bgr: np.ndarray) -> int | None:
        """Detect shop tier 1..6 via upgrade card X-bucket + Roman numeral stroke geometry."""
        num_slots = self._detect_upgrade_slot_bucket(bgr)
        if num_slots is None:
            return None
        if num_slots == 4:
            return 1

        # Extract the Roman numeral stroke region inside the white LEVEL square
        h, w = bgr.shape[:2]
        scale_x = w / 2560.0
        scale_y = h / 1440.0
        x_right = 2212.0 * scale_x
        stride = 290.0 * scale_x
        card_x2 = int(round(x_right - num_slots * stride - 12.0 * scale_x))
        card_x1 = int(round(card_x2 - 205.0 * scale_x))
        ry1 = int(round(1168.0 * scale_y))
        ry2 = int(round(1242.0 * scale_y))
        rx1 = int(round(card_x1 + 48.0 * scale_x))
        rx2 = int(round(card_x2 - 48.0 * scale_x))
        sub = bgr[max(0, ry1):min(h, ry2), max(0, rx1):min(w, rx2)]
        if sub.size == 0:
            return None

        gray = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY)
        _, bw = cv2.threshold(gray, 95, 255, cv2.THRESH_BINARY_INV)
        num_cc, _, stats, _ = cv2.connectedComponentsWithStats(bw)

        min_h = max(8, int(round(18 * scale_y)))
        min_area = max(25, int(round(80 * scale_x * scale_y)))
        strokes: list[tuple[int, float]] = []  # (left_x, normalized_width_at_2560)
        for k in range(1, num_cc):
            sh = int(stats[k, cv2.CC_STAT_HEIGHT])
            sa = int(stats[k, cv2.CC_STAT_AREA])
            sw = int(stats[k, cv2.CC_STAT_WIDTH])
            sl = int(stats[k, cv2.CC_STAT_LEFT])
            if sh >= min_h and sa >= min_area and sw < int(round(60 * scale_x)):
                strokes.append((sl, sw / max(scale_x, 1e-6)))
        strokes.sort(key=lambda item: item[0])

        if num_slots == 5:
            if len(strokes) == 2:
                return 2
            if len(strokes) >= 3:
                return 3
            return None

        # num_slots == 6 -> Tier 4 (IV), Tier 5 (V), or Tier 6 (VI)
        if len(strokes) == 2:
            # 'V' consists of two wide diagonal strokes (width ~20px at 2560)
            if all(sw >= 15.5 for _, sw in strokes):
                return 5
            return None
        if len(strokes) >= 3:
            left_w = strokes[0][1]
            right_w = strokes[-1][1]
            if left_w + 2.5 < right_w:
                return 4  # IV: thin I on left, wide V stroke on right
            if right_w + 2.5 < left_w:
                return 6  # VI: wide V stroke on left, thin I on right
        return None

    def parse_leak_count(self, bgr: np.ndarray) -> int:
        """Read orange '🏃 × N' leak count below top-center X/Y during normal combat."""
        crop = crop_roi(bgr, DEFAULT_ROIS["leak_badge_box"])
        if crop.size == 0:
            return 0
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        orange = (hsv[:, :, 0] >= 5) & (hsv[:, :, 0] <= 25) & (hsv[:, :, 1] >= 115) & (hsv[:, :, 2] >= 135)
        area_scale = (bgr.shape[0] * bgr.shape[1]) / (2560.0 * 1440.0)
        orange_count = int(np.count_nonzero(orange))
        if orange_count < int(160 * area_scale):
            return 0

        # Fast rec-only without det fallback (~15ms, never stalls on fiery combat VFX)
        val = self.ocr.read_int(
            crop, prefer_rec_only=True, allow_det_fallback=False, min_val=1, max_val=99
        )
        if val is None:
            h, w = crop.shape[:2]
            right_mask = orange[:, int(w * 0.45):]
            bw = np.where(right_mask, 0, 255).astype(np.uint8)
            bw_pad = cv2.copyMakeBorder(bw, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
            val = self.ocr.read_int(
                bw_pad, prefer_rec_only=True, allow_det_fallback=False, min_val=1, max_val=99
            )
        return val or 0

    def parse_top_covenants(self, bgr: np.ndarray) -> dict[str, int]:
        """Parse up to 7 visible top-bar covenant names paired with stack counts above them."""
        h, w = bgr.shape[:2]
        x1, y1, x2, y2 = DEFAULT_ROIS["top_covenants_strip"].to_pixels(w, h)
        crop = bgr[y1:y2, x1:x2]
        if crop.size == 0:
            return {}
        ch = y2 - y1
        self.covenant_ocr_calls += 1
        items = self.ocr.read_items(crop, use_det=True, max_height=105)
        if not items:
            return {}

        scale_x = w / 2560.0
        max_dx = 58.0 * scale_x
        num_y_min = 0.52 * ch
        num_y_max = 0.72 * ch
        label_y_min = 0.65 * ch

        names: list[tuple[float, float, str]] = []
        numbers: list[tuple[float, float, int]] = []
        for it in items:
            if it.score < 0.45 or not it.text:
                continue
            # Stack counts sit strictly in the lower circle rim band (0.52..0.72 of strip)
            if re.fullmatch(r"[0-9Oo○。]+", it.text.strip()):
                if num_y_min <= it.cy <= num_y_max:
                    val = self.ocr.parse_digits(it.text)
                    if val is not None and 0 <= val <= 9999:
                        numbers.append((it.cx, it.cy, val))
                continue
            if it.cy >= label_y_min:
                cov = match_covenant_name(it.text, pool=ALL_COVENANTS)
                if cov is not None:
                    names.append((it.cx, it.cy, cov))

        names.sort(key=lambda entry: entry[0])
        result: dict[str, int] = {}
        ny1 = max(0, y1 + int(ch * 0.51))
        ny2 = min(h, y1 + int(ch * 0.71))
        for nx, ny, cov in names[:7]:
            if cov in NON_STACKING_COVENANTS:
                continue
            best_num: int | None = None
            best_dist = max_dx
            for vx, vy, val in numbers:
                if vy >= ny + 6.0 * (h / 1440.0):
                    continue
                dx = abs(vx - nx)
                if dx <= best_dist:
                    best_dist = dx
                    best_num = val
            if best_num is None and ny2 > ny1:
                # Tight rec-only fallback directly above label (recovers glowing single/double digits)
                nx1 = max(0, int(round(x1 + nx - 44.0 * scale_x)))
                nx2 = min(w, int(round(x1 + nx + 44.0 * scale_x)))
                if nx2 > nx1:
                    nc = bgr[ny1:ny2, nx1:nx2]
                    nhsv = cv2.cvtColor(nc, cv2.COLOR_BGR2HSV)
                    white_ratio = float(np.mean((nhsv[:, :, 1] < 85) & (nhsv[:, :, 2] > 195)))
                    v_p97 = float(np.percentile(nhsv[:, :, 2], 97))
                    # Unlit dim-gray '0' circles have white_ratio <= 0.008 & v_p97 <= 186;
                    # skip OCR so dim '0' never misreads as '6' while keeping all lit digits!
                    if white_ratio < 0.020 or v_p97 < 210.0:
                        best_num = 0
                    else:
                        raw_txt = self.ocr.read_text(nc, use_det=False, min_score=0.20).strip()
                        if raw_txt and re.fullmatch(r"[0-9Oo○。]+", raw_txt):
                            val = self.ocr.parse_digits(raw_txt)
                            if val is not None and 0 <= val <= 9999:
                                best_num = val
            if best_num is not None:
                result[cov] = best_num
        return result

    def _detect_solo_opening_bar_y(self, hsv: np.ndarray) -> float | None:
        """Detect solo 1/3 selected core-card bright cyan bottom bar and return 1440-baseline Y."""
        h, w = hsv.shape[:2]
        bright_cyan = (
            (hsv[:, :, 0] >= 72)
            & (hsv[:, :, 0] <= 102)
            & (hsv[:, :, 1] >= 140)
            & (hsv[:, :, 2] >= 200)
        )
        y1 = max(0, int(round(220.0 * h / 1440.0)))
        y2 = min(h, int(round(1150.0 * h / 1440.0)))
        if y2 <= y1:
            return None

        best_peak = 0.0
        best_y_bar: float | None = None
        for x1_2560, x2_2560 in ((165.0, 925.0), (935.0, 1695.0)):
            x1 = max(0, int(round(x1_2560 * w / 2560.0)))
            x2 = min(w, int(round(x2_2560 * w / 2560.0)))
            if x2 <= x1:
                continue
            row_frac = np.mean(bright_cyan[y1:y2, x1:x2], axis=1)
            if row_frac.size == 0:
                continue
            peak = float(np.max(row_frac))
            if peak > 0.68 and peak > best_peak:
                ys = np.where(row_frac > 0.68)[0]
                if ys.size > 0:
                    best_peak = peak
                    best_y_bar = float((ys[0] + ys[-1]) / 2.0 + y1) * (1440.0 / float(h))
        return best_y_bar

    def parse_opening_info(self, bgr: np.ndarray) -> OpeningInfoResult:
        """Parse 1/3 opening screen: difficulty, boss, and 26 covenant circles (co-op & solo)."""
        res = OpeningInfoResult()
        h, w = bgr.shape[:2]
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        glow_mask = (hsv[:, :, 0] >= 70) & (hsv[:, :, 0] <= 105) & (hsv[:, :, 1] >= 120) & (hsv[:, :, 2] >= 140)
        bright_cyan = (hsv[:, :, 0] >= 72) & (hsv[:, :, 0] <= 102) & (hsv[:, :, 1] >= 140) & (hsv[:, :, 2] >= 200)

        # Fast left-panel thumbnail signature cache (0 OCR calls on unchanged solo/co-op frames)
        px1, px2 = int(round(w * 0.05)), int(round(w * 0.67))
        py1, py2 = int(round(h * 0.14)), int(round(h * 0.98))
        panel_gray = cv2.cvtColor(bgr[py1:py2, px1:px2], cv2.COLOR_BGR2GRAY)
        panel_cyan = bright_cyan[py1:py2, px1:px2].astype(np.uint8) * 255
        sig_gray = cv2.resize(panel_gray, (96, 54), interpolation=cv2.INTER_AREA)
        sig_cyan = cv2.resize(panel_cyan, (96, 54), interpolation=cv2.INTER_AREA)
        opening_sig = np.vstack((sig_gray, sig_cyan))
        if self._last_opening_sig is not None and self._last_opening_val is not None:
            sig_diff = float(
                np.mean(np.abs(opening_sig.astype(np.float32) - self._last_opening_sig.astype(np.float32)))
            )
            if sig_diff < 2.5:
                return self._last_opening_val.clone()

        y_bar = self._detect_solo_opening_bar_y(hsv)
        if y_bar is not None:
            res.mode = "solo"
            res.is_selectable_core = True
            slots = solo_opening_covenant_slots(y_bar)
            row_specs: tuple[tuple[int, str], ...] = ((0, "core"), (1, "core"), (2, "extra"), (3, "extra"))
        else:
            slots = opening_covenant_slots()
            # Fast guard (<1ms): reject scrolled Ban frames before running any OCR!
            row0_glows = []
            for s in slots[:10]:
                x1, y1, x2, y2 = s.circle_roi.to_pixels(w, h)
                row0_glows.append(float(np.mean(glow_mask[y1:y2, x1:x2])))
            if sum(1 for g in row0_glows if g > 0.25) < 4:
                self._last_opening_sig = opening_sig
                self._last_opening_val = res.clone()
                return res
            res.mode = "coop"
            res.is_selectable_core = False
            row_specs = ((0, "core"), (1, "extra"), (2, "extra"))

        diff_crop = crop_roi(bgr, DEFAULT_ROIS["difficulty_badge"])
        diff_txt = self.ocr.read_text(diff_crop, use_det=False, min_score=0.35)
        diff = match_difficulty_name(diff_txt)
        if not diff:
            diff_txt = self.ocr.read_text(diff_crop, min_score=0.35)
            diff = match_difficulty_name(diff_txt)
        if diff:
            res.difficulty = diff
            if diff.startswith("规程") or diff == "极速模拟":
                res.mode = "solo"

        boss_crop = crop_roi(bgr, DEFAULT_ROIS["opening_boss_name"])
        boss_items = self.ocr.read_items(boss_crop, use_det=True, max_height=145)
        valid_boss = [it for it in boss_items if it.text and it.score >= 0.4]
        if valid_boss:
            line_h = max(1.0, boss_crop.shape[0] * 0.42)
            valid_boss.sort(key=lambda it: (int(it.cy // line_h), it.cx))
            res.boss_name = re.sub(r"\s+", "", "".join(it.text for it in valid_boss))

        # Batch OCR per visible row strip and pair by X center
        scale_x = w / 2560.0
        max_dx = 75.0 * scale_x
        row_strip_x1 = int(round(140.0 * scale_x))
        row_strip_x2 = int(round(1720.0 * scale_x))
        vp_top = int(round(190.0 * h / 1440.0))
        min_lbl_h = max(8, int(round(18.0 * h / 1440.0)))

        visible_count: dict[str, int] = {"core": 0, "extra": 0}
        seen_names: dict[str, set[str]] = {"core": set(), "extra": set()}
        resolved_pairs: dict[str, list[tuple[str, bool]]] = {"core": [], "extra": []}
        unresolved_actives: dict[str, list[bool]] = {"core": [], "extra": []}

        for r_idx, row_type in row_specs:
            raw_row_slots = [s for s in slots if s.row_index == r_idx]
            row_slots = []
            for s in raw_row_slots:
                _, cy1, _, cy2 = s.circle_roi.to_pixels(w, h)
                _, ly1, _, ly2 = s.label_roi.to_pixels(w, h)
                if cy1 >= vp_top and cy2 <= h and (min(h, ly2) - ly1) >= min_lbl_h:
                    row_slots.append(s)
            if not row_slots:
                continue

            ly1 = row_slots[0].label_roi.to_pixels(w, h)[1]
            ly2 = min(h, row_slots[0].label_roi.to_pixels(w, h)[3])
            strip = bgr[ly1:ly2, row_strip_x1:row_strip_x2]
            ocr_items = self.ocr.read_items(strip, use_det=True)
            pool = CORE_COVENANTS if row_type == "core" else EXTRA_COVENANTS

            for slot in row_slots:
                visible_count[row_type] += 1
                cx1, cy1, cx2, cy2 = slot.circle_roi.to_pixels(w, h)
                slot_cx = (cx1 + cx2) / 2.0
                is_active = float(np.mean(glow_mask[cy1:cy2, cx1:cx2])) > 0.20

                # Match closest OCR label in the row strip
                cov: str | None = None
                best_dx = max_dx
                for it in ocr_items:
                    if it.score < 0.35 or not it.text:
                        continue
                    item_cx = row_strip_x1 + it.cx
                    dx = abs(item_cx - slot_cx)
                    if dx <= best_dx:
                        cand = match_covenant_name(it.text, pool=pool)
                        if cand is not None:
                            best_dx = dx
                            cov = cand

                # Fallback to tight single-label crop only if strip missed it
                if cov is None:
                    lbl_txt = self.ocr.read_text(crop_roi(bgr, slot.label_roi), use_det=False, min_score=0.25)
                    cov = match_covenant_name(lbl_txt, pool=pool)

                if cov is None:
                    unresolved_actives[row_type].append(is_active)
                    continue
                if cov not in seen_names[row_type]:
                    seen_names[row_type].add(cov)
                    resolved_pairs[row_type].append((cov, is_active))

        # Exact single-slot set-complement recovery (handles cursor occlusion or 1-char '炎' over glow)
        for row_type, pool, expected_total in (
            ("core", CORE_COVENANTS, 10),
            ("extra", EXTRA_COVENANTS, 16),
        ):
            if visible_count[row_type] == expected_total and len(unresolved_actives[row_type]) == 1:
                remaining = [c for c in pool if c not in seen_names[row_type]]
                if len(remaining) == 1:
                    seen_names[row_type].add(remaining[0])
                    resolved_pairs[row_type].append((remaining[0], unresolved_actives[row_type][0]))

        for row_type in ("core", "extra"):
            for cov, is_active in resolved_pairs[row_type]:
                if is_active:
                    res.opening_covenants.append(cov)
                elif row_type == "core":
                    res.banned_core_covenants.append(cov)
                else:
                    res.banned_extra_covenants.append(cov)

        self._last_opening_sig = opening_sig
        self._last_opening_val = res.clone()
        return res.clone()

    def parse_strategy_name(self, bgr: np.ndarray) -> str | None:
        """Read currently selected strategy name from right panel on 2/3 screen."""
        crop = crop_roi(bgr, DEFAULT_ROIS["strategy_name_box"])
        if crop.size == 0:
            return None
        small = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (64, 24), interpolation=cv2.INTER_AREA)
        if self._last_strategy_crop is not None:
            if float(np.mean(np.abs(small.astype(np.float32) - self._last_strategy_crop.astype(np.float32)))) < 3.5:
                return self._last_strategy_val

        found: str | None = None
        fast_txt = self.ocr.read_text(crop, use_det=False, min_score=0.35).strip()
        if (
            fast_txt
            and not any(noise in fast_txt.upper() for noise in ("TEAM", "INTRO", "ID", "初始", "生命"))
            and re.search(r"[\u4e00-\u9fff]", fast_txt)
        ):
            found = fast_txt
        else:
            items = self.ocr.read_items(crop, use_det=True)
            for it in items:
                if it.score < 0.55:
                    continue
                txt = it.text.strip()
                if not txt or any(noise in txt.upper() for noise in ("TEAM", "INTRO", "ID", "初始", "生命")):
                    continue
                if re.search(r"[\u4e00-\u9fff]", txt):
                    found = txt
                    break
        self._last_strategy_crop = small
        self._last_strategy_val = found
        return found

    def parse_settlement(self, bgr: np.ndarray) -> tuple[str | None, int | None]:
        """Detect settlement screens (personal 2287 or team 2290) and return (result, round)."""
        title1 = self.ocr.read_text(
            crop_roi(bgr, DEFAULT_ROIS["settlement_title_box"]), use_det=False, min_score=0.35
        )
        result: str | None = None
        if "模拟完成" in title1:
            result = "win"
        elif "模拟失败" in title1 or "模拟结束" in title1:
            result = "loss"

        if result is not None:
            rnd_crop = crop_roi(bgr, DEFAULT_ROIS["settlement_round_box"])
            final_round = self.ocr.read_int(rnd_crop, prefer_rec_only=True, min_val=1, max_val=20)
            return result, final_round

        title2 = self.ocr.read_text(
            crop_roi(bgr, DEFAULT_ROIS["settlement_team_title_box"]), use_det=False, min_score=0.35
        )
        if "模拟完成" in title2:
            return "win", None
        if "模拟失败" in title2 or "模拟结束" in title2:
            return "loss", None
        return None, None

    # ------------------------------------------------------------------
    # Unified frame observation entry point
    # ------------------------------------------------------------------
    def observe_frame(
        self,
        bgr: np.ndarray,
        *,
        need_opening_info: bool = True,
        need_gold: bool = True,
        read_covenants: bool = False,
        current_shop_tier: int = 1,
        is_solo: bool = False,
    ) -> FrameObservation:
        """Classify phase and extract only the metrics needed for that phase."""
        if bgr is None or bgr.size == 0:
            return FrameObservation(phase=GamePhase.IDLE)

        # Always isolate teammate spectating first in co-op (works across all teammate UI themes!)
        if not is_solo and self.is_spectating(bgr):
            return FrameObservation(phase=GamePhase.SPECTATING)

        if self.has_round_hud(bgr):
            shop_open = self.is_shop_open(bgr)
            if not is_solo and not shop_open and self.is_joint_defense(bgr):
                return FrameObservation(phase=GamePhase.JOINT_DEFENSE)

            round_num = self.parse_round_num(bgr)
            ready_visible = self.is_ready_button_visible(bgr)
            if shop_open or ready_visible:
                left_overlay = self.has_left_detail_overlay(bgr)
                gold = self.parse_gold(bgr) if (shop_open and need_gold) else None
                tier = (
                    self.parse_shop_tier(bgr)
                    if (shop_open and not left_overlay and current_shop_tier < 6)
                    else None
                )
                stacks = self.parse_top_covenants(bgr) if read_covenants else None
                return FrameObservation(
                    phase=GamePhase.PREP,
                    round_num=round_num,
                    shop_open=shop_open,
                    ready_button_visible=ready_visible,
                    left_overlay_open=left_overlay,
                    gold=gold,
                    shop_tier=tier,
                    covenant_stacks=stacks,
                )

            # Check top_center_status right half (strictly around 'X/Y' digits, right of icon)
            status_crop = crop_roi(bgr, DEFAULT_ROIS["top_center_status"])
            sh, sw = status_crop.shape[:2]
            xy_crop = status_crop[int(sh * 0.18):int(sh * 0.82), int(sw * 0.42):int(sw * 0.92)]
            status_small = cv2.resize(cv2.cvtColor(xy_crop, cv2.COLOR_BGR2GRAY), (48, 16), interpolation=cv2.INTER_AREA)

            def _is_combat_text(txt: str) -> bool:
                if any(k in txt for k in ("休", "息", "整")):
                    return False
                return bool(re.search(r"\d+\s*/\s*\d+", txt) or re.fullmatch(r"[0-9/lI|]{2,7}", txt.strip()))

            is_combat = False
            if self._last_status_crop is not None and self._last_status_is_combat is not None:
                if float(np.mean(np.abs(status_small.astype(np.float32) - self._last_status_crop.astype(np.float32)))) < 3.5:
                    is_combat = self._last_status_is_combat
                else:
                    status_txt = self.ocr.read_text(xy_crop, use_det=False, min_score=0.25)
                    is_combat = _is_combat_text(status_txt)
                    self._last_status_crop = status_small
                    self._last_status_is_combat = is_combat
            else:
                status_txt = self.ocr.read_text(xy_crop, use_det=False, min_score=0.25)
                is_combat = _is_combat_text(status_txt)
                self._last_status_crop = status_small
                self._last_status_is_combat = is_combat

            if is_combat:
                leaks = (
                    self.parse_leak_count(bgr)
                    if (round_num is None or round_num <= 13)
                    else 0
                )
                stacks = self.parse_top_covenants(bgr) if read_covenants else None
                return FrameObservation(
                    phase=GamePhase.COMBAT,
                    round_num=round_num,
                    leaked_count=leaks,
                    covenant_stacks=stacks,
                )

            if self.is_boss_combat(bgr):
                stacks = self.parse_top_covenants(bgr) if read_covenants else None
                return FrameObservation(
                    phase=GamePhase.COMBAT,
                    round_num=round_num,
                    leaked_count=0,
                    covenant_stacks=stacks,
                )

            return FrameObservation(phase=GamePhase.IDLE, round_num=round_num)

        # Out-of-battle screens: Opening 1/3, 2/3, 3/3 or Settlement (fast rec-only!)
        step_txt = self.ocr.read_text(
            crop_roi(bgr, DEFAULT_ROIS["opening_step_banner"]), use_det=False, min_score=0.35
        )
        if "1/3" in step_txt or "确认本局" in step_txt:
            info = self.parse_opening_info(bgr) if need_opening_info else None
            return FrameObservation(phase=GamePhase.OPENING_INFO, opening_info=info)
        if "2/3" in step_txt or "选择策略" in step_txt:
            strat = self.parse_strategy_name(bgr)
            return FrameObservation(phase=GamePhase.OPENING_STRATEGY, strategy_name=strat)
        if "3/3" in step_txt or "自选编队" in step_txt:
            return FrameObservation(phase=GamePhase.OPENING_SQUAD)

        s_res, s_rnd = self.parse_settlement(bgr)
        if s_res is not None:
            return FrameObservation(
                phase=GamePhase.SETTLEMENT,
                settlement_result=s_res,
                settlement_round=s_rnd,
            )

        return FrameObservation(phase=GamePhase.IDLE)
