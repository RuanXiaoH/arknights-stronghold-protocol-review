"""Identify the TCP connections that belong to the Arknights PC client."""

from __future__ import annotations

import socket
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .packets import Endpoint, Segment, normalize_ip

GAME_PROCESS_NAMES = frozenset({"arknights.exe"})


@dataclass(frozen=True)
class Connection:
    local: Endpoint
    remote: Endpoint


def _psutil_connections() -> list[Connection]:
    import psutil

    pids = {
        p.pid
        for p in psutil.process_iter(["name"])
        if str(p.info.get("name") or "").lower() in GAME_PROCESS_NAMES
    }
    if not pids:
        return []
    found: list[Connection] = []
    for conn in psutil.net_connections(kind="tcp"):
        if conn.pid not in pids or conn.type != socket.SOCK_STREAM:
            continue
        if not conn.laddr or not conn.raddr:
            continue
        found.append(
            Connection(
                local=(normalize_ip(conn.laddr.ip), int(conn.laddr.port)),
                remote=(normalize_ip(conn.raddr.ip), int(conn.raddr.port)),
            )
        )
    return found


class GameSockets:
    """Cached view of the game's socket table, refreshed at most every `interval` seconds."""

    def __init__(
        self,
        *,
        interval: float = 1.0,
        source: Callable[[], Iterable[Connection]] = _psutil_connections,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._interval = interval
        self._source = source
        self._clock = clock
        self._updated = float("-inf")
        self._known: dict[tuple[Endpoint, Endpoint], Connection] = {}

    def refresh(self, *, force: bool = False) -> bool:
        """Reload the socket table; return True when a connection not seen before appeared."""
        now = self._clock()
        if not force and now - self._updated < self._interval:
            return False
        self._updated = now
        added = False
        for conn in self._source():
            key = (conn.local, conn.remote)
            if key not in self._known:
                self._known[key] = conn
                added = True
        return added

    @property
    def connections(self) -> list[Connection]:
        return list(self._known.values())

    def direction(self, segment: Segment) -> str | None:
        """'up' for client -> server, 'down' for server -> client, None if not a game socket."""
        if (segment.src, segment.dst) in self._known:
            return "up"
        if (segment.dst, segment.src) in self._known:
            return "down"
        return None


def game_process_running() -> bool:
    try:
        import psutil
    except ImportError:
        return False
    return any(
        str(p.info.get("name") or "").lower() in GAME_PROCESS_NAMES
        for p in psutil.process_iter(["name"])
    )
