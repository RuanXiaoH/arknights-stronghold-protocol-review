"""Minimal ctypes binding to the Windows Npcap capture library (wpcap.dll).

Only passive reception is bound: there is no packet injection entry point here.
"""

from __future__ import annotations

import ctypes as ct
import os
from dataclasses import dataclass
from pathlib import Path

PCAP_ERRBUF_SIZE = 256

PCAP_IF_LOOPBACK = 0x00000001
PCAP_IF_UP = 0x00000002
PCAP_IF_RUNNING = 0x00000004
PCAP_IF_CONNECTION_STATUS = 0x00000030
PCAP_IF_CONNECTION_STATUS_DISCONNECTED = 0x00000020

NPCAP_DOWNLOAD_URL = "https://npcap.com/#download"


class NpcapMissing(RuntimeError):
    """Npcap is not installed or its DLL could not be loaded."""


class NpcapError(RuntimeError):
    """A pcap call reported an error."""


class _PcapIf(ct.Structure):
    pass


_PcapIf._fields_ = [
    ("next", ct.POINTER(_PcapIf)),
    ("name", ct.c_char_p),
    ("description", ct.c_char_p),
    ("addresses", ct.c_void_p),
    ("flags", ct.c_uint),
]


class _Timeval(ct.Structure):
    # Windows `long` is 32-bit, matching struct timeval in the WinSock headers.
    _fields_ = [("sec", ct.c_long), ("usec", ct.c_long)]


class _PktHdr(ct.Structure):
    _fields_ = [("ts", _Timeval), ("caplen", ct.c_uint), ("len", ct.c_uint)]


class _BpfProgram(ct.Structure):
    _fields_ = [("bf_len", ct.c_uint), ("bf_insns", ct.c_void_p)]


@dataclass(frozen=True)
class Adapter:
    name: str
    description: str
    flags: int

    @property
    def is_loopback(self) -> bool:
        return bool(self.flags & PCAP_IF_LOOPBACK)

    @property
    def is_active(self) -> bool:
        if self.is_loopback:
            return True
        if not (self.flags & PCAP_IF_UP and self.flags & PCAP_IF_RUNNING):
            return False
        return (self.flags & PCAP_IF_CONNECTION_STATUS) != PCAP_IF_CONNECTION_STATUS_DISCONNECTED


def npcap_dir() -> Path:
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
    return Path(windir) / "System32" / "Npcap"


def npcap_installed() -> bool:
    return (npcap_dir() / "wpcap.dll").is_file()


class Npcap:
    """Loaded wpcap.dll with typed function prototypes."""

    def __init__(self) -> None:
        folder = npcap_dir()
        dll_path = folder / "wpcap.dll"
        if not dll_path.is_file():
            raise NpcapMissing(f"未检测到 Npcap（缺少 {dll_path}），请先从 {NPCAP_DOWNLOAD_URL} 安装")
        try:
            # Packet.dll lives next to wpcap.dll and must be resolvable.
            self._dll_dir = os.add_dll_directory(str(folder))
            dll = ct.CDLL(str(dll_path))
        except OSError as exc:
            raise NpcapMissing(f"无法加载 Npcap：{exc}") from exc
        self.dll = dll

        p = ct.c_void_p
        dll.pcap_findalldevs.argtypes = [ct.POINTER(ct.POINTER(_PcapIf)), ct.c_char_p]
        dll.pcap_findalldevs.restype = ct.c_int
        dll.pcap_freealldevs.argtypes = [ct.POINTER(_PcapIf)]
        dll.pcap_freealldevs.restype = None
        dll.pcap_open_live.argtypes = [ct.c_char_p, ct.c_int, ct.c_int, ct.c_int, ct.c_char_p]
        dll.pcap_open_live.restype = p
        dll.pcap_open_offline.argtypes = [ct.c_char_p, ct.c_char_p]
        dll.pcap_open_offline.restype = p
        dll.pcap_close.argtypes = [p]
        dll.pcap_close.restype = None
        dll.pcap_datalink.argtypes = [p]
        dll.pcap_datalink.restype = ct.c_int
        dll.pcap_compile.argtypes = [p, ct.POINTER(_BpfProgram), ct.c_char_p, ct.c_int, ct.c_uint]
        dll.pcap_compile.restype = ct.c_int
        dll.pcap_setfilter.argtypes = [p, ct.POINTER(_BpfProgram)]
        dll.pcap_setfilter.restype = ct.c_int
        dll.pcap_freecode.argtypes = [ct.POINTER(_BpfProgram)]
        dll.pcap_freecode.restype = None
        dll.pcap_geterr.argtypes = [p]
        dll.pcap_geterr.restype = ct.c_char_p
        dll.pcap_next_ex.argtypes = [p, ct.POINTER(ct.POINTER(_PktHdr)), ct.POINTER(ct.POINTER(ct.c_ubyte))]
        dll.pcap_next_ex.restype = ct.c_int
        dll.pcap_lib_version.argtypes = []
        dll.pcap_lib_version.restype = ct.c_char_p

    def version(self) -> str:
        return (self.dll.pcap_lib_version() or b"").decode("utf-8", "replace")

    def adapters(self) -> list[Adapter]:
        head = ct.POINTER(_PcapIf)()
        err = ct.create_string_buffer(PCAP_ERRBUF_SIZE)
        if self.dll.pcap_findalldevs(ct.byref(head), err) != 0:
            raise NpcapError(err.value.decode("utf-8", "replace"))
        found: list[Adapter] = []
        try:
            node = head
            while node:
                item = node.contents
                found.append(
                    Adapter(
                        name=(item.name or b"").decode("utf-8", "replace"),
                        description=(item.description or b"").decode("utf-8", "replace"),
                        flags=int(item.flags),
                    )
                )
                node = item.next
        finally:
            if head:
                self.dll.pcap_freealldevs(head)
        return found

    def open_live(self, adapter: str, *, bpf: str = "tcp", timeout_ms: int = 200) -> "PcapHandle":
        err = ct.create_string_buffer(PCAP_ERRBUF_SIZE)
        handle = self.dll.pcap_open_live(adapter.encode("utf-8"), 65535, 0, timeout_ms, err)
        if not handle:
            raise NpcapError(err.value.decode("utf-8", "replace"))
        h = PcapHandle(self, handle)
        if bpf:
            h.set_filter(bpf)
        return h

    def open_offline(self, path: Path) -> "PcapHandle":
        err = ct.create_string_buffer(PCAP_ERRBUF_SIZE)
        handle = self.dll.pcap_open_offline(str(path).encode("utf-8"), err)
        if not handle:
            raise NpcapError(err.value.decode("utf-8", "replace"))
        return PcapHandle(self, handle)


class PcapHandle:
    """An open capture; `next()` blocks for at most the open timeout."""

    def __init__(self, lib: Npcap, handle: int) -> None:
        self._lib = lib
        self._handle = handle
        self.link_type = int(lib.dll.pcap_datalink(handle))
        self._hdr = ct.POINTER(_PktHdr)()
        self._data = ct.POINTER(ct.c_ubyte)()

    def _error(self) -> str:
        msg = self._lib.dll.pcap_geterr(self._handle)
        return (msg or b"").decode("utf-8", "replace")

    def set_filter(self, expression: str) -> None:
        prog = _BpfProgram()
        dll = self._lib.dll
        if dll.pcap_compile(self._handle, ct.byref(prog), expression.encode("ascii"), 1, 0xFFFFFFFF) != 0:
            raise NpcapError(f"BPF 编译失败：{self._error()}")
        try:
            if dll.pcap_setfilter(self._handle, ct.byref(prog)) != 0:
                raise NpcapError(f"BPF 设置失败：{self._error()}")
        finally:
            dll.pcap_freecode(ct.byref(prog))

    def next(self) -> tuple[float, bytes] | None:
        """Return (timestamp, frame) or None on timeout; raise EOFError at end of file."""
        rc = self._lib.dll.pcap_next_ex(self._handle, ct.byref(self._hdr), ct.byref(self._data))
        if rc == 1:
            hdr = self._hdr.contents
            ts = hdr.ts.sec + hdr.ts.usec / 1_000_000
            return ts, ct.string_at(self._data, hdr.caplen)
        if rc == 0:
            return None
        if rc == -2:
            raise EOFError
        raise NpcapError(self._error())

    def close(self) -> None:
        if self._handle:
            self._lib.dll.pcap_close(self._handle)
            self._handle = 0

    def __enter__(self) -> "PcapHandle":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()
