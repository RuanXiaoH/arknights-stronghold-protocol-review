"""Unit tests for tools/live_watch.py KillAuditCollector and Boss-bar X/Y parsing."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import cv2
import numpy as np
import pytest

from stronghold_stats.models import MatchRecord, RoundRecord
from stronghold_stats.vision import FrameObservation, FrameParser, GamePhase

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_R14_BOSS = ROOT / "samples" / "session_20261206_124804" / "1990_auto_1fps_133031_712.png"


def _load_live_watch_module():
    spec = importlib.util.spec_from_file_location("live_watch", ROOT / "tools" / "live_watch.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_kill_audit_collector_summary_and_joint_defense():
    mod = _load_live_watch_module()
    collector = mod.KillAuditCollector()

    # Populate locked totals directly + verify joint defense counting
    collector.normal_round_totals = {1: 5, 2: 6, 3: 9, 4: 9}
    collector.boss_round_totals = {14: 73, 15: 169}
    dummy = np.zeros((100, 100, 3), dtype=np.uint8)
    collector.observe(dummy, FrameObservation(phase=GamePhase.JOINT_DEFENSE), 4, parser=None)
    collector.observe(dummy, FrameObservation(phase=GamePhase.JOINT_DEFENSE), 4, parser=None)
    collector.observe(dummy, FrameObservation(phase=GamePhase.JOINT_DEFENSE), 6, parser=None)

    match = MatchRecord(
        match_id="m1",
        started_at="2026-12-07 15:00:00",
        kill_count=100,
        rounds=[
            RoundRecord(round_num=1, leaked_count=0),
            RoundRecord(round_num=4, leaked_count=2),
            RoundRecord(round_num=14, leaked_count=5),  # excluded from R1..R13 leaks
        ],
    )
    summary = collector.build_summary(match)
    assert summary["normal_enemy_total"] == 29
    assert summary["total_leaked_r1_13"] == 2
    assert summary["estimated_normal_kills"] == 27
    assert summary["boss_enemy_total"] == 242
    assert summary["joint_defense_rounds"] == {4: 2, 6: 1}
    assert summary["delta_vs_normal"] == 73
    assert summary["delta_vs_normal_plus_boss"] == 100 - (27 + 242)


@pytest.mark.skipif(not SAMPLE_R14_BOSS.is_file(), reason="Real R14 Boss sample frame not present")
def test_kill_audit_reads_real_r14_boss_bar_total():
    mod = _load_live_watch_module()
    collector = mod.KillAuditCollector()
    parser = FrameParser()
    bgr = cv2.imdecode(np.fromfile(str(SAMPLE_R14_BOSS), dtype=np.uint8), cv2.IMREAD_COLOR)
    obs = FrameObservation(phase=GamePhase.IDLE)

    # Confirm 2-frame lock reads Y == 73 from '42/73' on R14 Boss frame
    collector.observe(bgr, obs, current_round=14, parser=parser)
    collector.observe(bgr, obs, current_round=14, parser=parser)
    assert collector.boss_round_totals.get(14) == 73


def test_live_watch_default_interval():
    mod = _load_live_watch_module()
    parser = mod.build_arg_parser()
    default_args = parser.parse_args([])
    assert default_args.interval == pytest.approx(0.5)
    custom_args = parser.parse_args(["--interval", "0.3"])
    assert custom_args.interval == pytest.approx(0.3)
