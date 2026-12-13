"""Skland (森空岛) API client and Stronghold Protocol match synchronization."""

from .client import (
    DEFAULT_PLATFORM,
    DEFAULT_USER_AGENT,
    DEFAULT_VNAME,
    SKLAND_BASE_URL,
    SklandApiError,
    SklandAuthError,
    SklandClient,
    SklandError,
    generate_sign,
    load_credentials,
    save_credentials,
)
from .mapper import (
    BOSS_NAME_MAP,
    DIFFICULTY_MAP,
    NON_STACKING_BOND_IDS,
    GarrisonResourceCatalog,
    find_matching_local_match,
    merge_skland_into_local_match,
    parse_skland_career,
    parse_skland_record,
    sync_records_to_db,
)

__all__ = [
    "BOSS_NAME_MAP",
    "DEFAULT_PLATFORM",
    "DEFAULT_USER_AGENT",
    "DEFAULT_VNAME",
    "DIFFICULTY_MAP",
    "GarrisonResourceCatalog",
    "NON_STACKING_BOND_IDS",
    "SKLAND_BASE_URL",
    "SklandApiError",
    "SklandAuthError",
    "SklandClient",
    "SklandError",
    "find_matching_local_match",
    "generate_sign",
    "load_credentials",
    "merge_skland_into_local_match",
    "parse_skland_career",
    "parse_skland_record",
    "save_credentials",
    "sync_records_to_db",
]
