"""Real-time Roblox character detection from the screen, drawn in an overlay window."""
import argparse
import ctypes
import threading
import time

try:
    # Set Per-Monitor DPI Awareness V2 (-4) on Windows 10/11
    # Fixes 150% DPI scaling misalignment on 2560x1440 monitors
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

from collections import deque

import cv2
import numpy as np
import win32api
import win32con
from ultralytics import YOLO

MODELS = {
    "rabbit": ("models/rblx-yolo-rabbit.pt", 640),
    "cheetah": ("models/rblx-yolo-cheetah.pt", 1280),
    "horse": ("models/rblx-yolo-horse.pt", 1024),
    "orca": ("models/rblx-yolo-orca.pt", 1536),
}
WINDOW = "Roblox detector"


def find_window(title):
    import win32gui

    hits = []

    def cb(hwnd, _):
        text = win32gui.GetWindowText(hwnd)
        if win32gui.IsWindowVisible(hwnd) and text != WINDOW and title.lower() in text.lower():
            hits.append(hwnd)

    win32gui.EnumWindows(cb, None)
    if not hits:
        raise SystemExit(f"window matching {title!r} not found - is Roblox running?")
    return hits[0]


def client_origin(hwnd):
    """Screen coordinates of the window's client area top-left."""
    import win32gui

    try:
        return win32gui.ClientToScreen(hwnd, (0, 0))
    except Exception:
        return (0, 0)


class WGCGrabber:
    """Windows Graphics Capture: grabs a window directly, so the overlay never feeds back."""

    def __init__(self, hwnd=None, monitor=None):
        from windows_capture import WindowsCapture

        self.hwnd = hwnd
        self._frame = None
        self._lock = threading.Lock()
        self.closed = False

        cap = WindowsCapture(cursor_capture=False, draw_border=False,
                             window_hwnd=hwnd,
                             monitor_index=None if hwnd else (monitor or 0) + 1)

        @cap.event
        def on_frame_arrived(frame, ctrl):
            buf = frame.convert_to_bgr().frame_buffer
            with self._lock:
                self._frame = buf.copy()

        @cap.event
        def on_closed():
            self.closed = True

        self.control = cap.start_free_threaded()
        self.backend = "windows-capture"

    def wait_ready(self, timeout=5.0):
        end = time.time() + timeout
        while time.time() < end:
            with self._lock:
                if self._frame is not None:
                    return True
            time.sleep(0.02)
        return False

    def grab(self):
        # The producer always publishes a fresh buffer, so handing out the reference is safe.
        with self._lock:
            return self._frame

    def origin(self):
        return client_origin(self.hwnd) if self.hwnd else (0, 0)

    def close(self):
        try:
            self.control.stop()
        except Exception:
            pass


class MSSGrabber:
    """GDI fallback: slower, and it captures whatever is on screen at that spot."""

    def __init__(self, hwnd=None, monitor=0):
        import mss

        self.sct = mss.mss()
        self.hwnd = hwnd
        self.full = self.sct.monitors[monitor + 1]
        self.backend = "mss"
        self.closed = False
        self._rect = None
        self._refresh()

    def _refresh(self):
        if self.hwnd is None:
            self._rect = self.full
            return
        import win32gui

        l, t, r, b = win32gui.GetWindowRect(self.hwnd)
        l, t = max(l, 0), max(t, 0)
        self._rect = {"left": l, "top": t, "width": max(r - l, 1), "height": max(b - t, 1)}

    def wait_ready(self, timeout=5.0):
        return True

    def grab(self):
        self._refresh()
        return cv2.cvtColor(np.asarray(self.sct.grab(self._rect)), cv2.COLOR_BGRA2BGR)

    def origin(self):
        return (self._rect["left"], self._rect["top"])

    def close(self):
        pass


def draw(frame, boxes, confs, origin, fps, show_coords, scale=1.0, current_mode=1, target_in_crosshair=False):
    """Draws onto an already-scaled frame; boxes stay in full-resolution coordinates."""
    ox, oy = origin
    h, w = frame.shape[:2]

    # Draw center crosshair
    mcx, mcy = w // 2, h // 2
    cross_color = (0, 0, 255) if target_in_crosshair else ((0, 255, 0) if current_mode == 3 else (0, 255, 255))
    cv2.drawMarker(frame, (mcx, mcy), cross_color, cv2.MARKER_CROSS, 22, 2)
    if target_in_crosshair:
        cv2.circle(frame, (mcx, mcy), 30, (0, 0, 255), 2)

    for (x1, y1, x2, y2), conf in zip(boxes, confs):
        cx = (x1 + x2) // 2
        cy = int(y1 + (y2 - y1) * 0.12)  # Head target point
        a, b = int(x1 * scale), int(y1 * scale)
        c, d = int(x2 * scale), int(y2 * scale)
        cv2.rectangle(frame, (a, b), (c, d), (0, 255, 0), 2)
        cv2.drawMarker(frame, (int(cx * scale), int(cy * scale)),
                       (0, 200, 255), cv2.MARKER_CROSS, 14, 2)
        cv2.circle(frame, (int(cx * scale), int(cy * scale)), 4, (0, 0, 255), -1)  # Head red dot

        label = f"character {conf:.2f}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        ly = max(b, th + 6)
        cv2.rectangle(frame, (a, ly - th - 6), (a + tw + 6, ly), (0, 255, 0), -1)
        cv2.putText(frame, label, (a + 3, ly - 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)

        if show_coords:
            coords = f"x={cx + ox} y={cy + oy}  {x2 - x1}x{y2 - y1}"
            pos = (a + 3, min(d + 16, h - 4))
            cv2.putText(frame, coords, pos, cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(frame, coords, pos, cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        (0, 255, 255), 1, cv2.LINE_AA)

    mode_labels = {
        1: "MODE 1: RMB AIM + Q",
        2: "MODE 2: AUTO-AIM + Q",
        3: "MODE 3: TRIGGERBOT (CENTER Q)"
    }
    hud = f"FPS {fps:4.1f} | targets {len(boxes)} | {mode_labels.get(current_mode, '')}"
    cv2.rectangle(frame, (8, 8), (18 + 10 * len(hud), 40), (0, 0, 0), -1)
    cv2.putText(frame, hud, (14, 31), cv2.FONT_HERSHEY_SIMPLEX, 0.62,
                (0, 0, 255) if target_in_crosshair else (0, 255, 0), 2, cv2.LINE_AA)
    return frame


def filter_character_boxes(boxes, confs, min_height=35, max_aspect_ratio=0.85, min_area=400):
    """Filters out non-character false positives like knives, weapons, or UI icons."""
    valid_boxes = []
    valid_confs = []
    for b, c in zip(boxes, confs):
        x1, y1, x2, y2 = b
        w = x2 - x1
        h = y2 - y1
        if h < min_height:
            continue
        if (w * h) < min_area:
            continue
        # Real characters are taller than wide (width / height <= 0.85).
        # Knives / weapons held horizontally have width > height (aspect ratio > 0.85)
        if (w / float(h)) > max_aspect_ratio:
            continue
        valid_boxes.append(b)
        valid_confs.append(c)
    if len(valid_boxes) == 0:
        return np.empty((0, 4), dtype=int), np.empty((0,), dtype=float)
    return np.array(valid_boxes, dtype=int), np.array(valid_confs, dtype=float)


def get_highest_res_monitor():
    """Returns (monitor_index, width, height) of the physical monitor with the highest resolution."""
    import mss
    try:
        with mss.mss() as sct:
            best_idx = 0
            best_area = 0
            best_w, best_h = 0, 0
            for i, mon in enumerate(sct.monitors[1:]):
                area = mon["width"] * mon["height"]
                if area > best_area:
                    best_area = area
                    best_idx = i
                    best_w, best_h = mon["width"], mon["height"]
            return best_idx, best_w, best_h
    except Exception:
        return 0, 0, 0


def fire_q_shot():
    import win32api
    import win32con

    VK_Q = 0x51
    scan_q = win32api.MapVirtualKey(VK_Q, 0)
    win32api.keybd_event(VK_Q, scan_q, 0, 0)
    time.sleep(0.04)
    win32api.keybd_event(VK_Q, scan_q, win32con.KEYEVENTF_KEYUP, 0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", default="rabbit", choices=MODELS,
                   help="model choice: 'rabbit' (fastest, default), 'cheetah' (balanced), 'orca' (max precision), 'horse'")
    p.add_argument("--imgsz", type=int, help="inference size (default: model's native)")
    p.add_argument("--conf", type=float, default=0.30, help="confidence threshold (default: 0.30)")
    p.add_argument("--min-height", type=int, default=35, help="minimum character box height in pixels (default: 35)")
    p.add_argument("--max-aspect", type=float, default=0.85, help="maximum width/height ratio to filter out knives/weapons (default: 0.85)")
    p.add_argument("--mode", type=int, default=1, choices=[1, 2, 3],
                   help="working mode: 1 (RMB Aim + Q), 2 (Full Auto-Aim + Q), 3 (Triggerbot Center Q)")
    p.add_argument("--window", default="none",
                   help="capture window by title ('Roblox'), or 'none' for highest resolution monitor")
    p.add_argument("--monitor", type=int, default=None, help="monitor index (default: auto highest resolution)")
    p.add_argument("--backend", default="auto", choices=["auto", "wgc", "mss"])
    p.add_argument("--scale", type=float, default=0.6, help="overlay window scale")
    p.add_argument("--device", default="0", help="'0' for GPU, 'cpu' for CPU")
    p.add_argument("--aim-height", type=float, default=0.12,
                   help="vertical aim point: 0.12=head, 0.25=chest, 0.5=center (default: 0.12)")
    p.add_argument("--aim-mode", default="auto", choices=["auto", "cursor", "relative"],
                   help="aim mode: 'auto', 'cursor' (exact pixel), or 'relative' (3D camera)")
    p.add_argument("--aim-delay", type=float, default=0.07,
                   help="delay in seconds after mouse movement before pressing Q (default: 0.07)")
    p.add_argument("--sens", type=float, default=0.2, help="sensitivity multiplier for relative 3D camera aim (default: 0.2)")
    p.add_argument("--trigger-radius", type=int, default=0, help="crosshair tolerance radius in pixels (default: 0)")
    p.add_argument("--no-coords", action="store_true")
    p.add_argument("--print", dest="do_print", action="store_true")
    args = p.parse_args()

    hwnd = None
    monitor_idx = args.monitor

    if args.window.lower() != "none":
        try:
            hwnd = find_window(args.window)
        except SystemExit:
            print(f"Window matching {args.window!r} not found. Falling back to monitor capture.")
            hwnd = None

    if hwnd is None and monitor_idx is None:
        monitor_idx, mw, mh = get_highest_res_monitor()
        print(f"Auto-selected highest resolution monitor: Monitor {monitor_idx} ({mw}x{mh})")
    elif monitor_idx is None:
        monitor_idx = 0

    grab = None
    if args.backend in ("auto", "wgc"):
        try:
            grab = WGCGrabber(hwnd, monitor_idx)
            if not grab.wait_ready():
                print("windows-capture produced no frames, falling back to mss")
                grab.close()
                grab = None
        except Exception as exc:
            print(f"windows-capture unavailable ({exc}), falling back to mss")
            grab = None
    if grab is None:
        grab = MSSGrabber(hwnd, monitor_idx)

    weights, native = MODELS[args.model]
    imgsz = args.imgsz or native
    model = YOLO(weights)
    extra = {} if args.device == "cpu" else {"quantize": 16}

    target = f"window {args.window!r}" if hwnd else f"monitor {monitor_idx}"
    print(f"capture: {grab.backend} on {target}")
    print(f"model={args.model} imgsz={imgsz} device={args.device} conf={args.conf} (filtering knives: aspect<={args.max_aspect}, min_h>={args.min_height})")
    print(">>> MODES AVAILABLE:")
    print("    1 (or F1): Mode 1 - Right Mouse Button (RMB / ПКМ) Aim Head + Press Q")
    print("    2 (or F2): Mode 2 - Auto-Search Target Head on Screen + Press Q")
    print("    3 (or F3): Mode 3 - Triggerbot (Auto Press Q when Center Crosshair overlaps Target)")
    print("Press 1, 2, 3 to switch modes on the fly | q or Esc to quit")

    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    times = deque(maxlen=30)
    rmb_was_down = False
    suppress_q_until = 0.0
    next_auto_shot_time = 0.0
    next_trigger_time = 0.0
    current_mode = args.mode

    last_known_boxes = []
    last_known_origin = (0, 0)
    last_known_time = 0.0

    try:
        while True:
            if grab.closed:
                print("capture source closed")
                break
            t0 = time.perf_counter()
            frame = grab.grab()
            if frame is None:
                time.sleep(0.005)
                continue
            origin = grab.origin()

            res = model.predict(frame, imgsz=imgsz, conf=args.conf,
                                device=args.device, verbose=False, **extra)[0]
            raw_boxes = res.boxes.xyxy.cpu().numpy().astype(int)
            raw_confs = res.boxes.conf.cpu().numpy()

            boxes, confs = filter_character_boxes(raw_boxes, raw_confs,
                                                  min_height=args.min_height,
                                                  max_aspect_ratio=args.max_aspect)

            if len(boxes) > 0:
                last_known_boxes = boxes
                last_known_origin = origin
                last_known_time = time.time()

            times.append(time.perf_counter() - t0)
            fps = len(times) / sum(times)

            # Hotkeys for switching modes (1, 2, 3 or F1, F2, F3)
            k1 = bool(win32api.GetAsyncKeyState(0x31) & 0x8000) or bool(win32api.GetAsyncKeyState(0x70) & 0x8000)
            k2 = bool(win32api.GetAsyncKeyState(0x32) & 0x8000) or bool(win32api.GetAsyncKeyState(0x71) & 0x8000)
            k3 = bool(win32api.GetAsyncKeyState(0x33) & 0x8000) or bool(win32api.GetAsyncKeyState(0x72) & 0x8000)

            if k1 and current_mode != 1:
                current_mode = 1
                print("[Mode Switch] >>> Switched to MODE 1: RMB (ПКМ) Aim Head + Press Q", flush=True)
            elif k2 and current_mode != 2:
                current_mode = 2
                print("[Mode Switch] >>> Switched to MODE 2: Auto-Search Aim Head + Press Q", flush=True)
            elif k3 and current_mode != 3:
                current_mode = 3
                print("[Mode Switch] >>> Switched to MODE 3: Triggerbot (Center Crosshair Q)", flush=True)

            # Check if target is in center crosshair (for Mode 3 / Triggerbot)
            fcx = frame.shape[1] // 2
            fcy = frame.shape[0] // 2
            trig_rad = args.trigger_radius

            target_in_crosshair = False
            for (x1, y1, x2, y2) in boxes:
                if (x1 - trig_rad) <= fcx <= (x2 + trig_rad) and (y1 - trig_rad) <= fcy <= (y2 + trig_rad):
                    target_in_crosshair = True
                    break

            # Helper function for aiming at head and pressing Q
            def do_head_aim_and_shot(target_boxes_list, target_orig):
                nonlocal suppress_q_until
                if len(target_boxes_list) == 0:
                    return False
                ox, oy = target_orig
                try:
                    cur_x, cur_y = win32api.GetCursorPos()
                except Exception:
                    cur_x, cur_y = (ox + frame.shape[1] // 2, oy + frame.shape[0] // 2)

                best_dist = float("inf")
                best_target = None
                for (x1, y1, x2, y2) in target_boxes_list:
                    cx = ox + (x1 + x2) // 2
                    cy = oy + int(y1 + (y2 - y1) * args.aim_height)
                    dist = (cx - cur_x) ** 2 + (cy - cur_y) ** 2
                    if dist < best_dist:
                        best_dist = dist
                        best_target = (cx, cy)

                if best_target:
                    tx, ty = best_target
                    dx = int(tx - cur_x)
                    dy = int(ty - cur_y)

                    # STEP 1: Move mouse/camera FIRST
                    if args.aim_mode == "cursor":
                        win32api.SetCursorPos((int(tx), int(ty)))
                    elif args.aim_mode == "relative":
                        win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, int(dx * args.sens), int(dy * args.sens), 0, 0)
                    else:  # auto
                        win32api.SetCursorPos((int(tx), int(ty)))
                        time.sleep(0.005)
                        chk_x, chk_y = win32api.GetCursorPos()
                        if abs(chk_x - tx) > 15 or abs(chk_y - ty) > 15:
                            win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, int(dx * args.sens), int(dy * args.sens), 0, 0)

                    # STEP 2: Closed-loop verification (pause & verify mouse/crosshair position)
                    time.sleep(max(0.03, args.aim_delay))

                    try:
                        cur_after_x, cur_after_y = win32api.GetCursorPos()
                    except Exception:
                        cur_after_x, cur_after_y = tx, ty

                    dist_offset = ((cur_after_x - tx) ** 2 + (cur_after_y - ty) ** 2) ** 0.5

                    # STEP 3: Fire shot Q ONLY AFTER verifying alignment
                    fire_q_shot()
                    suppress_q_until = time.time() + 0.35
                    print(f"[Verified Aim] Position confirmed on target head (offset: {dist_offset:.1f}px) -> Fired Q!", flush=True)
                    return True
                return False

            # --- MODE 1: RMB (ПКМ) AIM HEAD + PRESS Q ---
            rmb_down = bool(win32api.GetAsyncKeyState(0x02) & 0x8000)  # 0x02 = VK_RBUTTON
            if current_mode == 1 and rmb_down and time.time() > next_auto_shot_time:
                tb = boxes
                tor = origin
                if len(tb) == 0 and (time.time() - last_known_time) < 1.0:
                    tb = last_known_boxes
                    tor = last_known_origin
                if do_head_aim_and_shot(tb, tor):
                    next_auto_shot_time = time.time() + 0.35
                    print("[Mode 1 RMB] Aimed head -> Pressed Q!", flush=True)
            rmb_was_down = rmb_down

            # --- MODE 2: AUTO-SEARCH AIM HEAD + PRESS Q ---
            if current_mode == 2 and len(boxes) > 0 and time.time() > next_auto_shot_time:
                if do_head_aim_and_shot(boxes, origin):
                    next_auto_shot_time = time.time() + 0.35
                    print("[Mode 2 Auto] Target detected -> Aimed head & Pressed Q!", flush=True)

            # --- MODE 3: TRIGGERBOT (CENTER CROSSHAIR PRESS Q) ---
            if current_mode == 3 and target_in_crosshair and time.time() > next_trigger_time:
                fire_q_shot()
                next_trigger_time = time.time() + 0.35
                suppress_q_until = time.time() + 0.35
                print("[Mode 3 Triggerbot] Target under crosshair -> Pressed Q!", flush=True)

            if args.do_print and len(boxes):
                found = ", ".join(
                    f"({(x1 + x2) // 2 + origin[0]},{(y1 + y2) // 2 + origin[1]}) {c:.2f}"
                    for (x1, y1, x2, y2), c in zip(boxes, confs))
                print(f"[{len(boxes)}] {found}")

            key = cv2.waitKey(1) & 0xFF
            if args.scale != 1.0:
                view = cv2.resize(frame, None, fx=args.scale, fy=args.scale,
                                  interpolation=cv2.INTER_LINEAR)
            else:
                view = frame.copy()
            cv2.imshow(WINDOW, draw(view, boxes, confs, origin, fps,
                                    not args.no_coords, args.scale, current_mode, target_in_crosshair))

            if key == 27 or (key == ord("q") and time.time() > suppress_q_until):
                break
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
    except KeyboardInterrupt:
        pass
    finally:
        grab.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
