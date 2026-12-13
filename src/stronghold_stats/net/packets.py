"""Link-layer, IP and TCP header parsing for captured frames."""

from __future__ import annotations

import ipaddress
import struct
from dataclasses import dataclass

# pcap link-layer types
DLT_NULL = 0
DLT_EN10MB = 1
DLT_RAW = 12
LINKTYPE_RAW = 101
LINKTYPE_IPV4 = 228
LINKTYPE_IPV6 = 229

_ETH_IPV4 = 0x0800
_ETH_IPV6 = 0x86DD
_ETH_VLAN = (0x8100, 0x88A8)
_NULL_IPV6 = (24, 28, 30)

Endpoint = tuple[str, int]


@dataclass(frozen=True)
class Segment:
    time: float
    src: Endpoint
    dst: Endpoint
    seq: int
    ack: int
    syn: bool
    fin: bool
    rst: bool
    payload: bytes
    ip_packet: bytes  # the whole IP datagram, kept so recordings can be written verbatim


def normalize_ip(text: str) -> str:
    """Canonical text form; IPv4-mapped IPv6 addresses collapse to plain IPv4."""
    try:
        addr = ipaddress.ip_address(text.split("%", 1)[0])
    except ValueError:
        return text
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return str(addr.ipv4_mapped)
    return str(addr)


def ip_payload(link_type: int, frame: bytes) -> bytes | None:
    """Strip the link-layer header and return the IP datagram, or None for non-IP frames."""
    if link_type == DLT_EN10MB:
        if len(frame) < 14:
            return None
        ether_type = struct.unpack_from("!H", frame, 12)[0]
        offset = 14
        while ether_type in _ETH_VLAN and len(frame) >= offset + 4:
            ether_type = struct.unpack_from("!H", frame, offset + 2)[0]
            offset += 4
        if ether_type not in (_ETH_IPV4, _ETH_IPV6):
            return None
        return frame[offset:]
    if link_type == DLT_NULL:
        if len(frame) < 4:
            return None
        family = struct.unpack_from("<I", frame, 0)[0]
        if family != 2 and family not in _NULL_IPV6:
            return None
        return frame[4:]
    if link_type in (DLT_RAW, LINKTYPE_RAW, LINKTYPE_IPV4, LINKTYPE_IPV6):
        return frame
    return None


def parse_ip_tcp(packet: bytes, time: float) -> Segment | None:
    """Parse an IPv4/IPv6 datagram carrying TCP; anything else returns None."""
    if not packet:
        return None
    version = packet[0] >> 4
    if version == 4:
        if len(packet) < 20:
            return None
        ihl = (packet[0] & 0x0F) * 4
        total = struct.unpack_from("!H", packet, 2)[0]
        frag = struct.unpack_from("!H", packet, 6)[0]
        if packet[9] != 6 or ihl < 20 or frag & 0x1FFF or frag & 0x2000:
            return None  # not TCP, or a fragment (game traffic is not fragmented)
        end = min(len(packet), total) if total else len(packet)
        src_ip = str(ipaddress.IPv4Address(packet[12:16]))
        dst_ip = str(ipaddress.IPv4Address(packet[16:20]))
        tcp = packet[ihl:end]
    elif version == 6:
        if len(packet) < 40 or packet[6] != 6:
            return None  # extension headers are not followed
        plen = struct.unpack_from("!H", packet, 4)[0]
        src_ip = normalize_ip(str(ipaddress.IPv6Address(packet[8:24])))
        dst_ip = normalize_ip(str(ipaddress.IPv6Address(packet[24:40])))
        tcp = packet[40 : 40 + plen]
        end = 40 + plen
    else:
        return None

    if len(tcp) < 20:
        return None
    sport, dport, seq, ack = struct.unpack_from("!HHII", tcp, 0)
    data_offset = (tcp[12] >> 4) * 4
    flags = tcp[13]
    if data_offset < 20 or data_offset > len(tcp):
        return None
    return Segment(
        time=time,
        src=(src_ip, sport),
        dst=(dst_ip, dport),
        seq=seq,
        ack=ack,
        syn=bool(flags & 0x02),
        fin=bool(flags & 0x01),
        rst=bool(flags & 0x04),
        payload=bytes(tcp[data_offset:]),
        ip_packet=bytes(packet[:end]),
    )


def parse_frame(link_type: int, frame: bytes, time: float) -> Segment | None:
    packet = ip_payload(link_type, frame)
    if packet is None:
        return None
    return parse_ip_tcp(packet, time)
