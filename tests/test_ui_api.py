"""Unit tests for the pywebview StatsApi JS bridge and snapshot security."""

import json
from pathlib import Path

from stronghold_stats.models import MatchRecord, RoundRecord
from stronghold_stats.storage import MatchDatabase
from stronghold_stats.ui import StatsApi


def test_stats_api_list_detail_and_snapshot(tmp_path: Path):
    db = MatchDatabase(
        db_path=tmp_path / "stats.db",
        snapshots_dir=tmp_path / "snapshots",
    )
    db.ensure_demo_data()
    api = StatsApi(db)

    matches = api.list_matches()
    assert len(matches) == 2
    # Must be JSON-serializable for pywebview bridge
    json.dumps(matches, ensure_ascii=False)

    detail = api.get_match_detail("demo_coop_001")
    assert detail is not None
    assert detail["summary"]["total_covered"] > 0
    assert detail["summary"]["max_balance_discrepancy"] == 0
    json.dumps(detail, ensure_ascii=False)

    data_url = api.get_snapshot_data_url("demo_coop_001", 1)
    assert data_url is not None
    assert data_url.startswith("data:image/webp;base64,")
    assert len(data_url) > 500


def test_stats_api_rejects_snapshot_path_traversal(tmp_path: Path):
    secret_file = tmp_path / "secret.webp"
    secret_file.write_bytes(b"SECRET_BYTES")

    db = MatchDatabase(
        db_path=tmp_path / "stats.db",
        snapshots_dir=tmp_path / "snapshots",
    )
    db.init_db()
    db.save_match(
        MatchRecord(
            match_id="bad_path_match",
            started_at="2026-12-05 12:00:00",
            rounds=[
                RoundRecord(
                    round_num=1,
                    snapshot_path="../secret.webp",
                )
            ],
        )
    )
    api = StatsApi(db)
    assert api.get_snapshot_data_url("bad_path_match", 1) is None
