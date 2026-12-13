"""Finite state machine tracking a full Stronghold Protocol match from frames."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

from stronghold_stats.capture import save_snapshot_webp
from stronghold_stats.models import MatchRecord, RoundRecord
from stronghold_stats.vision.parser import (
    FrameObservation,
    FrameParser,
    GamePhase,
)


class MatchTracker:
    """Tracks opening bans, strategy, per-round tempo/leaks/stacks, and pre-battle snapshots."""

    STARTING_GOLD_WINDOW_SAMPLES: int = 12

    def __init__(
        self,
        parser: FrameParser | None = None,
        *,
        snapshots_dir: Path | None = None,
        match_id: str | None = None,
        mode: str = "coop",
    ) -> None:
        self.parser = parser or FrameParser()
        self.snapshots_dir = Path(snapshots_dir) if snapshots_dir else None
        self._fixed_match_id = match_id
        self._default_mode = mode
        self.phase_counts: Counter[str] = Counter()
        self._reset_state()

    def _reset_state(self) -> None:
        self._active: bool = False
        self._match: MatchRecord | None = None
        self._rounds: dict[int, RoundRecord] = {}
        self._opening_locked: bool = False
        self._opening_is_solo: bool = False
        self._opening_core_active: list[str] = []
        self._opening_extra_active: list[str] = []
        self._mode_locked: bool = False
        self._detected_mode: str = ""
        self._candidate_strategy: str = ""
        self._last_phase: GamePhase = GamePhase.IDLE
        self._current_round: int = 0
        self._pending_round_candidate: int | None = None
        self._pending_round_streak: int = 0

        self._current_shop_tier: int = 1
        self._pending_tier_candidate: int | None = None
        self._pending_tier_streak: int = 0

        self._starting_gold_locked: set[int] = set()
        self._starting_gold_samples: dict[int, int] = {}

        self._leak_confirm_round: int = 0
        self._leak_confirm_val: int = 0
        self._leak_confirm_streak: int = 0

        self._pending_snapshot: np.ndarray | None = None
        self._pending_snapshot_round: int = 0
        self._pending_snapshot_needs_ocr: bool = False
        self._pending_snapshot_has_ready: bool = False
        self._snapshot_saved_rounds: set[int] = set()
        self._covenant_read_rounds: set[int] = set()
        self._covenant_retry_counts: dict[int, int] = {}

        self._last_combat_frame: np.ndarray | None = None
        self._last_combat_round: int = 0
        self._last_combat_needs_ocr: bool = False

    def _ensure_match(self, timestamp: str | None) -> MatchRecord:
        if self._match is None:
            ts_str = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if "T" in ts_str:
                ts_str = ts_str.replace("T", " ")[:19]
            mid = self._fixed_match_id or f"match_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            self._match = MatchRecord(
                match_id=mid,
                started_at=ts_str,
                mode=self._default_mode,
                is_demo=False,
            )
            self._active = True
        return self._match

    def _get_or_create_round(self, round_num: int) -> RoundRecord:
        if round_num not in self._rounds:
            self._rounds[round_num] = RoundRecord(
                round_num=round_num,
                shop_tier=self._current_shop_tier,
            )
        return self._rounds[round_num]

    def _save_round_snapshot(self, round_num: int, bgr: np.ndarray) -> None:
        if (
            self.snapshots_dir is None
            or self._match is None
            or round_num in self._snapshot_saved_rounds
        ):
            return
        rel = f"{self._match.match_id}/r{round_num:02d}.webp"
        out_path = self.snapshots_dir / rel
        save_snapshot_webp(bgr, out_path, max_width=1280, quality=80)
        rnd = self._get_or_create_round(round_num)
        rnd.snapshot_path = rel
        self._snapshot_saved_rounds.add(round_num)

    def _flush_prep_end(self, round_num: int) -> None:
        """Save pre-battle WebP snapshot and run one-shot covenant OCR on the last clean prep frame."""
        if (
            self._match is None
            or self._pending_snapshot is None
            or self._pending_snapshot_round != round_num
        ):
            return
        frame = self._pending_snapshot
        needs_ocr = self._pending_snapshot_needs_ocr
        self._pending_snapshot = None
        self._pending_snapshot_round = 0
        self._pending_snapshot_needs_ocr = False
        self._pending_snapshot_has_ready = False

        rnd = self._get_or_create_round(round_num)
        self._save_round_snapshot(round_num, frame)
        if needs_ocr and round_num not in self._covenant_read_rounds:
            stacks = self.parser.parse_top_covenants(frame)
            self._merge_covenant_stacks(rnd, stacks)
            if stacks:
                self._covenant_read_rounds.add(round_num)

    def _flush_final_combat(self) -> None:
        """Run one final covenant OCR on the last own combat frame right before settlement."""
        frame = self._last_combat_frame
        rnum = self._last_combat_round
        needs_ocr = self._last_combat_needs_ocr
        self._last_combat_frame = None
        self._last_combat_round = 0
        self._last_combat_needs_ocr = False

        if self._match is None or frame is None or rnum <= 0 or not needs_ocr:
            return
        stacks = self.parser.parse_top_covenants(frame)
        self._merge_covenant_stacks(self._get_or_create_round(rnum), stacks)

    def _update_round_number(self, observed_round: int | None) -> int:
        if observed_round is None or not (1 <= observed_round <= 15):
            return self._current_round

        if self._current_round == 0:
            self._current_round = observed_round
            self._pending_round_candidate = None
            self._pending_round_streak = 0
            return self._current_round

        if observed_round == self._current_round:
            self._pending_round_candidate = None
            self._pending_round_streak = 0
            return self._current_round

        # Only allow forward progression (ignore transient backward OCR glitches)
        if observed_round > self._current_round and observed_round <= self._current_round + 2:
            if self._pending_round_candidate == observed_round:
                self._pending_round_streak += 1
            else:
                self._pending_round_candidate = observed_round
                self._pending_round_streak = 1

            # Require 2 confirming frames to advance round (prevents single-frame OCR misreads)
            if self._pending_round_streak >= 2:
                # Flush previous round's pre-battle snapshot & covenants if combat was skipped/missed
                if self._current_round > 0:
                    self._flush_prep_end(self._current_round)
                self._current_round = observed_round
                self._pending_round_candidate = None
                self._pending_round_streak = 0
                self._leak_confirm_streak = 0
                self._last_combat_frame = None
                self._last_combat_round = 0
                self._last_combat_needs_ocr = False
        return self._current_round

    def _merge_covenant_stacks(self, rnd: RoundRecord, stacks: dict[str, int] | None) -> None:
        if not stacks:
            return
        for name, val in stacks.items():
            prev = rnd.covenant_stacks.get(name)
            # Filter impossible single-frame OCR spikes (> +450 in one step unless starting > 0)
            if prev is not None and val > prev + 450:
                continue
            if prev is None or val >= prev:
                rnd.covenant_stacks[name] = val

    def process_frame(
        self,
        bgr: np.ndarray,
        *,
        timestamp: str | None = None,
        frame_index: int = 0,
    ) -> MatchRecord | None:
        """Parse one raw BGR frame and feed the observation into the match state machine."""
        need_gold = (
            self._current_round == 0
            or self._current_round not in self._starting_gold_locked
            or self._last_phase != GamePhase.PREP
        )
        obs = self.parser.observe_frame(
            bgr,
            need_opening_info=(not self._opening_locked) or self._opening_is_solo,
            need_gold=need_gold,
            read_covenants=False,
            current_shop_tier=self._current_shop_tier,
            is_solo=(self._detected_mode == "solo"),
        )
        return self.process_observation(
            obs,
            frame_bgr=bgr,
            timestamp=timestamp,
            run_deferred_ocr=True,
        )

    def process_observation(
        self,
        obs: FrameObservation,
        *,
        frame_bgr: np.ndarray | None = None,
        timestamp: str | None = None,
        run_deferred_ocr: bool = False,
    ) -> MatchRecord | None:
        """Advance state machine using a structured FrameObservation."""
        self.phase_counts[obs.phase.value] += 1

        # Strict isolation for teammate spectating and joint defense
        if obs.phase in (GamePhase.SPECTATING, GamePhase.JOINT_DEFENSE):
            self._last_phase = obs.phase
            return None

        if obs.phase == GamePhase.OPENING_INFO:
            match = self._ensure_match(timestamp)
            if obs.opening_info is not None:
                info = obs.opening_info
                if info.difficulty:
                    match.difficulty = info.difficulty
                if info.boss_name:
                    match.boss_name = info.boss_name
                if info.mode:
                    match.mode = info.mode
                    self._detected_mode = info.mode
                    self._mode_locked = True
                if info.is_selectable_core:
                    self._opening_is_solo = True
                    updated = False
                    if info.has_complete_core:
                        self._opening_core_active = list(info.core_active_covenants)
                        match.banned_core_covenants = list(info.banned_core_covenants)
                        updated = True
                    if info.has_complete_extra:
                        self._opening_extra_active = list(info.extra_active_covenants)
                        match.banned_extra_covenants = list(info.banned_extra_covenants)
                        updated = True
                    if updated:
                        match.opening_covenants = self._opening_core_active + self._opening_extra_active
                    elif info.is_complete:
                        match.opening_covenants = list(info.opening_covenants)
                        match.banned_core_covenants = list(info.banned_core_covenants)
                        match.banned_extra_covenants = list(info.banned_extra_covenants)
                elif not self._opening_locked and info.is_complete:
                    match.opening_covenants = list(info.opening_covenants)
                    match.banned_core_covenants = list(info.banned_core_covenants)
                    match.banned_extra_covenants = list(info.banned_extra_covenants)
                    self._opening_locked = True
            self._last_phase = obs.phase
            return None

        if obs.phase == GamePhase.OPENING_STRATEGY:
            self._ensure_match(timestamp)
            if self._opening_is_solo:
                self._opening_is_solo = False
                self._opening_locked = True
            if obs.strategy_name:
                self._candidate_strategy = obs.strategy_name
            self._last_phase = obs.phase
            return None

        if obs.phase == GamePhase.OPENING_SQUAD:
            match = self._ensure_match(timestamp)
            if self._opening_is_solo:
                self._opening_is_solo = False
                self._opening_locked = True
            if self._candidate_strategy:
                match.strategy = self._candidate_strategy
            self._last_phase = obs.phase
            return None

        if obs.phase == GamePhase.PREP:
            match = self._ensure_match(timestamp)
            if self._opening_is_solo:
                self._opening_is_solo = False
                self._opening_locked = True
            if self._candidate_strategy and not match.strategy:
                match.strategy = self._candidate_strategy

            if (
                frame_bgr is not None
                and run_deferred_ocr
                and not self._mode_locked
                and hasattr(self.parser, "parse_in_match_mode_difficulty")
            ):
                det_mode, det_diff = self.parser.parse_in_match_mode_difficulty(frame_bgr)
                if det_mode:
                    match.mode = det_mode
                    self._detected_mode = det_mode
                if det_diff and (not match.difficulty or match.difficulty == "常规模拟"):
                    match.difficulty = det_diff
                if det_mode or det_diff:
                    self._mode_locked = True

            rnum = self._update_round_number(obs.round_num)
            if rnum <= 0:
                self._last_phase = obs.phase
                return None

            rnd = self._get_or_create_round(rnum)

            # Capture latest clean own-board prep frame in memory for prep-end snapshot + covenant OCR.
            # Never overwrite the current round's snapshot with frame 1 of a newer pending round,
            # and never overwrite a valid ready-button frame with a '> > LOADING...' despawn frame!
            if (
                frame_bgr is not None
                and not obs.left_overlay_open
                and (obs.round_num is None or obs.round_num == rnum)
            ):
                if (
                    obs.ready_button_visible
                    or not self._pending_snapshot_has_ready
                    or self._pending_snapshot_round != rnum
                ):
                    self._pending_snapshot = frame_bgr
                    self._pending_snapshot_round = rnum
                    self._pending_snapshot_needs_ocr = run_deferred_ocr
                    self._pending_snapshot_has_ready = obs.ready_button_visible

            # Track starting gold across initial prep transition (~12 frames @ 0.5s) so pre-income
            # leftover gold (e.g. 1G -> 11G) settles before locking once player starts spending.
            if obs.shop_open and obs.gold is not None and rnum not in self._starting_gold_locked:
                seen_n = self._starting_gold_samples.get(rnum, 0) + 1
                self._starting_gold_samples[rnum] = seen_n
                if rnd.starting_gold == 0:
                    if obs.gold > 0 or rnum == 1:
                        rnd.starting_gold = obs.gold
                        rnd.gold_base_earned = obs.gold
                elif obs.gold > rnd.starting_gold and seen_n <= self.STARTING_GOLD_WINDOW_SAMPLES:
                    # Round income credited during opening transition!
                    rnd.starting_gold = obs.gold
                    rnd.gold_base_earned = obs.gold
                elif obs.gold < rnd.starting_gold:
                    # Player began spending -> starting gold is now final
                    self._starting_gold_locked.add(rnum)
                if seen_n >= self.STARTING_GOLD_WINDOW_SAMPLES and rnd.starting_gold > 0:
                    self._starting_gold_locked.add(rnum)

            # Monotonic shop tier tracking (2 confirming frames to advance)
            if obs.shop_open and obs.shop_tier is not None:
                if obs.shop_tier > self._current_shop_tier and obs.shop_tier <= self._current_shop_tier + 1:
                    if self._pending_tier_candidate == obs.shop_tier:
                        self._pending_tier_streak += 1
                    else:
                        self._pending_tier_candidate = obs.shop_tier
                        self._pending_tier_streak = 1

                    if self._pending_tier_streak >= 2:
                        self._current_shop_tier = obs.shop_tier
                        rnd.shop_tier = obs.shop_tier
                        rnd.upgraded_to_tier = obs.shop_tier
                        self._pending_tier_candidate = None
                        self._pending_tier_streak = 0
                else:
                    self._pending_tier_candidate = None
                    self._pending_tier_streak = 0
            rnd.shop_tier = max(rnd.shop_tier, self._current_shop_tier)

            self._merge_covenant_stacks(rnd, obs.covenant_stacks)
            self._last_phase = obs.phase
            return None

        if obs.phase == GamePhase.COMBAT:
            self._ensure_match(timestamp)
            rnum = self._update_round_number(obs.round_num)
            if rnum <= 0:
                self._last_phase = obs.phase
                return None

            # Flush pre-battle snapshot & one-shot prep-end covenant OCR when entering COMBAT
            if self._pending_snapshot_round == rnum:
                self._flush_prep_end(rnum)

            rnd = self._get_or_create_round(rnum)

            # Fallback if prep was missed completely or prep-end frame was dimmed/blank
            if frame_bgr is not None:
                if self.snapshots_dir is not None and rnum not in self._snapshot_saved_rounds:
                    self._save_round_snapshot(rnum, frame_bgr)
                if (
                    run_deferred_ocr
                    and rnum >= 2
                    and rnum not in self._covenant_read_rounds
                    and self._covenant_retry_counts.get(rnum, 0) < 2
                ):
                    self._covenant_retry_counts[rnum] = self._covenant_retry_counts.get(rnum, 0) + 1
                    stacks = self.parser.parse_top_covenants(frame_bgr)
                    self._merge_covenant_stacks(rnd, stacks)
                    if stacks:
                        self._covenant_read_rounds.add(rnum)
                if run_deferred_ocr:
                    self._last_combat_frame = frame_bgr
                    self._last_combat_round = rnum
                    self._last_combat_needs_ocr = True

            # Track own leaks strictly for R1..R13 (R14/R15 Boss rounds excluded!)
            if 1 <= rnum <= 13 and obs.leaked_count > 0:
                if self._leak_confirm_round == rnum and self._leak_confirm_val == obs.leaked_count:
                    self._leak_confirm_streak += 1
                else:
                    self._leak_confirm_round = rnum
                    self._leak_confirm_val = obs.leaked_count
                    self._leak_confirm_streak = 1
                # Confirm on 2 consecutive identical frames OR reasonable single-frame increment when leaking
                if self._leak_confirm_streak >= 2 or (rnd.leaked_count > 0 and obs.leaked_count == rnd.leaked_count + 1):
                    rnd.leaked_count = max(rnd.leaked_count, obs.leaked_count)

            self._merge_covenant_stacks(rnd, obs.covenant_stacks)
            self._last_phase = obs.phase
            return None

        if obs.phase == GamePhase.SETTLEMENT:
            if not self._active or self._match is None:
                return None
            if self._current_round > 0:
                self._flush_prep_end(self._current_round)
            self._flush_final_combat()
            finished = self.finalize(
                result=obs.settlement_result or "unknown",
                final_round=obs.settlement_round,
                ended_at=timestamp,
            )
            self._reset_state()
            return finished

        # IDLE (loading screen, lobby, transition fade)
        self._last_phase = obs.phase
        return None

    def finalize(
        self,
        *,
        result: str = "unknown",
        final_round: int | None = None,
        ended_at: str | None = None,
    ) -> MatchRecord | None:
        """Build the finalized MatchRecord from accumulated state."""
        if self._match is None:
            return None

        if self._current_round > 0:
            self._flush_prep_end(self._current_round)
        self._flush_final_combat()

        match = self._match
        ordered_rounds = [self._rounds[k] for k in sorted(self._rounds)]
        match.rounds = ordered_rounds
        if result != "unknown":
            match.result = result
        observed_max_round = (
            ordered_rounds[-1].round_num if ordered_rounds else self._current_round
        )
        match.final_round = max(int(final_round or 0), int(observed_max_round or 0))
        if ended_at:
            match.ended_at = ended_at.replace("T", " ")[:19]
        elif match.ended_at is None:
            match.ended_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Determine primary covenant from the highest stack observed in the latest rounds
        latest_stacks: dict[str, int] = {}
        for rnd in ordered_rounds:
            for k, v in rnd.covenant_stacks.items():
                latest_stacks[k] = max(latest_stacks.get(k, 0), v)
        if latest_stacks:
            match.final_covenants = dict(
                sorted(latest_stacks.items(), key=lambda kv: kv[1], reverse=True)
            )
            match.primary_covenant = next(iter(match.final_covenants))
        return match
