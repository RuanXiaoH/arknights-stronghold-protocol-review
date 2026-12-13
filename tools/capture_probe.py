"""Phase 0 capture verification and live calibration sample collector for Arknights.exe.

Usage:
    .venv\\Scripts\\python.exe tools\\capture_probe.py --list-windows
    .venv\\Scripts\\python.exe tools\\capture_probe.py --test
    .venv\\Scripts\\python.exe tools\\capture_probe.py --record
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
from PIL import Image, ImageTk

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from stronghold_stats.capture import (
    ArknightsCapture,
    WindowInfo,
    analyze_frame,
    find_arknights_windows,
    frame_diff_score,
    list_visible_windows,
    save_raw_png,
)

CALIBRATION_TAGS: list[tuple[str, str]] = [
    ("01_opening_info", "开局盟约 / 策略 / Ban位"),
    ("02_prep_shop", "休整期商店全貌（资金/本数/叠层）"),
    ("03_before_refresh", "D 牌前（刷新商店前）"),
    ("04_after_refresh", "D 牌后（刷新商店后）"),
    ("05_before_upgrade", "升本前"),
    ("06_after_upgrade", "升本后"),
    ("07_buy_operator", "买干员前后"),
    ("08_buy_equipment", "买装备前后"),
    ("09_combat_normal", "常规作战中 HUD"),
    ("10_combat_leak", "漏怪瞬间 / 回合结束"),
    ("11_combat_coop_cover", "联防兜怪阶段 HUD"),
    ("12_settlement", "局末参考界面"),
]


def _configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _parse_hwnd(value: str | None) -> int:
    if not value:
        return 0
    text = value.strip()
    return int(text, 16) if text.lower().startswith("0x") else int(text)


def _resolve_target_window(title: str | None, hwnd: int) -> WindowInfo:
    if hwnd:
        return WindowInfo(hwnd=hwnd, title=title or f"HWND_{hex(hwnd)}", class_name="")
    windows = list_visible_windows(ROOT / ".maa_cache")
    matches = find_arknights_windows(windows=windows, title_filter=title)
    if not matches:
        hint = f"标题包含 '{title}'" if title else "标题包含 '明日方舟' 或 'Arknights'"
        raise SystemExit(
            f"未找到目标游戏窗口（{hint}）。请先启动 Arknights.exe，或运行 --list-windows 查看当前可见窗口后用 --hwnd 指定。"
        )
    if len(matches) > 1:
        print(f"找到 {len(matches)} 个匹配窗口，默认选择第一个：")
        for m in matches:
            print(f"  HWND={hex(m.hwnd)} | 标题={m.title} | 类名={m.class_name}")
    return matches[0]


def cmd_list_windows() -> int:
    windows = list_visible_windows(ROOT / ".maa_cache")
    print(f"共检测到 {len(windows)} 个桌面窗口：")
    for w in windows:
        print(f"  {hex(w.hwnd):>10} | {w.title} | {w.class_name}")
    return 0


def cmd_test(title: str | None, hwnd: int, out_dir: Path) -> int:
    target = _resolve_target_window(title, hwnd)
    print(f"目标窗口: HWND={hex(target.hwnd)} | 标题={target.title} | 类名={target.class_name}")

    cap = ArknightsCapture(ROOT / ".maa_cache")
    probes = cap.probe_methods(target.hwnd)
    out_dir.mkdir(parents=True, exist_ok=True)

    print("\n抓图方式基准测试结果：")
    recommended: str | None = None
    for p in probes:
        if p.succeeded and p.diagnostics is not None:
            d = p.diagnostics
            status = "黑屏警告" if d.is_black else "正常"
            print(
                f"  [{status}] {p.method_name:<22} | {p.latency_ms:>6.1f} ms | "
                f"{d.width}x{d.height} (AR={d.aspect_ratio}) | 均值亮度={d.mean_luma} | 非黑比例={d.non_black_ratio:.2%}"
            )
            if not d.is_black and p.image is not None:
                save_path = out_dir / f"probe_{p.method_name}.png"
                save_raw_png(p.image, save_path)
                if recommended is None:
                    recommended = p.method_name
        else:
            print(
                f"  [失败] {p.method_name:<22} | {p.latency_ms:>6.1f} ms | 原因: {p.error}"
            )

    if recommended:
        print(f"\n推荐使用抓图方式: {recommended}")
        print(f"验证截图已保存至: {out_dir}")
        return 0

    print("\n未获取到有效非黑屏画面，请检查以下排查项：")
    print("  1. 在游戏设置中将显示模式改为「无边框窗口」或「窗口化」（避免独占全屏）。")
    print("  2. 确保本终端与 Arknights.exe 的管理员权限级别一致（建议均以普通权限运行）。")
    print("  3. 双显卡笔记本请将游戏与抓图程序设为同一显卡，避免跨 GPU 捕获黑屏。")
    return 2


def cmd_record(title: str | None, hwnd: int, method: str, out_root: Path) -> int:
    """Launch a lightweight ACE-safe tkinter toolbar to save labeled calibration frames."""
    import tkinter as tk
    from tkinter import messagebox

    target = _resolve_target_window(title, hwnd)
    cap = ArknightsCapture(ROOT / ".maa_cache")
    chosen_method = cap.connect(target.hwnd, None if method == "auto" else method)

    session_name = f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    session_dir = out_root / session_name
    session_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = session_dir / "manifest.json"
    manifest: dict[str, Any] = {
        "session": session_name,
        "target_hwnd": hex(target.hwnd),
        "target_title": target.title,
        "capture_method": chosen_method,
        "samples": [],
    }

    def persist_manifest() -> None:
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    persist_manifest()

    root = tk.Tk()
    root.title("卫戍协议 Phase 0 定标采图器")
    root.attributes("-topmost", True)
    root.configure(bg="#141922")
    root.resizable(False, False)

    status_var = tk.StringVar(
        value=(
            f"已连接: {target.title} [{target.class_name or 'HWND'}] ({chosen_method})\n"
            f"输出目录: {session_name}"
        )
    )
    count_var = tk.StringVar(value="已采集: 0 张")
    auto_state: dict[str, Any] = {
        "running": False,
        "job": None,
        "last_frame": None,
        "last_save_ts": 0.0,
        "skipped": 0,
    }
    preview_ref: dict[str, Any] = {"photo": None}

    header = tk.Label(
        root,
        textvariable=status_var,
        bg="#141922",
        fg="#e8eef7",
        justify="left",
        font=("Microsoft YaHei UI", 9),
        padx=10,
        pady=6,
    )
    header.pack(fill="x")

    preview_lbl = tk.Label(
        root,
        text="正在获取实时画面预览...",
        bg="#0b0f16",
        fg="#93a3b8",
        width=320,
        height=180,
        compound="center",
    )
    preview_lbl.pack(padx=10, pady=(0, 6))

    def update_preview(frame: Any, diag: Any) -> None:
        rgb = cv2.cvtColor(frame[:, :, :3], cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(rgb)
        pil_img.thumbnail((320, 180), Image.Resampling.BILINEAR)
        photo = ImageTk.PhotoImage(pil_img)
        preview_ref["photo"] = photo
        preview_lbl.configure(image=photo, text="")
        status_var.set(
            f"目标: {target.title} [{target.class_name or hex(target.hwnd)}] · {chosen_method}\n"
            f"分辨率: {diag.width}x{diag.height}  |  目录: {session_name}"
        )

    try:
        init_frame = cap.grab()
        init_diag = analyze_frame(init_frame)
        update_preview(init_frame, init_diag)
        if init_diag.is_black:
            count_var.set("警告：初始预览为黑屏！请检查无边框/窗口化设置")
    except Exception as exc:
        preview_lbl.configure(text=f"初始预览失败: {exc}")

    counter_lbl = tk.Label(
        root,
        textvariable=count_var,
        bg="#1b2330",
        fg="#38d6d6",
        font=("Microsoft YaHei UI", 9, "bold"),
        pady=5,
    )
    counter_lbl.pack(fill="x", padx=10, pady=(0, 6))

    def save_frame_sample(frame: Any, tag: str) -> None:
        diag = analyze_frame(frame)
        idx = len(manifest["samples"]) + 1
        ts = datetime.now().strftime("%H%M%S_%f")[:-3]
        filename = f"{idx:03d}_{tag}_{ts}.png"
        save_raw_png(frame, session_dir / filename)
        manifest["samples"].append(
            {
                "index": idx,
                "tag": tag,
                "file": filename,
                "timestamp": datetime.now().isoformat(timespec="milliseconds"),
                "width": diag.width,
                "height": diag.height,
                "mean_luma": diag.mean_luma,
                "is_black": diag.is_black,
            }
        )
        persist_manifest()
        update_preview(frame, diag)
        warn = " [黑屏!]" if diag.is_black else ""
        skipped_note = f" (跳过静止帧:{auto_state['skipped']})" if auto_state["skipped"] else ""
        count_var.set(f"已采集: {idx} 张 | 最近: {tag}{warn}{skipped_note}")

    def capture_tagged(tag: str) -> None:
        try:
            frame = cap.grab()
            auto_state["last_frame"] = frame
            auto_state["last_save_ts"] = time.monotonic()
            save_frame_sample(frame, tag)
        except Exception as exc:
            messagebox.showerror("抓图失败", str(exc))

    btn_frame = tk.Frame(root, bg="#141922", padx=10, pady=4)
    btn_frame.pack(fill="both")

    for row_idx, (tag, label) in enumerate(CALIBRATION_TAGS):
        btn = tk.Button(
            btn_frame,
            text=f"{tag[:2]} · {label}",
            command=lambda t=tag: capture_tagged(t),
            bg="#1f2937",
            fg="#e8eef7",
            activebackground="#334155",
            activeforeground="#ffffff",
            relief="flat",
            anchor="w",
            padx=10,
            pady=4,
            width=34,
            font=("Microsoft YaHei UI", 9),
        )
        btn.grid(row=row_idx, column=0, pady=2, sticky="ew")

    auto_btn_text = tk.StringVar(value="开启智能连续采图 (1fps 去重)")

    def tick_auto() -> None:
        if not auto_state["running"]:
            return
        try:
            frame = cap.grab()
            now = time.monotonic()
            last_frame = auto_state["last_frame"]
            diff = frame_diff_score(last_frame, frame) if last_frame is not None else 255.0
            elapsed = now - float(auto_state["last_save_ts"])
            if last_frame is None or diff >= 1.2 or elapsed >= 5.0:
                auto_state["last_frame"] = frame
                auto_state["last_save_ts"] = now
                save_frame_sample(frame, "auto_1fps")
            else:
                auto_state["skipped"] += 1
        except Exception as exc:
            count_var.set(f"连拍出错: {exc}")
        auto_state["job"] = root.after(1000, tick_auto)

    def toggle_auto() -> None:
        if auto_state["running"]:
            auto_state["running"] = False
            if auto_state["job"] is not None:
                root.after_cancel(auto_state["job"])
                auto_state["job"] = None
            auto_btn_text.set("开启智能连续采图 (1fps 去重)")
            auto_btn.configure(bg="#2563eb")
        else:
            auto_state["running"] = True
            auto_btn_text.set("停止智能连续采图")
            auto_btn.configure(bg="#dc2626")
            tick_auto()

    auto_btn = tk.Button(
        root,
        textvariable=auto_btn_text,
        command=toggle_auto,
        bg="#2563eb",
        fg="#ffffff",
        activebackground="#1d4ed8",
        relief="flat",
        pady=7,
        font=("Microsoft YaHei UI", 9, "bold"),
    )
    auto_btn.pack(fill="x", padx=10, pady=(8, 10))

    root.mainloop()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="卫戍协议 Phase 0 抓图连通性验证与定标采图工具"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list-windows", action="store_true", help="列出所有桌面窗口")
    group.add_argument("--test", action="store_true", help="测试所有 Win32 抓图方式并输出诊断")
    group.add_argument("--record", action="store_true", help="打开交互式定标采图工具栏")

    parser.add_argument("--title", type=str, default=None, help="窗口标题关键字（默认匹配明日方舟）")
    parser.add_argument("--hwnd", type=str, default=None, help="手动指定窗口句柄（支持十进制或 0x 十六进制）")
    parser.add_argument("--method", type=str, default="auto", help="抓图方式（auto / FramePool / PrintWindow 等）")
    parser.add_argument("--out", type=Path, default=None, help="样本输出目录")
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    hwnd = _parse_hwnd(args.hwnd)

    if args.list_windows:
        return cmd_list_windows()
    if args.test:
        out_dir = args.out or (ROOT / "samples" / "probe_test")
        return cmd_test(args.title, hwnd, out_dir)
    if args.record:
        out_root = args.out or (ROOT / "samples")
        return cmd_record(args.title, hwnd, args.method, out_root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
