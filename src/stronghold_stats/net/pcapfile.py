"""Pure-Python pcap writer and pcap / pcapng reader (no Npcap needed for replay)."""

from __future__ import annotations

import struct
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from .packets import LINKTYPE_RAW

_PCAP_USEC = 0xA1B2C3D4
_PCAP_NSEC = 0xA1B23C4D
_PCAPNG_SHB = 0x0A0D0D0A
_PCAPNG_BOM = 0x1A2B3C4D


class PcapFormatError(ValueError):
    pass


class PcapWriter:
    """Write raw IP datagrams (LINKTYPE_RAW) into a classic microsecond pcap file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh: BinaryIO | None = open(self.path, "wb")
        self._fh.write(struct.pack("<IHHiIII", _PCAP_USEC, 2, 4, 0, 0, 65535, LINKTYPE_RAW))
        self.packets = 0
        self.bytes = 0

    def write(self, time: float, ip_packet: bytes) -> None:
        if self._fh is None:
            raise ValueError("pcap writer is closed")
        sec = int(time)
        usec = int(round((time - sec) * 1_000_000))
        if usec >= 1_000_000:
            sec, usec = sec + 1, usec - 1_000_000
        n = len(ip_packet)
        self._fh.write(struct.pack("<IIII", sec, usec, n, n))
        self._fh.write(ip_packet)
        self.packets += 1
        self.bytes += n

    def flush(self) -> None:
        if self._fh is not None:
            self._fh.flush()

    def close(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None

    def __enter__(self) -> "PcapWriter":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def read_capture(path: Path) -> Iterator[tuple[int, float, bytes]]:
    """Yield (link_type, timestamp, frame) from a .pcap or .pcapng file."""
    with open(path, "rb") as fh:
        head = fh.read(4)
        fh.seek(0)
        if len(head) < 4:
            return
        if struct.unpack("<I", head)[0] == _PCAPNG_SHB:
            yield from _read_pcapng(fh)
        else:
            yield from _read_pcap(fh)


def _read_pcap(fh: BinaryIO) -> Iterator[tuple[int, float, bytes]]:
    header = fh.read(24)
    if len(header) < 24:
        raise PcapFormatError("pcap 文件头不完整")
    for endian in ("<", ">"):
        magic = struct.unpack(endian + "I", header[:4])[0]
        if magic in (_PCAP_USEC, _PCAP_NSEC):
            break
    else:
        raise PcapFormatError("不是 pcap / pcapng 文件")
    divisor = 1_000_000 if magic == _PCAP_USEC else 1_000_000_000
    link_type = struct.unpack(endian + "I", header[20:24])[0] & 0x0FFFFFFF
    rec = struct.Struct(endian + "IIII")
    while True:
        raw = fh.read(rec.size)
        if len(raw) < rec.size:
            return
        sec, frac, incl, _orig = rec.unpack(raw)
        data = fh.read(incl)
        if len(data) < incl:
            return
        yield link_type, sec + frac / divisor, data


def _tsresol_divisor(options: bytes, endian: str) -> int:
    offset = 0
    while offset + 4 <= len(options):
        code, length = struct.unpack_from(endian + "HH", options, offset)
        offset += 4
        if code == 0:
            break
        if code == 9 and length >= 1:
            value = options[offset]
            return 2 ** (value & 0x7F) if value & 0x80 else 10**value
        offset += (length + 3) & ~3
    return 1_000_000


def _read_pcapng(fh: BinaryIO) -> Iterator[tuple[int, float, bytes]]:
    endian = "<"
    interfaces: list[tuple[int, int]] = []  # (link_type, ts divisor)
    while True:
        head = fh.read(8)
        if len(head) < 8:
            return
        btype_le = struct.unpack("<I", head[:4])[0]
        if btype_le == _PCAPNG_SHB:
            bom = fh.read(4)
            if len(bom) < 4:
                return
            endian = "<" if struct.unpack("<I", bom)[0] == _PCAPNG_BOM else ">"
            total = struct.unpack(endian + "I", head[4:8])[0]
            fh.read(total - 12)
            interfaces = []
            continue
        btype, total = struct.unpack(endian + "II", head)
        if total < 12:
            raise PcapFormatError("pcapng 块长度无效")
        body = fh.read(total - 8)
        if len(body) < total - 8:
            return
        body = body[:-4]
        if btype == 1:  # Interface Description Block
            link_type = struct.unpack_from(endian + "H", body, 0)[0]
            interfaces.append((link_type, _tsresol_divisor(body[8:], endian)))
        elif btype == 6:  # Enhanced Packet Block
            iface, ts_hi, ts_lo, caplen, _orig = struct.unpack_from(endian + "IIIII", body, 0)
            if iface >= len(interfaces):
                continue
            link_type, divisor = interfaces[iface]
            yield link_type, ((ts_hi << 32) | ts_lo) / divisor, body[20 : 20 + caplen]
        elif btype == 3 and interfaces:  # Simple Packet Block, no timestamp
            orig = struct.unpack_from(endian + "I", body, 0)[0]
            yield interfaces[0][0], 0.0, body[4 : 4 + orig]
