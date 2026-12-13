"""One-direction TCP stream reassembly with bounded out-of-order buffering."""

from __future__ import annotations

from dataclasses import dataclass

_SEQ_MOD = 1 << 32


def _seq_delta(a: int, b: int) -> int:
    """Signed distance a - b in 32-bit sequence space."""
    d = (a - b) % _SEQ_MOD
    return d - _SEQ_MOD if d >= _SEQ_MOD // 2 else d


@dataclass
class StreamChunk:
    data: bytes
    gap_before: int = 0  # bytes skipped (lost from the capture) right before `data`


class TcpStream:
    """Turn possibly duplicated / reordered segments into contiguous bytes.

    When a hole persists while more than `max_buffered` bytes wait behind it,
    the stream skips the hole and reports its size so callers can resync.
    """

    def __init__(self, *, max_buffered: int = 4 * 1024 * 1024) -> None:
        self.next_seq: int | None = None
        self._pending: dict[int, bytes] = {}
        self._buffered = 0
        self._max_buffered = max_buffered

    def feed(self, seq: int, payload: bytes, *, syn: bool = False) -> list[StreamChunk]:
        if syn:
            self.next_seq = (seq + 1) % _SEQ_MOD
            self._pending.clear()
            self._buffered = 0
            seq = self.next_seq
        if not payload:
            return []
        if self.next_seq is None:
            # Capture started mid-connection: align to the first segment seen.
            self.next_seq = seq
        offset = _seq_delta(seq, self.next_seq)
        if offset < 0:
            if -offset >= len(payload):
                return []  # pure retransmission
            payload = payload[-offset:]
            seq = self.next_seq
        if seq != self.next_seq:
            existing = self._pending.get(seq)
            if existing is None or len(existing) < len(payload):
                self._buffered += len(payload) - (len(existing) if existing else 0)
                self._pending[seq] = payload
            if self._buffered > self._max_buffered:
                return self._skip_gap()
            return []
        out = [StreamChunk(payload)]
        self.next_seq = (seq + len(payload)) % _SEQ_MOD
        out.extend(self._drain())
        return out

    def _drain(self) -> list[StreamChunk]:
        out: list[StreamChunk] = []
        progressed = True
        while progressed and self._pending:
            progressed = False
            for seq in list(self._pending):
                offset = _seq_delta(seq, self.next_seq)
                if offset > 0:
                    continue
                data = self._pending.pop(seq)
                self._buffered -= len(data)
                if -offset < len(data):
                    data = data[-offset:]
                    out.append(StreamChunk(data))
                    self.next_seq = (self.next_seq + len(data)) % _SEQ_MOD
                progressed = True
        return out

    def _skip_gap(self) -> list[StreamChunk]:
        nearest = min(self._pending, key=lambda s: _seq_delta(s, self.next_seq))
        gap = _seq_delta(nearest, self.next_seq)
        self.next_seq = nearest
        chunks = self._drain()
        if chunks:
            chunks[0].gap_before = gap
        return chunks

    @property
    def missing_bytes(self) -> int:
        return self._buffered
