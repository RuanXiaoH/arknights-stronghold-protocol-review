"""Message framing of the Stronghold Protocol (AutoChess) battle connection.

Each message is a big-endian header `!II` = (body length, message id) followed
by the body. Constants below come from prior-art analysis of PC-CN V3_1 and
must be re-checked against our own recordings after every game update.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

HEADER = struct.Struct("!II")
MAX_BODY = 128 * 1024
MAX_MESSAGE_ID = 0xFFFF

HEARTBEAT_ID = {"up": 1, "down": 2}
HEARTBEAT_BODY = 12

# Message ids that are trusted to re-align a stream after a capture gap,
# mapped to the minimum plausible body length.
ANCHORS: dict[str, dict[int, int]] = {
    "down": {300: 52, 302: 33, 306: 4, 310: 2, 344: 2, 348: 10},
    "up": {303: 2, 311: 10, 313: 6, 341: 7, 367: 11},
}


@dataclass(frozen=True)
class Frame:
    direction: str
    message_id: int
    body: bytes
    time: float = 0.0

    @property
    def is_heartbeat(self) -> bool:
        return self.message_id == HEARTBEAT_ID.get(self.direction) and len(self.body) == HEARTBEAT_BODY


class FrameDecoder:
    """Split one direction's contiguous byte stream into frames.

    `aligned=True` means the stream is known to start on a frame boundary
    (we saw the SYN). Otherwise frames are only accepted after a heartbeat or
    anchor message has been seen, scanning byte by byte until then.
    """

    def __init__(self, direction: str, *, aligned: bool = False) -> None:
        if direction not in HEARTBEAT_ID:
            raise ValueError(f"unknown direction: {direction!r}")
        self.direction = direction
        self.aligned = aligned
        self._pending = bytearray()
        self.skipped_bytes = 0

    def reset(self, *, aligned: bool = False) -> None:
        self._pending.clear()
        self.aligned = aligned

    def feed(self, data: bytes, time: float = 0.0) -> list[Frame]:
        buf = self._pending
        buf.extend(data)
        frames: list[Frame] = []
        offset = 0
        anchors = ANCHORS[self.direction]
        heartbeat = HEARTBEAT_ID[self.direction]
        while len(buf) - offset >= HEADER.size:
            length, message_id = HEADER.unpack_from(buf, offset)
            if length > MAX_BODY or not 0 < message_id <= MAX_MESSAGE_ID:
                self.aligned = False
                offset += 1
                self.skipped_bytes += 1
                continue
            if not self.aligned:
                is_beat = message_id == heartbeat and length == HEARTBEAT_BODY
                minimum = anchors.get(message_id)
                if not is_beat and (minimum is None or length < minimum):
                    offset += 1
                    self.skipped_bytes += 1
                    continue
            end = offset + HEADER.size + length
            if end > len(buf):
                break
            self.aligned = True
            frames.append(Frame(self.direction, message_id, bytes(buf[offset + HEADER.size : end]), time))
            offset = end
        del buf[:offset]
        return frames
