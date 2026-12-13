import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from stronghold_stats.net import FrameAssembler, FrameDecoder, GameSockets, PcapWriter, TcpStream, read_capture
from stronghold_stats.net.framing import HEADER
from stronghold_stats.net.live import FlowGate
from stronghold_stats.net.packets import DLT_EN10MB, DLT_NULL, LINKTYPE_RAW, parse_frame, parse_ip_tcp
from stronghold_stats.net.replay import iter_capture, sidecar_path
from stronghold_stats.net.sockets import Connection

CLIENT = ("192.168.1.20", 50123)
SERVER = ("47.100.1.2", 8443)


def ipv4_tcp(src, dst, seq, payload=b"", *, flags=0x18, ack=1) -> bytes:
    tcp = struct.pack("!HHIIBBHHH", src[1], dst[1], seq, ack, 5 << 4, flags, 65535, 0, 0) + payload
    total = 20 + len(tcp)
    ip = struct.pack(
        "!BBHHHBBH4s4s",
        0x45, 0, total, 1, 0x4000, 64, 6, 0,
        bytes(int(x) for x in src[0].split(".")),
        bytes(int(x) for x in dst[0].split(".")),
    )
    return ip + tcp


def frame(message_id: int, body: bytes) -> bytes:
    return HEADER.pack(len(body), message_id) + body


def test_parse_ethernet_vlan_and_loopback_frames():
    packet = ipv4_tcp(CLIENT, SERVER, 1000, b"hello")
    eth = b"\x00" * 12 + b"\x81\x00\x00\x05" + b"\x08\x00" + packet
    seg = parse_frame(DLT_EN10MB, eth, 1.5)
    assert seg is not None
    assert seg.src == CLIENT and seg.dst == SERVER
    assert seg.seq == 1000 and seg.payload == b"hello"
    assert seg.ip_packet == packet

    null = struct.pack("<I", 2) + packet
    assert parse_frame(DLT_NULL, null, 0.0).payload == b"hello"
    assert parse_frame(DLT_EN10MB, b"\x00" * 12 + b"\x08\x06" + b"\x00" * 28, 0.0) is None


def test_parse_ipv6_mapped_addresses_normalize():
    tcp = struct.pack("!HHIIBBHHH", 50000, 443, 7, 0, 5 << 4, 0x02, 0, 0, 0)
    src = bytes(10) + b"\xff\xff" + bytes([10, 0, 0, 1])
    dst = bytes(15) + b"\x01"
    ip6 = struct.pack("!IHBB", 6 << 28, len(tcp), 6, 64) + src + dst + tcp
    seg = parse_ip_tcp(ip6, 0.0)
    assert seg.src == ("10.0.0.1", 50000)
    assert seg.dst == ("::1", 443)
    assert seg.syn is True


def test_tcp_stream_reorders_trims_retransmits_and_skips_gaps():
    s = TcpStream(max_buffered=10)
    assert s.feed(99, b"", syn=True) == []
    assert [c.data for c in s.feed(105, b"WORLD")] == []
    assert [c.data for c in s.feed(100, b"HELLO")] == [b"HELLO", b"WORLD"]
    assert s.feed(100, b"HELLO") == []  # duplicate
    assert [c.data for c in s.feed(108, b"LDxy")] == [b"xy"]  # overlap trimmed

    s.feed(120, b"aaaaaa")
    chunks = s.feed(130, b"bbbbbb")  # buffer exceeds 10 bytes -> skip the hole
    assert chunks[0].gap_before == 8 and chunks[0].data == b"aaaaaa"


def test_tcp_stream_sequence_wraparound():
    s = TcpStream()
    start = 0xFFFFFFFE
    assert [c.data for c in s.feed(start, b"ab")] == [b"ab"]
    assert [c.data for c in s.feed(0, b"cd")] == [b"cd"]


def test_frame_decoder_split_and_resync():
    payload = frame(306, b"\x01" * 6) + frame(2, b"\x00" * 12) + frame(999, b"zz")
    dec = FrameDecoder("down", aligned=True)
    got = dec.feed(payload[:5]) + dec.feed(payload[5:])
    assert [(f.message_id, len(f.body)) for f in got] == [(306, 6), (2, 12), (999, 2)]
    assert got[1].is_heartbeat

    # Mid-stream start: junk then an unknown id is ignored until an anchor appears.
    dec = FrameDecoder("down")
    got = dec.feed(b"\x99\x10" + frame(999, b"zz") + frame(310, b"abcd") + frame(999, b"zz"))
    assert [f.message_id for f in got] == [310, 999]
    assert dec.skipped_bytes > 0


def test_assembler_handles_both_directions():
    asm = FrameAssembler()
    up = ipv4_tcp(CLIENT, SERVER, 10, b"", flags=0x02, ack=0)
    down = ipv4_tcp(SERVER, CLIENT, 500, b"", flags=0x12)
    out = []
    for pkt, d in ((up, "up"), (down, "down")):
        out += asm.feed(parse_ip_tcp(pkt, 0.0), d)
    body_up = frame(315, b"")
    body_down = frame(306, b"\x00" * 8)
    out += asm.feed(parse_ip_tcp(ipv4_tcp(CLIENT, SERVER, 11, body_up), 1.0), "up")
    out += asm.feed(parse_ip_tcp(ipv4_tcp(SERVER, CLIENT, 501, body_down), 1.1), "down")
    assert [(o.server, o.frame.direction, o.frame.message_id) for o in out] == [
        (SERVER, "up", 315),
        (SERVER, "down", 306),
    ]


def test_game_sockets_direction_and_refresh_interval():
    table = [Connection(CLIENT, SERVER)]
    clock = [0.0]
    socks = GameSockets(interval=1.0, source=lambda: table, clock=lambda: clock[0])
    assert socks.refresh() is True
    assert socks.refresh() is False  # within interval
    up = parse_ip_tcp(ipv4_tcp(CLIENT, SERVER, 1, b"x"), 0.0)
    down = parse_ip_tcp(ipv4_tcp(SERVER, CLIENT, 1, b"x"), 0.0)
    other = parse_ip_tcp(ipv4_tcp(CLIENT, ("1.1.1.1", 443), 1, b"x"), 0.0)
    assert socks.direction(up) == "up"
    assert socks.direction(down) == "down"
    assert socks.direction(other) is None


def test_flow_gate_holds_unknown_flows_until_socket_table_catches_up():
    table: list[Connection] = []
    clock = [0.0]
    socks = GameSockets(interval=0.0, source=lambda: list(table), clock=lambda: clock[0])
    emitted = []
    gate = FlowGate(socks, lambda seg, d: emitted.append((seg.payload, d)), hold_sec=5.0)

    gate.feed(parse_ip_tcp(ipv4_tcp(CLIENT, SERVER, 1, b"early"), 0.0))
    gate.feed(parse_ip_tcp(ipv4_tcp(CLIENT, ("8.8.8.8", 53), 1, b"noise"), 0.1))
    assert emitted == []

    table.append(Connection(CLIENT, SERVER))
    clock[0] = 1.0
    gate.feed(parse_ip_tcp(ipv4_tcp(SERVER, CLIENT, 9, b"reply"), 1.0))
    assert emitted == [(b"early", "up"), (b"reply", "down")]

    # Unrelated flow expires from the hold buffer and is never emitted.
    gate.feed(parse_ip_tcp(ipv4_tcp(CLIENT, SERVER, 6, b"later"), 10.0))
    assert gate._held == {}
    assert (b"noise", "up") not in emitted


def test_flow_gate_flushes_held_packets_when_flow_learned_elsewhere():
    table: list[Connection] = []
    socks = GameSockets(interval=0.0, source=lambda: list(table), clock=lambda: 0.0)
    emitted = []
    gate = FlowGate(socks, lambda seg, d: emitted.append(seg.payload), hold_sec=5.0)
    gate.feed(parse_ip_tcp(ipv4_tcp(SERVER, CLIENT, 1, b"first"), 0.0))
    table.append(Connection(CLIENT, SERVER))
    socks.refresh(force=True)  # another thread consumes the "new connection" signal
    gate.feed(parse_ip_tcp(ipv4_tcp(SERVER, CLIENT, 6, b"second"), 0.5))
    assert emitted == [b"first", b"second"]


def test_replay_sorts_out_of_order_records(tmp_path: Path):
    path = tmp_path / "late.pcap"
    with PcapWriter(path) as w:
        w.write(2.0, ipv4_tcp(SERVER, CLIENT, 1, b"later"))
        w.write(1.0, ipv4_tcp(SERVER, CLIENT, 0, b"", flags=0x12))
    assert [seg.syn for seg, _d in iter_capture(path)] == [True, False]


def test_pcap_writer_roundtrip_and_replay_with_sidecar(tmp_path: Path):
    path = tmp_path / "cap.pcap"
    packets = [
        ipv4_tcp(SERVER, CLIENT, 1, frame(306, b"\x00" * 4)),
        ipv4_tcp(CLIENT, SERVER, 1, frame(315, b"")),
    ]
    with PcapWriter(path) as w:
        w.write(1700000000.25, packets[0])
        w.write(1700000000.5, packets[1])
    rows = list(read_capture(path))
    assert [r[0] for r in rows] == [LINKTYPE_RAW, LINKTYPE_RAW]
    assert rows[0][1] == pytest.approx(1700000000.25)
    assert rows[1][2] == packets[1]

    sidecar_path(path).write_text(
        json.dumps({"connections": [{"local": list(CLIENT), "remote": list(SERVER)}]}),
        encoding="utf-8",
    )
    dirs = [d for _seg, d in iter_capture(path)]
    assert dirs == ["down", "up"]


def test_inspect_summary_keeps_connections_and_unobserved_assists_separate(tmp_path: Path):
    def scene(state: int, hp_cost: int | None = None) -> bytes:
        header = struct.pack("!bBBq", 0, state, 1, 0)
        costs = b"\x00\x00" if hp_cost is None else struct.pack("!HBh", 1, 1, hp_cost)
        return header + bytes(16) + costs + bytes(4)

    def enemy(instance: int) -> bytes:
        return struct.pack("!BHIBB", 1, 0, instance, 0, 0)

    full_state = bytes(12) + b"\x01" + bytes(4) + scene(3) + bytes(2)
    self_finish = struct.pack("!BBHiiH", 1, 0, 2, 10, 11, 0)
    help_finish = struct.pack("!BBH", 1, 0, 1) + enemy(10)
    help_finish += struct.pack("!HB", 1, 2) + enemy(11) + bytes(5)
    capture = tmp_path / "two_matches.pcap"
    with PcapWriter(capture) as writer:
        for start, client, assist_result, cost in (
            (1.0, CLIENT, frame(313, help_finish), 1),
            (10.0, (CLIENT[0], CLIENT[1] + 1), b"", 0),
        ):
            down = frame(300, full_state) + frame(302, scene(5))
            writer.write(start, ipv4_tcp(client, SERVER, 100, flags=0x02, ack=0))
            writer.write(start + 0.1, ipv4_tcp(SERVER, client, 500, flags=0x12))
            writer.write(start + 0.2, ipv4_tcp(SERVER, client, 501, down))
            writer.write(start + 0.3, ipv4_tcp(client, SERVER, 101, frame(311, self_finish) + assist_result))
            writer.write(start + 0.4, ipv4_tcp(SERVER, client, 501 + len(down), frame(302, scene(7, cost))))

    script = Path(__file__).resolve().parents[1] / "tools" / "net_record.py"
    result = subprocess.run(
        [sys.executable, str(script), "inspect", str(capture), "--summary"],
        check=True, capture_output=True, encoding="utf-8",
    )
    reports = result.stdout.split("\n\n")
    assert len(reports) == 3
    assert "第 1 局" in reports[1] and "R01 | 2 | 0 | 1 | 1 | 1" in reports[1]
    assert "第 2 局" in reports[2] and "R01 | 2 | — | — | — | 0" in reports[2]


def test_read_pcapng_with_nanosecond_resolution(tmp_path: Path):
    def block(btype: int, body: bytes) -> bytes:
        body += b"\x00" * (-len(body) % 4)
        total = 12 + len(body)
        return struct.pack("<II", btype, total) + body + struct.pack("<I", total)

    shb = block(0x0A0D0D0A, struct.pack("<IHHq", 0x1A2B3C4D, 1, 0, -1))
    opts = struct.pack("<HHB3x", 9, 1, 9) + struct.pack("<HH", 0, 0)
    idb = block(1, struct.pack("<HHI", LINKTYPE_RAW, 0, 65535) + opts)
    pkt = ipv4_tcp(CLIENT, SERVER, 5, b"pcapng")
    ts = 1_700_000_000_123_456_789
    epb = block(6, struct.pack("<IIIII", 0, ts >> 32, ts & 0xFFFFFFFF, len(pkt), len(pkt)) + pkt)
    path = tmp_path / "w.pcapng"
    path.write_bytes(shb + idb + epb)

    (link, t, data), = list(read_capture(path))
    assert link == LINKTYPE_RAW and data == pkt
    assert t == pytest.approx(1_700_000_000.123456789)
    (seg, d), = list(iter_capture(path))
    assert seg.payload == b"pcapng" and d == "up"  # private client side inferred
