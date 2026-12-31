#!/usr/bin/env python3
"""
Portable X11/XTest input driver for the real JEMI ghost-ingredient drag-and-drop
integration test.

Runs inside an isolated headless gamescope session, drives real pointer/keyboard
events against the Fabric 26.4 client running EMI + JEI + mezz_config + JEP +
JemiGhostDragFixturePlugin, captures F2 screenshots, and validates the collected
`[JEMI-DRAG-FIXTURE]` telemetry using `jemi_log_parser`.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
from pathlib import Path
import re
import sys
import time

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from jemi_log_parser import validate_run_result


class X11Input:
    def __init__(self) -> None:
        disp = os.environ.get("DISPLAY")
        if not disp:
            raise RuntimeError("DISPLAY is not set")
        self.x11 = ctypes.CDLL("libX11.so.6")
        self.xtst = ctypes.CDLL("libXtst.so.6")
        self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XFlush.argtypes = [ctypes.c_void_p]
        self.x11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.x11.XStringToKeysym.argtypes = [ctypes.c_char_p]
        self.x11.XStringToKeysym.restype = ctypes.c_ulong
        self.x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.x11.XKeysymToKeycode.restype = ctypes.c_uint
        self.xtst.XTestFakeMotionEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong
        ]
        self.xtst.XTestFakeButtonEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong
        ]
        self.xtst.XTestFakeKeyEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong
        ]
        self.dpy = self.x11.XOpenDisplay(disp.encode("ascii"))
        if not self.dpy:
            raise RuntimeError(f"XOpenDisplay({disp}) failed")

    def move(self, x: int, y: int) -> None:
        self.xtst.XTestFakeMotionEvent(self.dpy, -1, int(x), int(y), 0)
        self.x11.XSync(self.dpy, 0)

    def button(self, btn: int, press: bool) -> None:
        self.xtst.XTestFakeButtonEvent(self.dpy, btn, 1 if press else 0, 0)
        self.x11.XSync(self.dpy, 0)

    def click(self, x: int, y: int, btn: int = 1) -> None:
        self.move(x, y)
        time.sleep(0.1)
        self.button(btn, True)
        time.sleep(0.1)
        self.button(btn, False)
        time.sleep(0.1)

    def key(self, name: str, hold: float = 0.08) -> None:
        ks = self.x11.XStringToKeysym(name.encode("ascii"))
        if not ks:
            raise RuntimeError(f"Unknown keysym: {name}")
        kc = self.x11.XKeysymToKeycode(self.dpy, ks)
        if not kc:
            raise RuntimeError(f"No keycode for keysym: {name}")
        self.xtst.XTestFakeKeyEvent(self.dpy, kc, 1, 0)
        self.x11.XSync(self.dpy, 0)
        time.sleep(hold)
        self.xtst.XTestFakeKeyEvent(self.dpy, kc, 0, 0)
        self.x11.XSync(self.dpy, 0)
        time.sleep(0.1)

    def drag(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        mc_shots_dir: Path,
        steps: int = 24,
        screenshot_mid: Path | None = None,
        release: bool = True,
    ) -> None:
        self.move(x1, y1)
        time.sleep(0.2)
        self.button(1, True)
        time.sleep(0.15)
        for i in range(1, steps + 1):
            t = i / steps
            nx = int(round(x1 + (x2 - x1) * t))
            ny = int(round(y1 + (y2 - y1) * t))
            self.move(nx, ny)
            time.sleep(0.025)
        time.sleep(0.35)
        if screenshot_mid is not None:
            take_screenshot(self, mc_shots_dir, screenshot_mid)
        if release:
            self.button(1, False)
            time.sleep(0.35)


def take_screenshot(inp: X11Input, mc_shots_dir: Path, path: Path) -> None:
    before = set(mc_shots_dir.glob("*.png")) if mc_shots_dir.exists() else set()
    inp.key("F2")
    deadline = time.time() + 8.0
    src: Path | None = None
    while time.time() < deadline:
        if mc_shots_dir.exists():
            after = set(mc_shots_dir.glob("*.png"))
            new_files = sorted(after - before, key=lambda p: p.stat().st_mtime)
            if new_files:
                src = new_files[-1]
                break
        time.sleep(0.1)
    if src is None:
        print(f"[driver] WARN: F2 screenshot timed out for {path.name}", flush=True)
        return
    last_size = -1
    stable_ticks = 0
    while time.time() < deadline:
        sz = src.stat().st_size if src.exists() else 0
        if sz > 0 and sz == last_size:
            stable_ticks += 1
            if stable_ticks >= 2:
                break
        else:
            stable_ticks = 0
            last_size = sz
        time.sleep(0.15)
    time.sleep(0.2)
    path.write_bytes(src.read_bytes())
    print(
        f"[driver] screenshot {path.name} captured via F2 ({src.name}, {path.stat().st_size} bytes)",
        flush=True,
    )


def read_log(log_path: Path) -> str:
    if not log_path.exists():
        return ""
    return log_path.read_text(encoding="utf-8", errors="replace")


def wait_for(
    log_path: Path,
    client_pid: int,
    pattern: str,
    timeout: float = 180.0,
    start_pos: int = 0,
) -> re.Match:
    rx = re.compile(pattern)
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            os.kill(client_pid, 0)
        except OSError:
            raise RuntimeError(f"Client process {client_pid} exited before matching {pattern}")
        text = read_log(log_path)
        if (
            "Incompatible mods found!" in text
            or "BUILD FAILED" in text
            or "A detailed walkthrough of the error" in text
        ):
            raise RuntimeError(f"Client failed/crashed before matching {pattern}")
        m = rx.search(text, start_pos)
        if m:
            return m
        time.sleep(0.25)
    raise TimeoutError(f"Timed out after {timeout:.1f}s waiting for {pattern}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="XTest input driver for the real JEMI ghost-ingredient drag integration test."
    )
    parser.add_argument("--work-dir", required=True, help="Isolated run directory")
    parser.add_argument("--client-pid", required=True, type=int, help="PID of the running Fabric client process")
    parser.add_argument("--log-path", default=None, help="Client log path (default: <work-dir>/logs/client.log)")
    parser.add_argument(
        "--mc-screenshots-dir",
        default=None,
        help="Minecraft screenshots directory (default: <work-dir>/repo/fabric/run/screenshots)",
    )
    parser.add_argument(
        "--screenshots-dir",
        default=None,
        help="Captured screenshots output directory (default: <work-dir>/screenshots)",
    )
    parser.add_argument(
        "--result-json",
        default=None,
        help="Output JSON path for driver results (default: <work-dir>/driver_result.json)",
    )
    parser.add_argument(
        "--timeout-scale",
        type=float,
        default=1.0,
        help="Multiplier applied to step timeouts (default: 1.0)",
    )
    return parser.parse_args(argv)


def run_driver(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).resolve()
    client_pid = int(args.client_pid)
    log_path = Path(args.log_path).resolve() if args.log_path else work_dir / "logs" / "client.log"
    mc_shots_dir = (
        Path(args.mc_screenshots_dir).resolve()
        if args.mc_screenshots_dir
        else work_dir / "repo" / "fabric" / "run" / "screenshots"
    )
    shots_dir = Path(args.screenshots_dir).resolve() if args.screenshots_dir else work_dir / "screenshots"
    result_json = Path(args.result_json).resolve() if args.result_json else work_dir / "driver_result.json"
    scale = max(0.1, float(args.timeout_scale))

    shots_dir.mkdir(parents=True, exist_ok=True)
    inp = X11Input()
    print(f"[driver] Connected to DISPLAY={os.environ.get('DISPLAY')}, waiting for TITLE_READY...", flush=True)

    wait_for(log_path, client_pid, r"\[JEMI-DRAG-FIXTURE\] TITLE_READY", timeout=180.0 * scale)
    time.sleep(1.5)
    take_screenshot(inp, mc_shots_dir, shots_dir / "01_title_screen.png")

    # Click Singleplayer on TitleScreen (1280x720, guiScale=2 -> 640x360; button at gx=320, gy=148 -> px=640, py=296)
    pos = len(read_log(log_path))
    print("[driver] Clicking Singleplayer at (640, 296)...", flush=True)
    inp.click(640, 296)
    m = wait_for(
        log_path,
        client_pid,
        r"\[JEMI-DRAG-FIXTURE\] SCREEN_CHANGE screen=(\S+)",
        timeout=20.0 * scale,
        start_pos=pos,
    )
    screen_after_sp = m.group(1)
    print(f"[driver] Screen after Singleplayer click: {screen_after_sp}", flush=True)
    time.sleep(1.0)
    take_screenshot(inp, mc_shots_dir, shots_dir / "02_after_singleplayer.png")

    if "CreateWorldScreen" in screen_after_sp:
        # Create New World button at bottom-left of footer: gx=240, gy=344 -> px=480, py=688
        for attempt in range(3):
            pos_cw = len(read_log(log_path))
            print(f"[driver] Clicking Create New World at (480, 688) (attempt {attempt + 1})...", flush=True)
            inp.click(480, 688)
            try:
                wait_for(
                    log_path,
                    client_pid,
                    r"\[JEMI-DRAG-FIXTURE\] SCREEN_CHANGE",
                    timeout=5.0 * scale,
                    start_pos=pos_cw,
                )
                break
            except TimeoutError:
                continue
    elif "SelectWorldScreen" in screen_after_sp:
        print("[driver] Clicking Create New World on SelectWorldScreen at (800, 668)...", flush=True)
        inp.click(800, 668)
        time.sleep(1.0)
        inp.click(480, 684)
    else:
        print(f"[driver] Unexpected screen {screen_after_sp}, trying (480, 684)...", flush=True)
        inp.click(480, 684)

    print("[driver] Waiting for world load and JEP_INDEX...", flush=True)
    m_jep = wait_for(
        log_path,
        client_pid,
        r"\[JEMI-DRAG-FIXTURE\] JEP_INDEX (.*)",
        timeout=180.0 * scale,
    )
    jep_index_raw = m_jep.group(1)
    print(f"[driver] JEP_INDEX: {jep_index_raw}", flush=True)
    time.sleep(1.5)
    take_screenshot(inp, mc_shots_dir, shots_dir / "03_in_world.png")

    # Open player inventory via real 'e' keypress
    pos = len(read_log(log_path))
    print("[driver] Pressing 'e' to open InventoryScreen...", flush=True)
    inp.key("e")
    m_layout = wait_for(
        log_path,
        client_pid,
        r"\[JEMI-DRAG-FIXTURE\] INVENTORY_LAYOUT winW=(\d+) winH=(\d+) guiScale=([0-9.]+) sidebarPx=(\d+),(\d+) slot1Px=(\d+),(\d+) slot2Px=(\d+),(\d+)",
        timeout=30.0 * scale,
        start_pos=pos,
    )
    win_h = int(m_layout.group(2))
    sidebar_px = (int(m_layout.group(4)), int(m_layout.group(5)))
    slot1_px = (int(m_layout.group(6)), int(m_layout.group(7)))
    slot2_px = (int(m_layout.group(8)), int(m_layout.group(9)))
    print(f"[driver] Layout: sidebarPx={sidebar_px} slot1Px={slot1_px} slot2Px={slot2_px}", flush=True)
    time.sleep(0.5)
    take_screenshot(inp, mc_shots_dir, shots_dir / "04_inventory_open.png")

    # TEST 1: Real mouse drag from EMI sidebar to second slot (slot2)
    pos_t1 = len(read_log(log_path))
    print(f"[driver] TEST 1: Real mouse drag {sidebar_px} -> {slot2_px} (slot2)...", flush=True)
    inp.drag(
        sidebar_px[0],
        sidebar_px[1],
        slot2_px[0],
        slot2_px[1],
        mc_shots_dir=mc_shots_dir,
        steps=24,
        screenshot_mid=shots_dir / "05_drag_to_slot2_mid.png",
        release=True,
    )
    time.sleep(0.6)
    take_screenshot(inp, mc_shots_dir, shots_dir / "06_after_drop_slot2.png")
    t1_log = read_log(log_path)[pos_t1:]

    # TEST 2: Real mouse drag from EMI sidebar, then cancel via screen close (Escape) while holding button
    pos_t2 = len(read_log(log_path))
    cancel_x = slot2_px[0]
    cancel_y = min(max(20, win_h - 20), slot2_px[1] + 90)
    print(
        f"[driver] TEST 2: Real mouse drag {sidebar_px} -> ({cancel_x}, {cancel_y}) then Escape to close screen...",
        flush=True,
    )
    inp.drag(
        sidebar_px[0],
        sidebar_px[1],
        cancel_x,
        cancel_y,
        mc_shots_dir=mc_shots_dir,
        steps=18,
        screenshot_mid=shots_dir / "07_drag_before_screen_close.png",
        release=False,
    )
    pos_close = len(read_log(log_path))
    inp.key("Escape")
    wait_for(
        log_path,
        client_pid,
        r"\[JEMI-DRAG-FIXTURE\] SCREEN_CHANGE screen=null",
        timeout=15.0 * scale,
        start_pos=pos_close,
    )
    time.sleep(0.4)
    inp.button(1, False)
    time.sleep(0.4)
    take_screenshot(inp, mc_shots_dir, shots_dir / "08_after_screen_close_cancel.png")
    t2_log = read_log(log_path)[pos_t2:]

    cb_rx = re.compile(r"\[JEMI-DRAG-FIXTURE\] CALLBACK .*")
    t1_cbs = cb_rx.findall(t1_log)
    t2_cbs = cb_rx.findall(t2_log)

    validation = validate_run_result(jep_index_raw, t1_cbs, t2_cbs)
    result = {
        "jep_index": jep_index_raw,
        "layout": {
            "sidebarPx": list(sidebar_px),
            "slot1Px": list(slot1_px),
            "slot2Px": list(slot2_px),
        },
        "test1_callbacks": t1_cbs,
        "test2_callbacks": t2_cbs,
        "validation": validation.to_dict(),
    }
    result_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("[driver] Result summary:\n" + json.dumps(result, indent=2), flush=True)
    if not validation.passed:
        print("[driver] VALIDATION FAILED:", flush=True)
        for err in validation.errors:
            print(f"[driver]   - {err}", flush=True)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    result_json = (
        Path(args.result_json).resolve()
        if args.result_json
        else Path(args.work_dir).resolve() / "driver_result.json"
    )
    try:
        return run_driver(args)
    except Exception as exc:
        print(f"[driver] ERROR: {exc}", flush=True)
        try:
            result_json.parent.mkdir(parents=True, exist_ok=True)
            result_json.write_text(
                json.dumps(
                    {
                        "error": str(exc),
                        "validation": {"passed": False, "errors": [str(exc)]},
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
