from stronghold_stats.storage.capture_overview import capture_overview


def _row(number, leaked=0, assist=0, boss=False, refresh=0):
    actions = [{"kind": "refresh"}] * refresh + [{"kind": "free"}]
    return {"number": number, "boss": boss, "leaked": None if boss else leaked,
            "assist_kills": None if boss else assist, "shop": {"actions": actions}}


def test_capture_overview_averages_per_recorded_match():
    coop = {"rows": [_row(1, 2, 0, refresh=1), _row(2, 0, 3, refresh=2), _row(14, boss=True)],
            "damage": {"14": {"total": 100}, "15": {"total": 300}}}
    solo = {"rows": [_row(1, 4, refresh=3), _row(14, boss=True)], "damage": {"14": {"total": 200}}}
    out = capture_overview([("coop", coop), ("solo", solo), ("solo", {"rows": []})])
    assert out["matches"] == 2
    assert out["avg_leaked"] == 3.0  # (2 + 4) / 2
    assert out["avg_covered"] == 3.0 and out["covered_samples"] == 1  # coop only
    assert out["avg_paid_refresh"] == 3.0  # paid refreshes only: (3 + 3) / 2
    assert out["avg_boss_damage"] == {"14": 150.0, "15": 300.0}
    assert out["boss_samples"] == {"14": 2, "15": 1}


def test_capture_overview_skips_incomplete_defense_counts():
    report = {"rows": [_row(1, 2), {"number": 2, "boss": False, "leaked": None}]}
    out = capture_overview([("solo", report)])
    assert out["avg_leaked"] is None and out["leaked_samples"] == 0
