"""Record and inspect the Arknights client's network traffic (opt-in, passive).

Requires Npcap and the「网络抓包」switch in the app settings.

Usage:
    .venv\\Scripts\\python.exe tools\\net_record.py record
    .venv\\Scripts\\python.exe tools\\net_record.py record --out data\\captures\\my_match.pcap
    .venv\\Scripts\\python.exe tools\\net_record.py inspect data\\captures\\20261208_201500.pcap
    .venv\\Scripts\\python.exe tools\\net_record.py inspect data\\captures\\20261208_201500.pcap --summary
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from stronghold_stats.net import (
    FrameAssembler,
    GameSockets,
    Npcap,
    NpcapError,
    NpcapMissing,
    game_process_running,
)
from stronghold_stats.net.framing import Frame
from stronghold_stats.net.live import FlowGate, LiveCapture
from stronghold_stats.net.match import BOSS_ROUNDS, MatchSummary, is_battle_connection, summarize
from stronghold_stats.net.messages import DECODERS
from stronghold_stats.net.packets import Endpoint
from stronghold_stats.net.replay import iter_capture
from stronghold_stats.net.recording import Recorder
from stronghold_stats.settings import load_settings


def _configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def print_frame_table(frames: Counter[tuple[str, str, int]], limit: int = 40) -> None:
    if not frames:
        print("  （尚未解析出消息帧）")
        return
    by_server: Counter[str] = Counter()
    for (server, _d, _m), n in frames.items():
        by_server[server] += n
    for server, total in by_server.most_common():
        print(f"  服务器 {server}  共 {total} 帧")
        rows = sorted(
            ((d, m, n) for (s, d, m), n in frames.items() if s == server),
            key=lambda r: (r[0], -r[2], r[1]),
        )
        for direction, message_id, n in rows[:limit]:
            arrow = "↑ 上行" if direction == "up" else "↓ 下行"
            print(f"    {arrow}  id={message_id:<6} × {n}")


def cmd_record(args: argparse.Namespace) -> int:
    settings = load_settings(args.settings)
    if not settings.get("network_capture_enabled"):
        print("网络抓包功能未开启。请在复盘窗口「设置 → 网络抓包（实验性）」中阅读风险提示并开启后再运行。")
        return 2

    try:
        lib = Npcap()
    except NpcapMissing as exc:
        print(exc)
        return 2

    print("=" * 72)
    print("卫戍协议 · 网络抓包录制（只接收数据包，不发送、不修改、不注入）")
    print(f"Npcap: {lib.version()}")
    print("=" * 72)
    while not game_process_running():
        print(f"[{_now()}] 未检测到 Arknights.exe，3 秒后重试...（建议先开本工具再进入匹配）")
        try:
            time.sleep(3.0)
        except KeyboardInterrupt:
            print("\n已取消。")
            return 0

    out = args.out or (ROOT / "data" / "captures" / f"{datetime.now():%Y%m%d_%H%M%S}.pcap")
    sockets = GameSockets()
    recorder = Recorder(out, sockets)
    gate = FlowGate(sockets, recorder.on_packet)
    live = LiveCapture(lib, gate, on_error=lambda msg: print(f"[{_now()}] {msg}"))
    try:
        adapters = live.start()
    except NpcapError as exc:
        print(f"抓包启动失败: {exc}")
        recorder.close()
        return 1
    adapter_names = [a.description or a.name for a in adapters]
    print(f"已在 {len(adapters)} 块网卡上监听: {', '.join(adapter_names)}")
    print(f"录制文件: {out}")
    print("开始你的卫戍协议对局，按 Ctrl+C 结束录制。\n")

    last_conn_count = -1
    try:
        while True:
            time.sleep(args.status_interval)
            sockets.refresh(force=True)
            conns = sockets.connections
            if len(conns) != last_conn_count:
                last_conn_count = len(conns)
                for c in conns:
                    print(f"[{_now()}] 游戏连接 {c.local[0]}:{c.local[1]} -> {c.remote[0]}:{c.remote[1]}")
            with recorder.lock:
                packets, size = recorder.writer.packets, recorder.writer.bytes
                frames = sum(recorder.frames.values())
                recorder.writer.flush()
            print(f"[{_now()}] 已录 {packets} 包 / {size / 1024:.1f} KB，解析出 {frames} 帧")
            recorder.write_sidecar(adapter_names)
    except KeyboardInterrupt:
        print("\n正在停止录制...")
    finally:
        live.stop()
        recorder.write_sidecar(adapter_names)
        recorder.close()

    print(f"\n录制完成: {out}（{recorder.writer.packets} 包）")
    print_frame_table(recorder.frames)
    return 0


def _parse_endpoint(text: str) -> tuple[str, int]:
    host, _, port = text.rpartition(":")
    if not host or not port.isdigit():
        raise argparse.ArgumentTypeError("格式应为 IP:端口")
    return host.strip("[]"), int(port)


def print_match_reports(capture: Path, matches: list[MatchSummary]) -> None:
    print(f"卫戍协议离线对局报告 | {capture.name} | {len(matches)} 局")
    if not matches:
        print("未找到可识别的对局，请检查抓包是否包含完整的开局状态。")
        return

    print("0 为已知零值，— 为缺少数据或本回合不适用。扣血单位为点，其余为只。")
    for index, match in enumerate(matches, start=1):
        status = {"cleared": "通关", "eliminated": "淘汰"}.get(match.result)
        if status is None:
            status = "胜负未知" if match.settled else "未捕获结算"
        print(f"\n第 {index} 局 | {status} | {match.last_round} 回合")
        print("回合 | 自战漏怪 | 帮队友兜怪 | 队友救回 | 最终漏怪 | 扣血")
        for number in range(1, match.last_round + 1):
            rnd = match.rounds.get(number)
            seat = rnd.seats.get(match.self_uid) if rnd and match.self_uid is not None else None
            label = f"R{number:02d}" + (" Boss" if number in BOSS_ROUNDS else "")
            values = (
                (seat.leaked, seat.assist_kills, seat.rescued, seat.remaining, seat.hp_cost)
                if seat else (None,) * 5
            )
            print(" | ".join([label, *("—" if value is None else str(value) for value in values)]))
        if match.decode_errors:
            print(f"有 {sum(match.decode_errors.values())} 条受支持的消息未能解码。")


def cmd_inspect(args: argparse.Namespace) -> int:
    asm = FrameAssembler()
    frames: Counter[tuple[str, str, int]] = Counter()
    connection_frames: dict[tuple[Endpoint, Endpoint], list[Frame]] = defaultdict(list)
    dump = open(args.dump, "w", encoding="utf-8") if args.dump else None
    packets = 0
    try:
        for segment, direction in iter_capture(args.capture, server=args.server):
            packets += 1
            for item in asm.feed(segment, direction):
                frame = item.frame
                if args.summary and (frame.direction, frame.message_id) in DECODERS:
                    client = segment.src if direction == "up" else segment.dst
                    connection_frames[client, item.server].append(frame)
                if not args.summary:
                    server = f"{item.server[0]}:{item.server[1]}"
                    frames[(server, frame.direction, frame.message_id)] += 1
                if dump and not frame.is_heartbeat:
                    dump.write(
                        json.dumps(
                            {
                                "t": round(frame.time, 6),
                                "server": f"{item.server[0]}:{item.server[1]}",
                                "dir": frame.direction,
                                "id": frame.message_id,
                                "len": len(frame.body),
                                "body": frame.body.hex(),
                            }
                        )
                        + "\n"
                    )
    finally:
        if dump:
            dump.close()
    if args.summary:
        matches = [summarize(flow) for flow in connection_frames.values() if is_battle_connection(flow)]
        print_match_reports(args.capture, sorted(matches, key=lambda match: match.started_at))
    else:
        print(f"{args.capture}: {packets} 个 TCP 包")
        print_frame_table(frames, limit=args.limit)
        for st in asm.stats():
            if st["gaps"] or st["skipped_bytes"]:
                print(f"  [注意] {st['client']} -> {st['server']} {st['direction']}: 缺口 {st['gaps']} 处，跳过 {st['skipped_bytes']} 字节")
    if args.dump:
        print(f"消息明细已导出: {args.dump}")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="卫戍协议网络抓包录制与查看")
    sub = parser.add_subparsers(dest="command", required=True)

    rec = sub.add_parser("record", help="录制游戏连接的数据包到 pcap 文件")
    rec.add_argument("--out", type=Path, default=None, help="输出 pcap 路径（默认 data/captures/时间戳.pcap）")
    rec.add_argument("--settings", type=Path, default=ROOT / "data" / "app_settings.json")
    rec.add_argument("--status-interval", type=float, default=5.0, help="状态输出间隔（秒）")
    rec.set_defaults(func=cmd_record)

    ins = sub.add_parser("inspect", help="统计 pcap / pcapng 文件里的消息帧")
    ins.add_argument("capture", type=Path)
    ins.add_argument("--server", type=_parse_endpoint, default=None, help="只看某个服务器 IP:端口（Wireshark 录的文件用）")
    ins.add_argument("--dump", type=Path, default=None, help="把每条消息导出为 JSON Lines（含十六进制消息体）")
    ins.add_argument("--limit", type=int, default=40, help="每个服务器最多列出多少种消息")
    ins.add_argument("--summary", action="store_true", help="输出每局每回合的防守与协防报告")
    ins.set_defaults(func=cmd_inspect)
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    args = build_arg_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
