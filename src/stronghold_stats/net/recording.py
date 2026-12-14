"""Shared local pcap recorder for the desktop app and CLI."""
import json
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import FrameAssembler, GameSockets, PcapWriter, Segment
from .live import FlowGate, LiveCapture
from .messages import SCENE, decode_scene
from .npcap import Npcap
from .replay import sidecar_path


class Recorder:
    """Write game packets to pcap and keep running frame statistics."""

    def __init__(self, out: Path, sockets: GameSockets) -> None:
        self.writer = PcapWriter(out)
        self.sockets = sockets
        self.assembler = FrameAssembler()
        self.frames: Counter[tuple[str, str, int]] = Counter()
        self.lock = threading.Lock()
        self.started_at = datetime.now().isoformat(timespec="seconds")
        # monotonic time of the latest "settle" scene: a match just ended
        self.settled_at: float | None = None

    def on_packet(self, segment: Segment, direction: str) -> None:
        with self.lock:
            self.writer.write(segment.time, segment.ip_packet)
            for item in self.assembler.feed(segment, direction):
                server = f"{item.server[0]}:{item.server[1]}"
                self.frames[(server, item.frame.direction, item.frame.message_id)] += 1
                if item.frame.direction == "down" and item.frame.message_id == SCENE:
                    self._check_settle(item.frame.body)

    def _check_settle(self, body: bytes) -> None:
        try:
            if decode_scene(body).phase == "settle":
                self.settled_at = time.monotonic()
        except Exception:  # a decode failure must never stop the recording
            pass

    def write_sidecar(self, adapters: list[str]) -> None:
        payload = {
            "tool": "net_record",
            "started_at": self.started_at,
            "adapters": adapters,
            "connections": [
                {"local": list(c.local), "remote": list(c.remote)} for c in self.sockets.connections
            ],
            "streams": self.assembler.stats(),
        }
        sidecar_path(self.writer.path).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def close(self) -> None:
        with self.lock:
            self.writer.close()



class RecordingSession:
    """One explicit start/stop cycle. No capture threads until start()."""

    def __init__(self, directory):
        self.directory = directory
        self.current = None
        self.warning = ""

    def start(self):
        if self.current:
            raise ValueError("正在录制")
        lib = Npcap()
        recorder = Recorder(self.directory / f"{datetime.now():%Y%m%d_%H%M%S_%f}.pcap", GameSockets())
        self.warning = ""
        live = LiveCapture(lib, FlowGate(recorder.sockets, recorder.on_packet),
                           on_error=lambda msg: setattr(self, "warning", msg))
        try:
            live.start()
        except Exception:
            live.stop()
            recorder.close()
            raise
        self.current = live, recorder

    def stop(self):
        if not self.current:
            return None
        live, recorder = self.current
        self.current = None
        try:
            live.stop()
            recorder.write_sidecar([a.description or a.name for a in live.adapters])
        finally:
            recorder.close()
        if not recorder.writer.packets:  # nothing from the game: drop the empty file
            for path in (recorder.writer.path, sidecar_path(recorder.writer.path)):
                path.unlink(missing_ok=True)
            return None
        return recorder.writer.path
