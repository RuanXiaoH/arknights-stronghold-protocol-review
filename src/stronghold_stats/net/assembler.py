"""Glue TCP reassembly and framing together for every game connection."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

from .framing import Frame, FrameDecoder
from .packets import Endpoint, Segment
from .tcp import TcpStream


@dataclass
class _Direction:
    stream: TcpStream = field(default_factory=TcpStream)
    decoder: FrameDecoder | None = None
    gaps: int = 0


@dataclass(frozen=True)
class ConnectionFrame:
    server: Endpoint
    frame: Frame


class FrameAssembler:
    """Feed (segment, direction) pairs; get frames tagged with their server endpoint."""

    def __init__(self) -> None:
        self._dirs: dict[tuple[Endpoint, Endpoint, str], _Direction] = {}

    def feed(self, segment: Segment, direction: str) -> list[ConnectionFrame]:
        client, server = (segment.src, segment.dst) if direction == "up" else (segment.dst, segment.src)
        key = (client, server, direction)
        state = self._dirs.get(key)
        if state is None or segment.syn:
            state = self._dirs[key] = _Direction(decoder=FrameDecoder(direction, aligned=segment.syn))
        if segment.rst:
            return []
        out: list[ConnectionFrame] = []
        for chunk in state.stream.feed(segment.seq, segment.payload, syn=segment.syn):
            if chunk.gap_before:
                state.gaps += 1
                state.decoder.reset(aligned=False)
            for frame in state.decoder.feed(chunk.data, segment.time):
                out.append(ConnectionFrame(server, frame))
        return out

    def stats(self) -> list[dict]:
        return [
            {
                "client": f"{c[0]}:{c[1]}",
                "server": f"{s[0]}:{s[1]}",
                "direction": d,
                "gaps": st.gaps,
                "skipped_bytes": st.decoder.skipped_bytes if st.decoder else 0,
                "aligned": bool(st.decoder and st.decoder.aligned),
            }
            for (c, s, d), st in self._dirs.items()
        ]


def assemble(items: Iterable[tuple[Segment, str]]) -> Iterator[ConnectionFrame]:
    asm = FrameAssembler()
    for segment, direction in items:
        yield from asm.feed(segment, direction)
