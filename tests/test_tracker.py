"""Unit tests for MatchTracker state machine invariants and event-triggered OCR."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from stronghold_stats.tracker import MatchTracker
from stronghold_stats.vision import (
    FrameObservation,
    GamePhase,
    OpeningInfoResult,
)


class _StubCovenantParser:
    """Lightweight parser stub that counts deferred parse_top_covenants calls."""

    def __init__(self, responses: list[dict[str, int]]) -> None:
        self._responses = list(responses)
        self.calls: int = 0

    def parse_top_covenants(self, _bgr: np.ndarray) -> dict[str, int]:
        self.calls += 1
        if self._responses:
            return self._responses.pop(0)
        return {}


def test_match_tracker_isolation_boss_exclusion_and_upgrades(tmp_path: Path):
    tracker = MatchTracker(snapshots_dir=tmp_path / "snaps", match_id="synth_001")
    dummy_frame = np.full((360, 640, 3), 80, dtype=np.uint8)

    # 1/3 opening
    tracker.process_observation(
        FrameObservation(
            phase=GamePhase.OPENING_INFO,
            opening_info=OpeningInfoResult(
                difficulty="终极模拟",
                boss_name="假想敌：茧",
                opening_covenants=[
                    "萨尔贡",
                    "维多利亚",
                    "谢拉格",
                    "阿戈尔",
                    "伊比利亚",
                    "精准",
                    "灵巧",
                    "远见",
                    "投资人",
                    "突袭",
                    "调和",
                    "独行",
                ],
                banned_core_covenants=["炎", "叙拉古", "卡西米尔", "乌萨斯", "莱塔尼亚"],
                banned_extra_covenants=["迅捷", "坚守", "助力", "奇迹", "不屈"],
            ),
        ),
        timestamp="2026-12-06T12:00:00",
    )

    # 2/3 strategy browsing: first hover '余', then confirm '坚雷'
    tracker.process_observation(
        FrameObservation(phase=GamePhase.OPENING_STRATEGY, strategy_name="余")
    )
    tracker.process_observation(
        FrameObservation(phase=GamePhase.OPENING_STRATEGY, strategy_name="坚雷")
    )
    tracker.process_observation(FrameObservation(phase=GamePhase.OPENING_SQUAD))

    # R1 PREP: starting gold rolls up from leftover 1G -> 11G before spending down to 8G
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=1, shop_open=True, gold=1, shop_tier=1, covenant_stacks={"精准": 2}),
        frame_bgr=dummy_frame,
    )
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=1, shop_open=True, gold=11, shop_tier=1),
        frame_bgr=dummy_frame,
    )
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=1, shop_open=True, gold=8, shop_tier=1),
        frame_bgr=dummy_frame,
    )
    # Later income spike after spending must NOT overwrite locked starting_gold
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=1, shop_open=True, gold=15, shop_tier=1),
        frame_bgr=dummy_frame,
    )

    # Spectate teammate in prep -> must NOT pollute gold/stacks
    tracker.process_observation(
        FrameObservation(phase=GamePhase.SPECTATING, round_num=1, gold=99, covenant_stacks={"阿戈尔": 300})
    )

    # R1 COMBAT: flushes R1 pre-battle snapshot; leak 2 confirmed over 2 frames
    tracker.process_observation(FrameObservation(phase=GamePhase.COMBAT, round_num=1, leaked_count=2))
    tracker.process_observation(FrameObservation(phase=GamePhase.COMBAT, round_num=1, leaked_count=2))

    # Joint defense -> strictly ignored
    tracker.process_observation(FrameObservation(phase=GamePhase.JOINT_DEFENSE, round_num=1, leaked_count=9))

    # Advance to R2 (needs 2 confirming frames), upgrade to tier 2 (2 confirming frames)
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=2, shop_open=True, gold=5, shop_tier=1),
        frame_bgr=dummy_frame,
    )
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=2, shop_open=True, gold=5, shop_tier=2),
        frame_bgr=dummy_frame,
    )
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=2, shop_open=True, gold=1, shop_tier=2, covenant_stacks={"精准": 10}),
        frame_bgr=dummy_frame,
    )

    # Skip R2 combat directly into R3 prep (2 confirming frames) -> must flush R2 snapshot on round advance!
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=3, shop_open=True, gold=6, shop_tier=2),
        frame_bgr=dummy_frame,
    )
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=3, shop_open=True, gold=6, shop_tier=2),
        frame_bgr=dummy_frame,
    )

    # Jump to R14 Boss combat (simulate progression -> R14 leaks must NOT be counted!)
    tracker._current_round = 14
    tracker.process_observation(FrameObservation(phase=GamePhase.COMBAT, round_num=14, leaked_count=5, covenant_stacks={"精准": 250}))
    tracker.process_observation(FrameObservation(phase=GamePhase.COMBAT, round_num=14, leaked_count=5))

    # Settlement
    done = tracker.process_observation(
        FrameObservation(phase=GamePhase.SETTLEMENT, settlement_result="win", settlement_round=15),
        timestamp="2026-12-06T12:45:00",
    )
    assert done is not None
    assert done.strategy == "坚雷"
    assert done.boss_name == "假想敌：茧"
    assert len(done.banned_core_covenants) == 5
    assert len(done.banned_extra_covenants) == 5
    assert done.result == "win"
    assert done.final_round == 15
    assert done.primary_covenant == "精准"

    r1 = next(r for r in done.rounds if r.round_num == 1)
    assert r1.starting_gold == 11
    assert r1.refresh_count == 0
    assert r1.leaked_count == 2
    assert r1.snapshot_path == "synth_001/r01.webp"
    assert (tmp_path / "snaps" / "synth_001" / "r01.webp").is_file()
    assert "阿戈尔" not in r1.covenant_stacks

    r2 = next(r for r in done.rounds if r.round_num == 2)
    assert r2.upgraded_to_tier == 2
    assert r2.shop_tier == 2
    assert r2.snapshot_path == "synth_001/r02.webp"
    assert (tmp_path / "snaps" / "synth_001" / "r02.webp").is_file()

    r14 = next(r for r in done.rounds if r.round_num == 14)
    assert r14.leaked_count == 0


def test_event_triggered_deferred_covenant_ocr_frequency(tmp_path: Path):
    stub = _StubCovenantParser(
        responses=[
            {"精准": 10},       # R1 prep-end
            {"精准": 40},       # R2 prep-end
            {"精准": 65},       # Final combat before settlement
        ]
    )
    tracker = MatchTracker(parser=stub, snapshots_dir=tmp_path / "snaps", match_id="deferred_001")
    dummy_frame = np.full((360, 640, 3), 90, dtype=np.uint8)

    # 10 frames of R1 PREP -> 0 OCR calls during PREP
    for _ in range(10):
        tracker.process_observation(
            FrameObservation(phase=GamePhase.PREP, round_num=1, shop_open=True, gold=4, shop_tier=1),
            frame_bgr=dummy_frame,
            run_deferred_ocr=True,
        )
    assert stub.calls == 0

    # 5 frames of R1 COMBAT -> exactly 1 OCR call on transition into COMBAT
    for _ in range(5):
        tracker.process_observation(
            FrameObservation(phase=GamePhase.COMBAT, round_num=1),
            frame_bgr=dummy_frame,
            run_deferred_ocr=True,
        )
    assert stub.calls == 1

    # 8 frames of R2 PREP (2 confirming frames to advance round + 6 steady frames) -> still 1 call
    for _ in range(8):
        tracker.process_observation(
            FrameObservation(phase=GamePhase.PREP, round_num=2, shop_open=True, gold=5, shop_tier=1),
            frame_bgr=dummy_frame,
            run_deferred_ocr=True,
        )
    assert stub.calls == 1

    # 4 frames of R2 COMBAT -> 2nd call on R2 prep-end
    for _ in range(4):
        tracker.process_observation(
            FrameObservation(phase=GamePhase.COMBAT, round_num=2),
            frame_bgr=dummy_frame,
            run_deferred_ocr=True,
        )
    assert stub.calls == 2

    # Settlement -> 3rd call (final combat frame)
    done = tracker.process_observation(
        FrameObservation(phase=GamePhase.SETTLEMENT, settlement_result="win", settlement_round=2),
        run_deferred_ocr=True,
    )
    assert done is not None
    assert stub.calls == 3
    r1 = next(r for r in done.rounds if r.round_num == 1)
    r2 = next(r for r in done.rounds if r.round_num == 2)
    assert r1.covenant_stacks == {"精准": 10}
    assert r2.covenant_stacks == {"精准": 65}
    assert done.final_covenants == {"精准": 65}


def test_pending_snapshot_not_overwritten_on_round_advance_confirm_frame(tmp_path: Path):
    import cv2

    tracker = MatchTracker(snapshots_dir=tmp_path / "snaps", match_id="snap_guard_001")
    frame_r14 = np.full((180, 320, 3), 40, dtype=np.uint8)   # dark gray = R14 board
    frame_r15 = np.full((180, 320, 3), 210, dtype=np.uint8)  # bright gray = R15 empty board

    # Establish R14 prep with frame_r14
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=14, shop_open=True, gold=13, shop_tier=5),
        frame_bgr=frame_r14,
    )
    # Jump straight into R15 prep (2 confirming frames of frame_r15)
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=15, shop_open=True, gold=11, shop_tier=5),
        frame_bgr=frame_r15,
    )
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=15, shop_open=True, gold=11, shop_tier=5),
        frame_bgr=frame_r15,
    )

    r14_path = tmp_path / "snaps" / "snap_guard_001" / "r14.webp"
    assert r14_path.is_file()
    saved_r14 = cv2.imdecode(np.fromfile(str(r14_path), dtype=np.uint8), cv2.IMREAD_COLOR)
    # Must be dark frame_r14 (~40), NOT bright frame_r15 (~210)!
    assert float(np.mean(saved_r14)) < 80.0

    # Settlement misread '4' must never shrink final_round below observed R15!
    done = tracker.finalize(result="win", final_round=4)
    assert done is not None
    assert done.final_round == 15


def test_solo_opening_group_switch_locks_final_selection(tmp_path: Path):
    tracker = MatchTracker(snapshots_dir=tmp_path / "snaps", match_id="solo_switch_001")

    extra_active = [
        "精准",
        "迅捷",
        "灵巧",
        "投资人",
        "突袭",
        "调和",
        "协防干员",
        "独行",
        "绝技",
        "聚合",
        "奥术",
    ]
    extra_banned = ["坚守", "助力", "远见", "奇迹", "不屈"]
    group_left = ["卡西米尔", "谢拉格", "维多利亚", "阿戈尔", "伊比利亚"]
    group_right = ["萨尔贡", "叙拉古", "乌萨斯", "莱塔尼亚", "炎"]

    # Initially right group is selected (left group banned)
    tracker.process_observation(
        FrameObservation(
            phase=GamePhase.OPENING_INFO,
            opening_info=OpeningInfoResult(
                difficulty="规程等级18",
                boss_name="阿利斯泰尔，帝国余晖",
                opening_covenants=group_right + extra_active,
                banned_core_covenants=group_left,
                banned_extra_covenants=extra_banned,
                mode="solo",
                is_selectable_core=True,
            ),
        ),
        timestamp="2026-12-07T18:00:00",
    )

    # Player switches to left group before clicking ready (right group banned)
    tracker.process_observation(
        FrameObservation(
            phase=GamePhase.OPENING_INFO,
            opening_info=OpeningInfoResult(
                difficulty="规程等级18",
                boss_name="阿利斯泰尔，帝国余晖",
                opening_covenants=group_left + extra_active,
                banned_core_covenants=group_right,
                banned_extra_covenants=extra_banned,
                mode="solo",
                is_selectable_core=True,
            ),
        ),
        timestamp="2026-12-07T18:00:05",
    )

    # Scrolled incomplete frame must NOT wipe out already-captured core/extra bans
    tracker.process_observation(
        FrameObservation(
            phase=GamePhase.OPENING_INFO,
            opening_info=OpeningInfoResult(
                difficulty="规程等级18",
                boss_name="阿利斯泰尔，帝国余晖",
                opening_covenants=[],
                banned_core_covenants=[],
                banned_extra_covenants=[],
                mode="solo",
                is_selectable_core=True,
            ),
        ),
        timestamp="2026-12-07T18:00:08",
    )

    # Transition to 2/3 strategy selection locks the final solo selection
    tracker.process_observation(
        FrameObservation(phase=GamePhase.OPENING_STRATEGY, strategy_name="坚雷"),
        timestamp="2026-12-07T18:00:12",
    )
    assert tracker._opening_locked is True
    assert tracker._opening_is_solo is False

    done = tracker.finalize(result="win", final_round=15, ended_at="2026-12-07T18:40:00")
    assert done is not None
    assert done.mode == "solo"
    assert done.difficulty == "规程等级18"
    assert done.boss_name == "阿利斯泰尔，帝国余晖"
    assert set(done.banned_core_covenants) == set(group_right)
    assert set(done.banned_extra_covenants) == set(extra_banned)
    assert set(done.opening_covenants) == set(group_left + extra_active)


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
def test_solo_opening_process_frame_live_group_switch(tmp_path: Path):
    tracker = MatchTracker(snapshots_dir=tmp_path / "snaps", match_id="solo_live_switch")
    right_img = cv2.imdecode(np.fromfile(str(SOLO_OPENING_RIGHT), dtype=np.uint8), cv2.IMREAD_COLOR)
    left_img = cv2.imdecode(np.fromfile(str(SOLO_OPENING_LEFT), dtype=np.uint8), cv2.IMREAD_COLOR)

    tracker.process_frame(right_img, timestamp="2026-12-07T18:00:00")
    tracker.process_frame(left_img, timestamp="2026-12-07T18:00:11")
    tracker.process_observation(
        FrameObservation(phase=GamePhase.OPENING_STRATEGY, strategy_name="坚雷"),
        timestamp="2026-12-07T18:00:15",
    )

    done = tracker.finalize(result="win", final_round=15, ended_at="2026-12-07T18:45:00")
    assert done is not None
    assert done.mode == "solo"
    assert done.difficulty == "规程等级18"
    assert done.boss_name == "阿利斯泰尔，帝国余晖"
    assert set(done.banned_core_covenants) == {"萨尔贡", "叙拉古", "乌萨斯", "莱塔尼亚", "炎"}
    assert set(done.banned_extra_covenants) == {"坚守", "助力", "远见", "奇迹", "不屈"}
    assert len(done.opening_covenants) == 16


def test_pending_snapshot_not_overwritten_by_loading_frame_without_ready_button(tmp_path: Path):
    tracker = MatchTracker(snapshots_dir=tmp_path / "snaps", match_id="loading_guard_001")
    intact_r5 = np.full((180, 320, 3), 40, dtype=np.uint8)
    empty_loading_r5 = np.full((180, 320, 3), 220, dtype=np.uint8)
    fallback_r6 = np.full((180, 320, 3), 180, dtype=np.uint8)

    # R5 PREP with ready button visible (intact board), then '> > LOADING...' without ready button
    tracker.process_observation(
        FrameObservation(
            phase=GamePhase.PREP,
            round_num=5,
            shop_open=True,
            ready_button_visible=True,
            gold=10,
            shop_tier=4,
        ),
        frame_bgr=intact_r5,
    )
    tracker.process_observation(
        FrameObservation(
            phase=GamePhase.PREP,
            round_num=5,
            shop_open=True,
            ready_button_visible=False,
            gold=0,
            shop_tier=4,
        ),
        frame_bgr=empty_loading_r5,
    )
    tracker.process_observation(FrameObservation(phase=GamePhase.COMBAT, round_num=5))

    r5_path = tmp_path / "snaps" / "loading_guard_001" / "r05.webp"
    assert r5_path.is_file()
    saved_r5 = cv2.imdecode(np.fromfile(str(r5_path), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert float(np.mean(saved_r5)) < 80.0

    # Advance to R6 PREP (2 confirming frames) with only fallback frames (ready_button_visible=False)
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=6, shop_open=True, ready_button_visible=False, gold=9),
        frame_bgr=fallback_r6,
    )
    tracker.process_observation(
        FrameObservation(phase=GamePhase.PREP, round_num=6, shop_open=True, ready_button_visible=False, gold=9),
        frame_bgr=fallback_r6,
    )
    tracker.process_observation(FrameObservation(phase=GamePhase.COMBAT, round_num=6))

    r6_path = tmp_path / "snaps" / "loading_guard_001" / "r06.webp"
    assert r6_path.is_file()
    saved_r6 = cv2.imdecode(np.fromfile(str(r6_path), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert float(np.mean(saved_r6)) > 140.0
