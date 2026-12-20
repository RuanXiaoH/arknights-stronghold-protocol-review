"""Mapping, local-match merging, career parsing, and SQLite syncing for Skland Garrison records."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from stronghold_stats.models import MatchRecord
from stronghold_stats.models import NON_STACKING_COVENANTS
from stronghold_stats.storage.db import MatchDatabase

DIFFICULTY_MAP: dict[str, str] = {
    "ABYSS": "终极模拟",
    "HARD": "绝境模拟",
    "NORMAL": "标准模拟",
    "TRAINING": "常规模拟",
    "FUNNY": "险境模拟",
    "FAST": "极速模拟",
}

# Verified official Stronghold Protocol Boss ID -> Chinese Name mapping (act3autochess + act2 boss_5)
BOSS_NAME_MAP: dict[str, str] = {
    "boss_1": "假想敌：胄",
    "boss_2": "假想敌：铳",
    "boss_3": "假想敌：管",
    "boss_4": "盐风主教昆图斯",
    "boss_5": "卢西恩，“猩红血钻”",
    "boss_6": "阿利斯泰尔，帝国余晖",
    "boss_7": "“萨米的意志”",
    "boss_8": "假想敌：胄",
    "boss_9": "假想敌：铳",
    "boss_10": "假想敌：管",
    "boss_11": "假想敌：械",
    "boss_12": "假想敌：茧",
    "boss_13": "假想敌：鳍",
    "boss_14": "假想敌：械",
    "boss_15": "假想敌：茧",
    "boss_16": "假想敌：鳍",
    "boss_17": "矩兽",
}

NON_STACKING_BOND_IDS: frozenset[str] = frozenset(
    {"suntShip", "emptyShip", "maniShip", "soloShip"}
)
NON_STACKING_BOND_NAMES = NON_STACKING_COVENANTS


def _truthy(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    return str(val or "").strip().lower() in ("1", "true", "yes")


def _index_collection(raw: Any, id_key: str) -> dict[str, dict[str, Any]]:
    """Index a resource section that may arrive either as a list of dicts or a keyed dict."""
    indexed: dict[str, dict[str, Any]] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, dict):
                key = str(v.get(id_key) or k)
                indexed[key] = v
    elif isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict):
                key = str(entry.get(id_key) or "").strip()
                if key:
                    indexed[key] = entry
    return indexed


@dataclass
class GarrisonResourceCatalog:
    """Lookup dictionary built from Skland /api/v1/game/garrison/guide/resource."""

    default_season_id: str = ""
    default_version_id: str = ""
    seasons: list[dict[str, Any]] = field(default_factory=list)
    chars_by_id: dict[str, dict[str, Any]] = field(default_factory=dict)
    items_by_id: dict[str, dict[str, Any]] = field(default_factory=dict)
    strategies_by_id: dict[str, dict[str, Any]] = field(default_factory=dict)
    bonds_by_id: dict[str, dict[str, Any]] = field(default_factory=dict)
    skills_by_id: dict[str, str] = field(default_factory=dict)
    modules_by_id: dict[str, str] = field(default_factory=dict)
    bosses_by_id: dict[str, dict[str, Any]] = field(default_factory=dict)
    raw_data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api_data(cls, data: dict[str, Any]) -> GarrisonResourceCatalog:
        version_info = data.get("versionInfo") if isinstance(data.get("versionInfo"), dict) else {}
        seasons = [s for s in (data.get("seasons") or []) if isinstance(s, dict)]

        default_season = str(version_info.get("seasonId") or "").strip()
        if not default_season and seasons:
            default_season = str(seasons[-1].get("seasonId") or seasons[0].get("seasonId") or "").strip()
        default_version = str(version_info.get("versionId") or "").strip()

        chars_by_id = _index_collection(data.get("chars"), "charId")
        items_by_id = _index_collection(data.get("items"), "itemId")
        strategies_by_id = _index_collection(data.get("strategies"), "strategyId")
        bonds_by_id = _index_collection(data.get("bonds"), "bondId")

        bosses_by_id: dict[str, dict[str, Any]] = {}
        for boss_key, id_field in (("bosses", "bossId"), ("enemies", "enemyId"), ("acBoss", "bossId")):
            bosses_by_id.update(_index_collection(data.get(boss_key), id_field))

        skills_by_id: dict[str, str] = {}
        modules_by_id: dict[str, str] = {}
        for char_entry in chars_by_id.values():
            for sk in char_entry.get("skills") or []:
                if isinstance(sk, dict) and sk.get("skillId"):
                    skills_by_id[str(sk["skillId"])] = str(sk.get("name") or "")
            for mod in char_entry.get("modules") or []:
                if isinstance(mod, dict) and mod.get("moduleId"):
                    modules_by_id[str(mod["moduleId"])] = str(mod.get("name") or "")

        return cls(
            default_season_id=default_season,
            default_version_id=default_version,
            seasons=seasons,
            chars_by_id=chars_by_id,
            items_by_id=items_by_id,
            strategies_by_id=strategies_by_id,
            bonds_by_id=bonds_by_id,
            skills_by_id=skills_by_id,
            modules_by_id=modules_by_id,
            bosses_by_id=bosses_by_id,
            raw_data=dict(data),
        )

    def save_cache(self, path: Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.raw_data, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load_cache(cls, path: Path) -> GarrisonResourceCatalog | None:
        p = Path(path)
        if not p.is_file():
            return None
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return cls.from_api_data(data)
        except (OSError, json.JSONDecodeError):
            return None
        return None


def _ts_to_seconds(ts_val: Any) -> float | None:
    if ts_val is None or ts_val == "":
        return None
    try:
        num = float(ts_val)
    except (TypeError, ValueError):
        return None
    if num <= 0:
        return None
    if num >= 1e12:
        num /= 1000.0
    return num


def _ts_to_local_str(ts_val: Any) -> str:
    """Convert Unix seconds or milliseconds timestamp to local 'YYYY-MM-DD HH:MM:SS'."""
    sec = _ts_to_seconds(ts_val)
    if sec is None:
        return ""
    return datetime.fromtimestamp(sec).strftime("%Y-%m-%d %H:%M:%S")


def _parse_local_ts(ts_str: str | None) -> float | None:
    if not ts_str:
        return None
    cleaned = ts_str.strip().replace("T", " ")[:19]
    try:
        return datetime.strptime(cleaned, "%Y-%m-%d %H:%M:%S").timestamp()
    except ValueError:
        return None


def _resolve_difficulty(raw_mode: Any, raw_diff: Any, mode: str, season_id: str) -> str:
    direct = str(raw_mode or "").strip()
    if direct:
        return direct
    key = str(raw_diff or "").strip().upper()
    if not key:
        return "常规模拟"
    if mode == "solo" and "act3" in season_id.lower():
        solo_map = {
            "TRAINING": "规程等级 1-4",
            "NORMAL": "规程等级 5-8",
            "HARD": "规程等级 9-14",
            "ABYSS": "规程等级 15-20",
        }
        if key in solo_map:
            return solo_map[key]
    return DIFFICULTY_MAP.get(key, str(raw_diff))


def _parse_boss_info(ac_boss_info: Any, catalog: GarrisonResourceCatalog) -> tuple[str, str]:
    """Parse normal and secret/hidden boss names from Skland `acBossInfo`."""
    if not ac_boss_info:
        return "", ""
    entries: list[dict[str, Any]] = []
    if isinstance(ac_boss_info, dict):
        entries = [ac_boss_info]
    elif isinstance(ac_boss_info, list):
        entries = [e for e in ac_boss_info if isinstance(e, dict)]

    normal_parts: list[str] = []
    secret_parts: list[str] = []
    for entry in entries:
        is_hidden = _truthy(entry.get("isHidden"))
        is_killed = _truthy(entry.get("isKilled"))
        boss_id = str(entry.get("bossId") or entry.get("enemyId") or entry.get("id") or "").strip()
        boss_meta = catalog.bosses_by_id.get(boss_id, {})
        name = str(
            entry.get("name")
            or entry.get("bossName")
            or entry.get("enemyName")
            or BOSS_NAME_MAP.get(boss_id)
            or boss_meta.get("name")
            or ""
        ).strip()
        if not name:
            name = f"隐秘领袖({boss_id})" if (is_hidden and boss_id) else (
                f"常规领袖({boss_id})" if boss_id else ("隐秘领袖" if is_hidden else "常规领袖")
            )
        label = name if is_killed else f"{name}（未击杀）"
        if is_hidden:
            if label not in secret_parts:
                secret_parts.append(label)
        else:
            if label not in normal_parts:
                normal_parts.append(label)

    return " / ".join(normal_parts), " / ".join(secret_parts)


def parse_skland_record(
    record: dict[str, Any],
    catalog: GarrisonResourceCatalog,
) -> MatchRecord:
    """Convert one Skland `history-log` record into a structured MatchRecord."""
    rec_id = str(record.get("id") or "").strip()
    season_id = str(record.get("activityId") or catalog.default_season_id or "").strip()
    start_sec = _ts_to_seconds(record.get("gameStartTs"))
    end_sec = _ts_to_seconds(record.get("gameEndTs"))
    started_at = (
        datetime.fromtimestamp(start_sec).strftime("%Y-%m-%d %H:%M:%S")
        if start_sec is not None
        else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )
    ended_at = (
        datetime.fromtimestamp(end_sec).strftime("%Y-%m-%d %H:%M:%S")
        if end_sec is not None
        else None
    )
    duration_sec = (
        max(0, int(round(end_sec - start_sec)))
        if (start_sec is not None and end_sec is not None and end_sec >= start_sec)
        else 0
    )

    mode_type = str(record.get("modeType") or "").upper()
    mode = "solo" if mode_type in ("SINGLE", "LOCAL") else "coop"
    difficulty = _resolve_difficulty(
        record.get("mode"), record.get("modeDifficulty"), mode, season_id
    )

    band_id = str(record.get("bandId") or "").strip()
    strategy_entry = catalog.strategies_by_id.get(band_id, {})
    strategy = str(strategy_entry.get("name") or band_id)
    strategy_initiator = str(strategy_entry.get("initiatorName") or "")

    # Strictly personal completion state (ignore teamComplete)
    result = "win" if _truthy(record.get("completeState")) else "loss"
    final_round = int(record.get("passRound") or 0)
    coin_cost_raw = record.get("coinCost")
    skland_total_gold_spent = int(coin_cost_raw) if coin_cost_raw is not None else None
    kill_raw = record.get("killCnt")
    kill_count = int(kill_raw) if kill_raw is not None else None

    boss_name, secret_boss_name = _parse_boss_info(record.get("acBossInfo"), catalog)
    title_id = str(record.get("title") or "").strip()

    # Final covenants from bondInfo[] (preserve both stacking covenants AND activated non-stacking covenants!)
    covenants_raw: dict[str, int] = {}
    active_non_stack: list[str] = []
    for bond in record.get("bondInfo") or []:
        if not isinstance(bond, dict):
            continue
        bond_id = str(bond.get("bondId") or "").strip()
        bond_meta = catalog.bonds_by_id.get(bond_id, {})
        bond_name = str(bond_meta.get("name") or bond_id)
        if not bond_name:
            continue
        layer = int(bond.get("layer") or 0)
        is_non_stack = (
            bond_id in NON_STACKING_BOND_IDS
            or bond_name in NON_STACKING_BOND_NAMES
            or _truthy(bond_meta.get("noStack"))
        )
        # Only genuinely non-stacking covenants go here; a stacking covenant that is active
        # with 0 layers is still a stacking covenant (it used to be misfiled as non-stacking).
        if is_non_stack:
            if bond_name not in active_non_stack:
                active_non_stack.append(bond_name)
            continue
        if layer > 0:
            covenants_raw[bond_name] = max(covenants_raw.get(bond_name, 0), layer)

    final_covenants = dict(
        sorted(covenants_raw.items(), key=lambda kv: kv[1], reverse=True)
    )
    primary_covenant = next(iter(final_covenants), "")

    # Final squad & equipment from chessSquad[] (mergeLevel: 0=普通, 1=进阶)
    final_squad: list[dict[str, Any]] = []
    for unit in record.get("chessSquad") or []:
        if not isinstance(unit, dict):
            continue
        char_id = str(unit.get("charId") or "").strip()
        char_meta = catalog.chars_by_id.get(char_id, {})
        chess_info = unit.get("chessInfo") if isinstance(unit.get("chessInfo"), dict) else {}
        skill_id = str(unit.get("skillId") or "").strip()
        module_id = str(unit.get("moduleId") or "").strip()
        chess_level = int(chess_info.get("chessLevel") or unit.get("chessLevel") or 0)
        merge_level = int(unit.get("mergeLevel") or 0)

        equips_out: list[dict[str, str]] = []
        for eq in unit.get("equips") or []:
            if isinstance(eq, dict):
                eq_id = str(eq.get("itemId") or eq.get("equipId") or "").strip()
            else:
                eq_id = str(eq or "").strip()
            if not eq_id:
                continue
            # Elite equipment ids end in "_e_b"; the resource table only lists the "_e_a" base.
            elite = eq_id.endswith("_e_b")
            base_id = eq_id[:-1] + "a" if elite else eq_id
            item_meta = catalog.items_by_id.get(eq_id) or catalog.items_by_id.get(base_id, {})
            equips_out.append(
                {
                    "item_id": eq_id,
                    "name": str(item_meta.get("name") or eq_id),
                    "effect_desc": str(item_meta.get("effectDesc") or ""),
                    "icon_url": str(item_meta.get("iconUrl") or ""),
                    "elite": elite,
                }
            )

        final_squad.append(
            {
                "char_id": char_id,
                "name": str(char_meta.get("name") or chess_info.get("charName") or char_id),
                "is_upgraded": bool(merge_level >= 1),
                "merge_level": merge_level,
                "chess_level": chess_level,
                "char_profession": str(
                    chess_info.get("charProfession") or char_meta.get("charProfession") or ""
                ),
                "char_sub_profession": str(
                    chess_info.get("charSubProfession") or char_meta.get("charSubProfession") or ""
                ),
                "avatar_url": str(char_meta.get("avatarUrl") or ""),
                "skill_id": skill_id,
                "skill_name": catalog.skills_by_id.get(skill_id, ""),
                "module_id": module_id,
                "module_name": catalog.modules_by_id.get(module_id, ""),
                "equips": equips_out,
            }
        )

    return MatchRecord(
        match_id=f"skland_{rec_id}" if rec_id else f"skland_{started_at.replace(' ', '_').replace(':', '')}",
        started_at=started_at,
        ended_at=ended_at,
        mode=mode,
        difficulty=difficulty,
        strategy=strategy,
        strategy_initiator=strategy_initiator,
        duration_sec=duration_sec,
        boss_name=boss_name,
        secret_boss_name=secret_boss_name,
        skland_total_gold_spent=skland_total_gold_spent,
        kill_count=kill_count,
        result=result,
        final_round=final_round,
        primary_covenant=primary_covenant,
        skland_synced=True,
        final_covenants=final_covenants,
        active_non_stack_covenants=active_non_stack,
        final_squad=final_squad,
        title_id=title_id,
        is_demo=False,
        rounds=[],
    )


def apply_elite_equips(records: list[dict[str, Any]], career_data: Any) -> int:
    """Copy elite equipment ids from the career endpoint's records into history records.

    The history endpoint reports every equipment by its normal id ("_e_a"); the copy of the
    same records inside the career response keeps elite ids ("_e_b"). Units are matched by
    position and chessId, equipment by base id, so nothing else in a record changes.
    Returns the number of equipment entries upgraded to elite.
    """
    history = career_data.get("history") if isinstance(career_data, dict) else None
    career_records = history.get("records") if isinstance(history, dict) else None
    if not isinstance(career_records, list):
        return 0
    by_id = {str(r.get("id")): r for r in career_records if isinstance(r, dict) and r.get("id")}
    base = lambda eq_id: eq_id[:-1] + "a" if eq_id.endswith("_e_b") else eq_id
    changed = 0
    for record in records:
        other = by_id.get(str(record.get("id")))
        squad, other_squad = record.get("chessSquad"), (other or {}).get("chessSquad")
        if not isinstance(squad, list) or not isinstance(other_squad, list) or len(squad) != len(other_squad):
            continue
        for unit, other_unit in zip(squad, other_squad):
            if not isinstance(unit, dict) or not isinstance(other_unit, dict):
                continue
            if unit.get("chessId") != other_unit.get("chessId"):
                continue
            equips, other_equips = unit.get("equips") or [], other_unit.get("equips") or []
            if len(equips) != len(other_equips):
                continue
            for eq, other_eq in zip(equips, other_equips):
                if not isinstance(eq, dict) or not isinstance(other_eq, dict):
                    continue
                mine, theirs = str(eq.get("equipId") or ""), str(other_eq.get("equipId") or "")
                if theirs.endswith("_e_b") and mine != theirs and base(mine) == base(theirs):
                    eq["equipId"] = theirs
                    changed += 1
    return changed


def parse_skland_career(
    career_payload: dict[str, Any],
    catalog: GarrisonResourceCatalog,
    *,
    season_id: str = "",
    role: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """Parse Skland `garrison/info` career + gameUserInfo into a clean overview dict."""
    career = career_payload.get("career") if isinstance(career_payload.get("career"), dict) else {}
    user_info = (
        career_payload.get("gameUserInfo")
        if isinstance(career_payload.get("gameUserInfo"), dict)
        else {}
    )
    avatar = user_info.get("avatar") if isinstance(user_info.get("avatar"), dict) else {}

    top_bonds: list[str] = []
    for k in ("top1ActivateBondId", "top2ActivateBondId", "top3ActivateBondId"):
        bid = str(career.get(k) or "").strip()
        if bid:
            bname = str(catalog.bonds_by_id.get(bid, {}).get("name") or bid)
            top_bonds.append(bname)

    top_strategies: list[dict[str, Any]] = []
    for idx in (1, 2, 3):
        sid = str(career.get(f"top{idx}BandUseId") or "").strip()
        cnt = int(career.get(f"top{idx}BandUseCnt") or 0)
        if sid:
            meta = catalog.strategies_by_id.get(sid, {})
            top_strategies.append(
                {
                    "strategy_id": sid,
                    "name": str(meta.get("name") or sid),
                    "initiator_name": str(meta.get("initiatorName") or ""),
                    "count": cnt,
                }
            )

    band_badges: list[dict[str, Any]] = []
    for badge in career.get("bandBadges") or []:
        if not isinstance(badge, dict):
            continue
        sid = str(badge.get("id") or "").strip()
        meta = catalog.strategies_by_id.get(sid, {})
        band_badges.append(
            {
                "strategy_id": sid,
                "name": str(meta.get("name") or sid),
                "initiator_name": str(meta.get("initiatorName") or ""),
                "master_victor": _truthy(badge.get("masterVictor")),
            }
        )

    multi_total = int(career.get("totalMultiBattleCnt") or 0)
    multi_win = int(career.get("totalMultiBattleWinCnt") or 0)
    single_total = int(career.get("totalSingleBattleCnt") or 0)
    single_win = int(career.get("totalSingleBattleWinCnt") or 0)

    return {
        "season_id": (season_id or catalog.default_season_id or "default").strip(),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "player_name": str(user_info.get("name") or ""),
        "player_level": int(user_info.get("level") or 0),
        "avatar_url": str(avatar.get("url") or ""),
        "max_mode": str(career.get("mode") or ""),
        "total_trophy": int(career.get("totalTrophyCnt") or 0),
        "total_be_like": int(career.get("totalBeLikeCnt") or 0),
        "multi_total": multi_total,
        "multi_win": multi_win,
        "multi_hard_win": int(career.get("totalMultiBattleHardWinCnt") or 0),
        "multi_win_rate": round(multi_win / multi_total, 4) if multi_total else 0.0,
        "single_total": single_total,
        "single_win": single_win,
        "single_hard_win": int(career.get("totalSingleBattleHardWinCnt") or 0),
        "single_win_rate": round(single_win / single_total, 4) if single_total else 0.0,
        "top_bonds": top_bonds,
        "top_strategies": top_strategies,
        "band_badges": band_badges,
        "title_type_cnt": dict(career.get("titleTypeCnt") or {}),
        "normal_titles": list(career.get("normalTitles") or []),
        "special_titles": list(career.get("specialTitles") or []),
        "raw": {**career, "_skland_role": list(role)} if role else career,
    }


def _strategy_matches(local_strategy: str, skland_match: MatchRecord) -> bool:
    loc = (local_strategy or "").strip()
    if not loc:
        return True
    candidates = {
        s.strip()
        for s in (skland_match.strategy, skland_match.strategy_initiator)
        if s and s.strip()
    }
    if not candidates:
        return True
    return loc in candidates


def find_matching_local_match(
    db: MatchDatabase,
    skland_match: MatchRecord,
    *,
    max_time_diff_sec: int = 600,
) -> MatchRecord | None:
    """Find an existing non-demo local vision match that corresponds to a Skland record."""
    sk_start = _parse_local_ts(skland_match.started_at)
    sk_end = _parse_local_ts(skland_match.ended_at)
    if sk_start is None and sk_end is None:
        return None

    best_match: MatchRecord | None = None
    best_score: tuple[int, float] | None = None

    for item in db.list_matches(include_demo=False):
        mid = str(item.get("match_id") or "")
        if not mid or mid.startswith("skland_"):
            continue

        loc_start = _parse_local_ts(item.get("started_at"))
        loc_end = _parse_local_ts(item.get("ended_at"))
        diffs: list[float] = []
        if sk_start is not None and loc_start is not None:
            diffs.append(abs(loc_start - sk_start))
        if sk_end is not None and loc_end is not None:
            diffs.append(abs(loc_end - sk_end))
        if not diffs:
            continue

        min_diff = min(diffs)
        if min_diff > max_time_diff_sec:
            continue

        mode_penalty = (
            0
            if (not skland_match.mode or not item.get("mode") or item["mode"] == skland_match.mode)
            else 1
        )
        strat_penalty = 0 if _strategy_matches(str(item.get("strategy") or ""), skland_match) else 1
        score = (mode_penalty, strat_penalty, min_diff)
        if best_score is None or score < best_score:
            loaded = db.get_match(mid, prefer_capture=False)
            if loaded is not None:
                best_score = score
                best_match = loaded

    return best_match


def merge_skland_into_local_match(
    local_match: MatchRecord,
    skland_match: MatchRecord,
) -> MatchRecord:
    """Merge authoritative Skland post-match fields into a local vision MatchRecord."""
    local_boss = (local_match.boss_name or "").strip()
    sk_boss = (skland_match.boss_name or "").strip()
    if sk_boss and not sk_boss.startswith("常规领袖"):
        merged_boss = sk_boss
    else:
        merged_boss = local_boss or sk_boss

    merged_covenants = (
        dict(skland_match.final_covenants)
        if skland_match.final_covenants
        else dict(local_match.final_covenants)
    )
    merged_non_stack = (
        list(skland_match.active_non_stack_covenants)
        if skland_match.active_non_stack_covenants
        else list(local_match.active_non_stack_covenants)
    )
    merged_squad = (
        list(skland_match.final_squad)
        if skland_match.final_squad
        else list(local_match.final_squad)
    )

    return MatchRecord(
        match_id=local_match.match_id,
        started_at=local_match.started_at,
        ended_at=skland_match.ended_at or local_match.ended_at,
        mode=skland_match.mode or local_match.mode,
        difficulty=skland_match.difficulty or local_match.difficulty,
        strategy=skland_match.strategy or local_match.strategy,
        strategy_initiator=skland_match.strategy_initiator or local_match.strategy_initiator,
        duration_sec=skland_match.duration_sec or local_match.duration_sec,
        can_carry_gold=local_match.can_carry_gold,
        opening_covenants=list(local_match.opening_covenants),
        banned_operators=list(local_match.banned_operators),
        banned_core_covenants=list(local_match.banned_core_covenants),
        banned_extra_covenants=list(local_match.banned_extra_covenants),
        boss_name=merged_boss,
        secret_boss_name=skland_match.secret_boss_name or local_match.secret_boss_name,
        skland_total_gold_spent=(
            skland_match.skland_total_gold_spent
            if skland_match.skland_total_gold_spent is not None
            else local_match.skland_total_gold_spent
        ),
        kill_count=(
            skland_match.kill_count
            if skland_match.kill_count is not None
            else local_match.kill_count
        ),
        normal_enemy_total=local_match.normal_enemy_total,
        result=skland_match.result if skland_match.result != "unknown" else local_match.result,
        final_round=skland_match.final_round or local_match.final_round,
        primary_covenant=skland_match.primary_covenant or local_match.primary_covenant,
        skland_synced=True,
        final_covenants=merged_covenants,
        active_non_stack_covenants=merged_non_stack,
        final_squad=merged_squad,
        title_id=skland_match.title_id or local_match.title_id,
        damage_stats=(
            list(local_match.damage_stats)
            if local_match.damage_stats
            else list(skland_match.damage_stats)
        ),
        is_demo=local_match.is_demo,
        rounds=list(local_match.rounds),
    )


def sync_records_to_db(
    records: list[dict[str, Any]],
    catalog: GarrisonResourceCatalog,
    db: MatchDatabase,
    *,
    season_id: str = "",
    max_time_diff_sec: int = 600,
) -> dict[str, Any]:
    """Parse Skland history records and merge/upsert them into SQLite."""
    target_season = (season_id or "").strip()
    filtered = [
        rec
        for rec in records
        if isinstance(rec, dict)
        and (not target_season or not rec.get("activityId") or str(rec.get("activityId")) == target_season)
    ]

    merged_local = 0
    standalone_saved = 0
    saved_matches: list[MatchRecord] = []

    for rec in filtered:
        sk_match = parse_skland_record(rec, catalog)
        local_match = find_matching_local_match(
            db, sk_match, max_time_diff_sec=max_time_diff_sec
        )
        if local_match is not None:
            merged = merge_skland_into_local_match(local_match, sk_match)
            db.save_match(merged)
            merged_local += 1
            saved_matches.append(merged)
        else:
            db.save_match(sk_match)
            standalone_saved += 1
            saved_matches.append(sk_match)

    return {
        "season_id": target_season or catalog.default_season_id,
        "total_records": len(filtered),
        "merged_local": merged_local,
        "standalone_saved": standalone_saved,
        "matches": saved_matches,
    }
