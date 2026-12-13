"""Passive live capture of the game's TCP traffic across all active adapters."""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable

from .npcap import Adapter, Npcap, NpcapError
from .packets import Segment, parse_frame
from .sockets import GameSockets

PacketCallback = Callable[[Segment, str], None]


class FlowGate:
    """Pass game packets through; briefly hold packets of unknown flows.

    A new connection's first packets (SYN, the opening messages) usually arrive
    before the OS socket table lists it, so unknown TCP flows are buffered for
    `hold_sec` and released once the socket table catches up.
    """

    def __init__(
        self,
        sockets: GameSockets,
        emit: PacketCallback,
        *,
        hold_sec: float = 5.0,
        max_held_bytes: int = 16 * 1024 * 1024,
    ) -> None:
        self._sockets = sockets
        self._emit = emit
        self._hold_sec = hold_sec
        self._max_held_bytes = max_held_bytes
        self._held: OrderedDict[frozenset, list[Segment]] = OrderedDict()
        self._held_bytes = 0
        self._lock = threading.Lock()

    def feed(self, segment: Segment) -> None:
        with self._lock:
            if self._sockets.refresh():
                self._release_known()
            self._expire(segment.time)
            direction = self._sockets.direction(segment)
            if direction is not None:
                # The socket table may have learned this flow through a refresh
                # made elsewhere (e.g. a forced status refresh); flush its held
                # packets first so the flow stays in order.
                held = self._held.pop(frozenset((segment.src, segment.dst)), None)
                if held:
                    self._held_bytes -= sum(len(s.ip_packet) for s in held)
                    for seg in held:
                        self._emit(seg, self._sockets.direction(seg) or direction)
                self._emit(segment, direction)
                return
            self._hold(segment)

    def _hold(self, segment: Segment) -> None:
        key = frozenset((segment.src, segment.dst))
        bucket = self._held.get(key)
        if bucket is None:
            bucket = self._held[key] = []
        else:
            self._held.move_to_end(key)  # keep the dict ordered by last activity
        bucket.append(segment)
        self._held_bytes += len(segment.ip_packet)
        while self._held_bytes > self._max_held_bytes and self._held:
            _, dropped = self._held.popitem(last=False)
            self._held_bytes -= sum(len(s.ip_packet) for s in dropped)

    def _expire(self, now: float) -> None:
        while self._held:
            key, bucket = next(iter(self._held.items()))
            if now - bucket[-1].time <= self._hold_sec:
                break
            del self._held[key]
            self._held_bytes -= sum(len(s.ip_packet) for s in bucket)

    def _release_known(self) -> None:
        for key in list(self._held):
            bucket = self._held[key]
            direction = self._sockets.direction(bucket[0])
            if direction is None:
                continue
            del self._held[key]
            self._held_bytes -= sum(len(s.ip_packet) for s in bucket)
            for seg in bucket:
                self._emit(seg, self._sockets.direction(seg) or direction)


class LiveCapture:
    """Run one reader thread per active adapter and feed parsed TCP segments to a FlowGate."""

    def __init__(self, npcap: Npcap, gate: FlowGate, *, on_error: Callable[[str], None] | None = None) -> None:
        self._npcap = npcap
        self._gate = gate
        self._on_error = on_error or (lambda _msg: None)
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.adapters: list[Adapter] = []

    def start(self) -> list[Adapter]:
        opened: list[tuple[Adapter, object]] = []
        for adapter in self._npcap.adapters():
            if not adapter.is_active:
                continue
            try:
                opened.append((adapter, self._npcap.open_live(adapter.name)))
            except NpcapError as exc:
                self._on_error(f"无法打开网卡 {adapter.description or adapter.name}: {exc}")
        if not opened:
            raise NpcapError("没有可用于抓包的网卡")
        self.adapters = [a for a, _ in opened]
        for adapter, handle in opened:
            t = threading.Thread(target=self._run, args=(adapter, handle), name=f"npcap:{adapter.name}", daemon=True)
            t.start()
            self._threads.append(t)
        return self.adapters

    def _run(self, adapter: Adapter, handle) -> None:
        try:
            while not self._stop.is_set():
                try:
                    item = handle.next()
                except NpcapError as exc:
                    self._on_error(f"网卡 {adapter.description or adapter.name} 抓包中断: {exc}")
                    return
                if item is None:
                    continue
                ts, frame = item
                segment = parse_frame(handle.link_type, frame, ts)
                if segment is not None:
                    self._gate.feed(segment)
        finally:
            handle.close()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout)
        self._threads.clear()
