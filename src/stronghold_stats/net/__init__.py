"""Optional, opt-in passive capture of the game's Stronghold Protocol network traffic.

Nothing in this package runs unless the user enables `network_capture_enabled`
in the app settings. It only receives packets (Npcap); it never sends,
modifies or injects traffic, and never touches the game process.
"""

from .assembler import ConnectionFrame, FrameAssembler, assemble
from .framing import Frame, FrameDecoder
from .npcap import NPCAP_DOWNLOAD_URL, Adapter, Npcap, NpcapError, NpcapMissing, npcap_dir, npcap_installed
from .packets import Segment, parse_frame, parse_ip_tcp
from .pcapfile import PcapFormatError, PcapWriter, read_capture
from .sockets import Connection, GameSockets, game_process_running
from .status import capture_status
from .tcp import TcpStream

__all__ = [
    "NPCAP_DOWNLOAD_URL",
    "Adapter",
    "Connection",
    "ConnectionFrame",
    "Frame",
    "FrameAssembler",
    "FrameDecoder",
    "GameSockets",
    "Npcap",
    "NpcapError",
    "NpcapMissing",
    "PcapFormatError",
    "PcapWriter",
    "Segment",
    "TcpStream",
    "assemble",
    "capture_status",
    "game_process_running",
    "npcap_dir",
    "npcap_installed",
    "parse_frame",
    "parse_ip_tcp",
    "read_capture",
]
