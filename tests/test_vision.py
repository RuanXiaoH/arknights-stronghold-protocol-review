"""Unit tests for Stronghold Protocol vision ROIs, dictionaries, and live sample spot checks."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from stronghold_stats.vision import (
    CORE_COVENANTS,
    EXTRA_COVENANTS,
    FrameParser,
    GamePhase,
    RoiBox,
    match_covenant_name,
    match_difficulty_name,
    opening_covenant_slots,
    shop_slot_count_for_tier,
    shop_slot_portrait_boxes,
    solo_opening_covenant_slots,
)

SAMPLE_SESSION = Path(__file__).resolve().parents[1] / "samples" / "session_20261206_124804"


def test_roi_box_to_pixels_clamping():
    box = RoiBox(0.5, 0.25, 0.25, 0.5)
    assert box.to_pixels(1920, 1080) == (960, 270, 1440, 810)
    assert RoiBox(-0.1, 0.9, 0.5, 0.5).to_pixels(100, 100) == (0, 90, 40, 100)


def test_covenant_and_difficulty_matching():
    assert match_covenant_name("精准") == "精准"
    assert match_covenant_name("协防千员") == "协防干员"
    assert match_covenant_name("萨尔页") == "萨尔贡"
    assert match_covenant_name("迅使") == "迅捷"
    assert match_covenant_name("炎", pool=CORE_COVENANTS) == "炎"
    assert match_covenant_name("投盗人", pool=EXTRA_COVENANTS) == "投资人"
    assert match_covenant_name("惠术", pool=EXTRA_COVENANTS) == "奥术"
    assert match_covenant_name("远贝", pool=EXTRA_COVENANTS) == "远见"
    assert match_covenant_name("不屌", pool=EXTRA_COVENANTS) == "不屈"
    assert match_covenant_name("无关文字", pool=EXTRA_COVENANTS) is None
    assert match_difficulty_name("终极模拟") == "终极模拟"
    assert match_difficulty_name("规程等级18") == "规程等级18"
    assert match_difficulty_name("规程等级18.") == "规程等级18"
    assert match_difficulty_name("极速模拟") == "极速模拟"


def test_opening_and_shop_geometry():
    slots = opening_covenant_slots()
    assert len(slots) == 26
    assert sum(1 for s in slots if s.row_type == "core") == 10
    assert sum(1 for s in slots if s.row_type == "extra") == 16

    solo_slots_770 = solo_opening_covenant_slots(770.0)
    solo_slots_820 = solo_opening_covenant_slots(820.0)
    assert len(solo_slots_770) == 26
    assert sum(1 for s in solo_slots_770 if s.row_type == "core") == 10
    assert sum(1 for s in solo_slots_770 if s.row_type == "extra") == 16
    assert solo_slots_820[0].circle_roi.y > solo_slots_770[0].circle_roi.y
    assert abs((solo_slots_820[0].circle_roi.y - solo_slots_770[0].circle_roi.y) * 1440.0 - 50.0) < 0.01

    assert shop_slot_count_for_tier(1) == 4
    assert shop_slot_count_for_tier(2) == 5
    assert shop_slot_count_for_tier(3) == 5
    assert shop_slot_count_for_tier(4) == 6
    assert shop_slot_count_for_tier(6) == 6

    boxes_t4 = shop_slot_portrait_boxes(4)
    assert len(boxes_t4) == 6
    # Strictly left-to-right ordered and strictly above bottom frost overlay
    for idx in range(len(boxes_t4) - 1):
        assert boxes_t4[idx].x < boxes_t4[idx + 1].x
    for b in boxes_t4:
        assert b.y + b.h < 1330.0 / 1440.0


@pytest.mark.skipif(not (SAMPLE_SESSION / "manifest.json").is_file(), reason="Real sample session not present")
def test_real_sample_spot_checks():
    manifest = json.loads((SAMPLE_SESSION / "manifest.json").read_text(encoding="utf-8"))["samples"]

    def load(idx: int) -> np.ndarray:
        return cv2.imdecode(
            np.fromfile(str(SAMPLE_SESSION / manifest[idx - 1]["file"]), dtype=np.uint8),
            cv2.IMREAD_COLOR,
        )

    parser = FrameParser()

    # 1/3 opening screen: 5 core bans + 5 extra bans + difficulty + boss
    obs24 = parser.observe_frame(load(24))
    assert obs24.phase == GamePhase.OPENING_INFO
    assert obs24.opening_info is not None and obs24.opening_info.is_complete
    assert obs24.opening_info.difficulty == "终极模拟"
    assert obs24.opening_info.boss_name == "假想敌：茧"
    assert set(obs24.opening_info.banned_core_covenants) == {
        "炎",
        "叙拉古",
        "卡西米尔",
        "乌萨斯",
        "莱塔尼亚",
    }
    assert set(obs24.opening_info.banned_extra_covenants) == {
        "迅捷",
        "坚守",
        "助力",
        "奇迹",
        "不屈",
    }

    # 2/3 strategy selection
    obs60 = parser.observe_frame(load(60))
    assert obs60.phase == GamePhase.OPENING_STRATEGY
    assert obs60.strategy_name == "坚雷"

    # R1 & R2 prep shop gold + tier
    obs91 = parser.observe_frame(load(91))
    assert obs91.phase == GamePhase.PREP
    assert obs91.round_num == 1
    assert obs91.gold == 4
    assert obs91.shop_tier == 1

    obs213 = parser.observe_frame(load(213))
    assert obs213.phase == GamePhase.PREP
    assert obs213.round_num == 3
    assert obs213.shop_tier == 2

    # R4 & R6 leaks
    obs359 = parser.observe_frame(load(359))
    assert obs359.phase == GamePhase.COMBAT
    assert obs359.round_num == 4
    assert obs359.leaked_count == 2

    obs611 = parser.observe_frame(load(611))
    assert obs611.phase == GamePhase.COMBAT
    assert obs611.round_num == 6
    assert obs611.leaked_count == 4

    # Sequential single-digit leak transition 8 -> 9 on same parser instance must never be masked
    obs618 = parser.observe_frame(load(618))
    obs619 = parser.observe_frame(load(619))
    assert obs618.phase == GamePhase.COMBAT and obs618.leaked_count == 8
    assert obs619.phase == GamePhase.COMBAT and obs619.leaked_count == 9

    # R5 starting gold '8' regression check
    assert parser.parse_gold(load(409)) == 8

    # Glowing single-digit covenant stack recovery (R4 灵巧 >= 6) and non-stacking exclusion
    r4_covs = parser.parse_top_covenants(load(359))
    assert r4_covs.get("灵巧", 0) >= 6
    assert "独行" not in r4_covs and "协防干员" not in r4_covs

    # Spectating & joint defense strictly isolated
    assert parser.observe_frame(load(369)).phase == GamePhase.SPECTATING
    assert parser.observe_frame(load(2279)).phase == GamePhase.SPECTATING
    assert parser.observe_frame(load(179)).phase == GamePhase.JOINT_DEFENSE
    assert parser.observe_frame(load(1131)).phase == GamePhase.JOINT_DEFENSE

    # Boss combat frame (R14 42/73) -> COMBAT with 0 leaks; R15 panoramic ('返回战场') -> SPECTATING
    obs1990 = parser.observe_frame(load(1990))
    assert obs1990.phase == GamePhase.COMBAT
    assert obs1990.leaked_count == 0
    assert parser.observe_frame(load(2230)).phase == GamePhase.SPECTATING

    # Settlement screen
    obs2287 = parser.observe_frame(load(2287))
    assert obs2287.phase == GamePhase.SETTLEMENT
    assert obs2287.settlement_result == "win"
    assert obs2287.settlement_round == 15


LIVE_SNAP_DIR = Path(__file__).resolve().parents[1] / "data" / "snapshots" / "match_20261207_151516"


@pytest.mark.skipif(not (LIVE_SNAP_DIR / "r07.webp").is_file(), reason="Live test snapshots not present")
def test_dim_zero_covenant_gate_on_live_snapshots():
    parser = FrameParser()

    def load_webp(name: str) -> np.ndarray:
        return cv2.imdecode(np.fromfile(str(LIVE_SNAP_DIR / name), dtype=np.uint8), cv2.IMREAD_COLOR)

    cov7 = parser.parse_top_covenants(load_webp("r07.webp"))
    assert cov7.get("灵巧") == 37
    assert cov7.get("精准") == 26
    assert cov7.get("奥术") == 25
    assert cov7.get("聚合", 0) == 0

    cov8 = parser.parse_top_covenants(load_webp("r08.webp"))
    assert cov8.get("精准") == 61
    assert cov8.get("灵巧") == 51
    assert cov8.get("奥术") == 35
    assert cov8.get("远见") == 33
    assert cov8.get("助力", 0) == 0


def test_ice_map_blank_cyan_not_spectating():
    parser = FrameParser()
    # Solid cyan ice-map pixels in spectate_bottom_bar with NO text must NOT trigger spectating
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    # BGR for cyan (H~90, S=255, V=200) -> B=200, G=200, R=0
    img[600:660, 480:800] = (200, 200, 0)
    assert parser.is_spectating(img) is False


SOLO_SNAP = Path(__file__).resolve().parents[1] / "data" / "snapshots" / "match_20261207_163148" / "r01.webp"


@pytest.mark.skipif(
    not (SOLO_SNAP.is_file() and (LIVE_SNAP_DIR / "r01.webp").is_file()),
    reason="Live solo/coop snapshots not present",
)
def test_parse_in_match_mode_difficulty_on_live_snapshots():
    parser = FrameParser()
    solo_img = cv2.imdecode(np.fromfile(str(SOLO_SNAP), dtype=np.uint8), cv2.IMREAD_COLOR)
    coop_img = cv2.imdecode(np.fromfile(str(LIVE_SNAP_DIR / "r01.webp"), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert parser.parse_in_match_mode_difficulty(solo_img) == ("solo", "规程等级17")
    assert parser.parse_in_match_mode_difficulty(coop_img) == ("coop", "终极模拟")


SOLO_OPENING_RIGHT = Path(
    r"samples\screenshots\media_1796636210874_ae5c9a2a.jpg"
)
SOLO_OPENING_LEFT = Path(
    r"samples\screenshots\media_1796636222885_23de416e.jpg"
)


@pytest.mark.skipif(
    not (SOLO_OPENING_RIGHT.is_file() and SOLO_OPENING_LEFT.is_file()),
    reason="Real solo opening screenshots not present",
)
def test_solo_opening_info_both_groups():
    parser = FrameParser()
    right_img = cv2.imdecode(np.fromfile(str(SOLO_OPENING_RIGHT), dtype=np.uint8), cv2.IMREAD_COLOR)
    left_img = cv2.imdecode(np.fromfile(str(SOLO_OPENING_LEFT), dtype=np.uint8), cv2.IMREAD_COLOR)

    # Frame 1: right core group selected
    obs_right = parser.observe_frame(right_img)
    assert obs_right.phase == GamePhase.OPENING_INFO
    info_r = obs_right.opening_info
    assert info_r is not None and info_r.is_complete
    assert info_r.mode == "solo"
    assert info_r.is_selectable_core is True
    assert info_r.difficulty == "规程等级18"
    assert info_r.boss_name == "阿利斯泰尔，帝国余晖"
    assert set(info_r.banned_core_covenants) == {"卡西米尔", "谢拉格", "维多利亚", "阿戈尔", "伊比利亚"}
    assert set(info_r.banned_extra_covenants) == {"坚守", "助力", "远见", "奇迹", "不屈"}
    assert "炎" in info_r.opening_covenants
    assert len(info_r.opening_covenants) == 16

    # Frame 2 on SAME parser instance: switch to left core group (verifies cache invalidates!)
    obs_left = parser.observe_frame(left_img)
    assert obs_left.phase == GamePhase.OPENING_INFO
    info_l = obs_left.opening_info
    assert info_l is not None and info_l.is_complete
    assert info_l.mode == "solo"
    assert info_l.is_selectable_core is True
    assert info_l.difficulty == "规程等级18"
    assert info_l.boss_name == "阿利斯泰尔，帝国余晖"
    assert set(info_l.banned_core_covenants) == {"萨尔贡", "叙拉古", "乌萨斯", "莱塔尼亚", "炎"}
    assert set(info_l.banned_extra_covenants) == {"坚守", "助力", "远见", "奇迹", "不屈"}
    assert len(info_l.opening_covenants) == 16

    # Simulate unscrolled (scroll=0) shift: move scrollable left panel down by +20px on 1024x576
    shifted = left_img.copy()
    shift_px = 20
    panel_top = 78
    shifted[panel_top + shift_px :, 50:700] = left_img[panel_top:-shift_px, 50:700]
    shifted[panel_top : panel_top + shift_px, 50:700] = left_img[panel_top : panel_top + 1, 50:700]
    obs_shifted = parser.observe_frame(shifted)
    assert obs_shifted.phase == GamePhase.OPENING_INFO
    info_s = obs_shifted.opening_info
    assert info_s is not None and info_s.is_complete
    assert set(info_s.banned_core_covenants) == {"萨尔贡", "叙拉古", "乌萨斯", "莱塔尼亚", "炎"}
    assert set(info_s.banned_extra_covenants) == {"坚守", "助力", "远见", "奇迹", "不屈"}
    assert len(info_s.opening_covenants) == 16


@pytest.mark.skipif(
    not ((LIVE_SNAP_DIR / "r04.webp").is_file() and (SOLO_SNAP.parent / "r09.webp").is_file()),
    reason="Live ready/loading test snapshots not present",
)
def test_ready_button_detection_on_live_snapshots():
    parser = FrameParser()

    def load_img(path: Path) -> np.ndarray:
        return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)

    # Red '✓ 准备就绪' and light-gray '✕ 取消准备' frames must report ready_button_visible=True
    for p in (
        SOLO_SNAP.parent / "r07.webp",
        SOLO_SNAP.parent / "r10.webp",
        LIVE_SNAP_DIR / "r07.webp",
        LIVE_SNAP_DIR / "r04.webp",
        LIVE_SNAP_DIR / "r15.webp",
    ):
        obs = parser.observe_frame(
            load_img(p),
            need_opening_info=False,
            need_gold=False,
            read_covenants=False,
            is_solo=(p.parent == SOLO_SNAP.parent),
        )
        assert obs.phase == GamePhase.PREP, f"Expected PREP on {p}"
        assert obs.ready_button_visible is True, f"Expected ready_button_visible=True on {p}"

    # '> > LOADING...' empty/despawning transition frames must report ready_button_visible=False
    for p in (
        SOLO_SNAP.parent / "r09.webp",
        SOLO_SNAP.parent / "r12.webp",
        SOLO_SNAP.parent / "r15.webp",
        LIVE_SNAP_DIR / "r05.webp",
        LIVE_SNAP_DIR / "r11.webp",
    ):
        obs = parser.observe_frame(
            load_img(p),
            need_opening_info=False,
            need_gold=False,
            read_covenants=False,
            is_solo=(p.parent == SOLO_SNAP.parent),
        )
        assert obs.ready_button_visible is False, f"Expected ready_button_visible=False on {p}"
