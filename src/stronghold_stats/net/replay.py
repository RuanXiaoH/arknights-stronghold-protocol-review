"""Read recorded captures back as (segment, direction) pairs."""

from __future__ import annotations

import ipaddress
import json
from collections.abc import Iterator
from pathlib import Path

from .packets import Endpoint, Segment, parse_frame
from .pcapfile import read_capture


def sidecar_path(capture: Path) -> Path:
    return Path(capture).with_suffix(Path(capture).suffix + ".json")


def load_sidecar_clients(capture: Path) -> set[Endpoint]:
    """Client endpoints recorded by net_record next to the pcap, if any."""
    path = sidecar_path(capture)
    if not path.is_file():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    clients: set[Endpoint] = set()
    for conn in data.get("connections") or []:
        local = conn.get("local") if isinstance(conn, dict) else None
        if isinstance(local, list) and len(local) == 2:
            clients.add((str(local[0]), int(local[1])))
    return clients


def _is_private(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_private
    except ValueError:
        return False


def _guess_client(segment: Segment) -> Endpoint:
    if segment.syn and segment.ack == 0:
        return segment.src
    src_private, dst_private = _is_private(segment.src[0]), _is_private(segment.dst[0])
    if src_private != dst_private:
        return segment.src if src_private else segment.dst
    return segment.src if segment.src[1] > segment.dst[1] else segment.dst


def iter_capture(path: Path, *, server: Endpoint | None = None) -> Iterator[tuple[Segment, str]]:
    """Yield TCP segments with 'up'/'down' direction.

    Direction comes from the sidecar written by net_record when present;
    otherwise the client side of each flow is inferred from the first packet.
    `server` restricts output to one server endpoint (useful for Wireshark files).
    """
    clients = load_sidecar_clients(path)
    flow_client: dict[frozenset, Endpoint] = {}
    # Older recordings could store a flow's first packets late (held by the
    # flow gate); a stable sort by capture time restores the real order.
    records = sorted(read_capture(path), key=lambda r: r[1])
    for link_type, ts, frame in records:
        segment = parse_frame(link_type, frame, ts)
        if segment is None:
            continue
        if server is not None and server not in (segment.src, segment.dst):
            continue
        if segment.src in clients:
            yield segment, "up"
            continue
        if segment.dst in clients:
            yield segment, "down"
            continue
        key = frozenset((segment.src, segment.dst))
        client = flow_client.get(key)
        if client is None:
            client = flow_client[key] = _guess_client(segment)
        yield segment, "up" if segment.src == client else "down"
