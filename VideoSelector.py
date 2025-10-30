import os
import sys
import math
import time
import cv2
import numpy as np
import tkinter as tk
from tkinter import filedialog
from pathlib import Path
from collections import deque

# ---------------- Config ----------------
VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv", ".wmv", ".m4v", ".flv", ".mpg", ".mpeg"}
WINDOW_NAME = "Media Review"
SEEK_SECONDS = 5
SPEED_STEP = 1.1
SPEED_MIN, SPEED_MAX = 0.1, 64.0   # loosened to 64x

BANNER_HEIGHT = 36
BANNER_ALPHA = 0.6
FONT = cv2.FONT_HERSHEY_SIMPLEX
FONT_SCALE = 0.5
FONT_THICK = 1
TEXT_COLOR = (255, 255, 255)
SHADOW_COLOR = (0, 0, 0)

CHECK_INTERVAL = 0.1     # seconds between window-size polls
LPF_ALPHA = 0.01         # low-pass filter alpha for loop time smoothing

# ---------------- Helpers ----------------
def pick_dir() -> Path:
    r = tk.Tk()
    r.withdraw()
    r.update()
    d = filedialog.askdirectory(title="Select folder with videos")
    r.destroy()
    if not d:
        sys.exit(0)
    return Path(d)

def list_videos(root: Path):
    out = []
    for dp, _, fs in os.walk(root):
        for f in fs:
            p = Path(dp) / f
            if p.suffix.lower() in VIDEO_EXTS:
                out.append(p)
    return sorted(out)

def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x

def ensure_fps(cap):
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    return 30.0 if fps <= 1e-6 or math.isnan(fps) else float(fps)

def format_time(sec):
    sec = max(0, int(sec))
    h, m, s = sec // 3600, (sec // 60) % 60, sec % 60
    return f"{h:02d}:{m:02d}:{s:02d}"

def draw_banner(frame, text: str):
    h, w = frame.shape[:2]
    bh = BANNER_HEIGHT
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (w, bh), (64, 64, 64), -1)
    cv2.addWeighted(overlay, BANNER_ALPHA, frame, 1 - BANNER_ALPHA, 0, frame)
    y = bh - 4
    x = 8
    cv2.putText(frame, text, (x + 1, y + 1), FONT, FONT_SCALE, SHADOW_COLOR, FONT_THICK, cv2.LINE_AA)
    cv2.putText(frame, text, (x, y), FONT, FONT_SCALE, TEXT_COLOR, FONT_THICK, cv2.LINE_AA)

def waitkey(ms):
    return cv2.waitKey(int(max(1, ms))) & 0xFF

def fit_frame(frame, win_size):
    """Letterbox the video frame to fit the current window while keeping a fixed-height banner."""
    w_target, h_target_full = win_size
    h_target = max(1, h_target_full - BANNER_HEIGHT)
    fh, fw = frame.shape[:2]
    if fw == 0 or fh == 0:
        return frame
    scale = min(w_target / fw, h_target / fh)
    nw, nh = max(1, int(fw * scale)), max(1, int(fh * scale))
    resized = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)
    canvas = np.zeros((h_target, w_target, 3), dtype=np.uint8)
    x = (w_target - nw) // 2
    y = (h_target - nh) // 2
    canvas[y:y + nh, x:x + nw] = resized
    top = np.zeros((BANNER_HEIGHT, w_target, 3), dtype=np.uint8)
    return cv2.vconcat([top, canvas])

def delete_file(p: Path):
    try:
        os.remove(p)
        print("Deleted", p)
        return True
    except Exception as e:
        print("Delete failed", p, e)
        return False

# ---------------- Player ----------------
def play_and_decide(path: Path, progress_str: str, speed: float, manual_skip: int):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        print("Open failed", path)
        return "skip", speed, manual_skip

    fps = ensure_fps(cap)
    total_frames = int(cap.get(cv2.CAP_PROP_POS_FRAMES))  # prime, then overwrite with real count
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) if cap.get(cv2.CAP_PROP_FRAME_COUNT) > 0 else None
    total_time = total_frames / fps if total_frames else 0

    paused = False
    cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL | cv2.WINDOW_GUI_EXPANDED)
    rect = cv2.getWindowImageRect(WINDOW_NAME)
    win_size = (rect[2], rect[3])
    last_check = time.time()

    # Timing state
    t_prev_wait_end = time.time()      # reference: end of last waitKey
    loop_time_lpf = 1.0 / fps          # smoothed full-loop time
    frame_counter = 0
    skipped_counter = 0                # grabbed frames in current stats window
    t_last_stat = time.time()

    # Temporary override toggle for speed/manual_skip
    z_active = False
    saved_speed = speed
    saved_manual_skip = manual_skip

    action = None
    last_frame = None

    while True:
        # Read frame or loop to start on natural end
        if not paused:
            ok, frame = cap.read()
            if not ok or frame is None:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                continue
            last_frame = frame
        else:
            frame = last_frame
            if frame is None:
                paused = False
                continue

        # Poll window size
        if time.time() - last_check >= CHECK_INTERVAL:
            rect = cv2.getWindowImageRect(WINDOW_NAME)
            new_size = (rect[2], rect[3])
            if new_size != (0, 0) and new_size != win_size:
                print(f"Window resized: {win_size} → {new_size}")
                win_size = new_size
            last_check = time.time()

        # Compose banner text
        cur_frame = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
        cur_time = cur_frame / fps
        banner = f"{progress_str}  {path.name}  [{speed:.2f}x  {format_time(cur_time)}/{format_time(total_time)}]"

        # Fit and draw
        shown = fit_frame(frame, win_size)
        draw_banner(shown, banner)
        cv2.imshow(WINDOW_NAME, shown)

        # Calculate skip frames: calc + manual
        calc_skip = 0
        if speed > 1.05 and not paused:
            skip_ratio = min(1.0, (speed - 1.0) / 2.0)
            calc_skip = int(skip_ratio * 3)

        real_skip = max(0, manual_skip + calc_skip)
        if real_skip and not paused:
            for _ in range(real_skip):
                cap.grab()
            skipped_counter += real_skip

        # Full-loop timing from last waitKey to this waitKey
        loop_elapsed = time.time() - t_prev_wait_end
        loop_time_lpf = (1 - LPF_ALPHA) * loop_time_lpf + LPF_ALPHA * loop_elapsed

        # Target interval per displayed frame at requested speed, factoring skip
        # target_interval = (1/fps) * (1+real_skip) / speed
        target_interval = 1.0 / (fps * speed / (1 + real_skip if (1 + real_skip) > 0 else 1))

        # Compensation wait = target - smoothed loop
        wait_needed = max(0.0, target_interval - loop_time_lpf)
        wait_ms = int(max(1, round(wait_needed * 1000)))

        # Wait and read key
        key = waitkey(wait_ms)
        t_prev_wait_end = time.time()

        # Stats each second (skip-aware)
        frame_counter += 1
        now = time.time()
        if now - t_last_stat >= 1.0:
            displayed_fps = frame_counter / (now - t_last_stat)
            avg_skip_per_display = (skipped_counter / frame_counter) if frame_counter > 0 else 0.0
            real_speed = (displayed_fps * (1.0 + avg_skip_per_display)) / fps
            print(
                f"[DEBUG] target={target_interval*1000:.1f}ms  "
                f"loop={loop_time_lpf*1000:.1f}ms  "
                f"wait={wait_ms}ms  dispFPS={displayed_fps:.2f}  "
                f"avgSkip/disp={avg_skip_per_display:.2f}  realSpeed={real_speed:.2f}x  "
                f"speedSet={speed:.2f}x  skip={real_skip} (manual={manual_skip}, calc={calc_skip})"
            )
            frame_counter = 0
            skipped_counter = 0
            t_last_stat = now

        # Controls
        if key == ord(' '):  # pause/resume
            paused = not paused

        elif key == ord('j'):  # slow down
            speed = clamp(speed / SPEED_STEP, SPEED_MIN, SPEED_MAX)
            print(f"Speed ↓ {speed:.2f}x")

        elif key == ord('k'):  # speed up
            speed = clamp(speed * SPEED_STEP, SPEED_MIN, SPEED_MAX)
            print(f"Speed ↑ {speed:.2f}x")

        elif key == ord('i'):  # increase manual skip
            manual_skip = min(manual_skip + 1, 1000)
            print(f"Manual skip ↑ {manual_skip}")

        elif key == ord('u'):  # decrease manual skip
            manual_skip = max(manual_skip - 1, 0)
            print(f"Manual skip ↓ {manual_skip}")

        elif key == ord('z'):  # toggle temporary normalize (speed=1, skip=0)
            if not z_active:
                saved_speed, saved_manual_skip = speed, manual_skip
                speed, manual_skip = 1.0, 0
                z_active = True
                print("Z toggle ON → speed=1.00x, manual_skip=0")
            else:
                speed, manual_skip = saved_speed, saved_manual_skip
                z_active = False
                print(f"Z toggle OFF → restore speed={speed:.2f}x, manual_skip={manual_skip}")

        elif key == 83:  # right arrow → forward 5s
            if total_frames:
                pos = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
                cap.set(cv2.CAP_PROP_POS_FRAMES, clamp(pos + int(SEEK_SECONDS * fps), 0, total_frames - 1))

        elif key == 81:  # left arrow ← backward 5s
            if total_frames:
                pos = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
                cap.set(cv2.CAP_PROP_POS_FRAMES, clamp(pos - int(SEEK_SECONDS * fps), 0, total_frames - 1))

        elif key == ord('q'):  # next video
            action = "next"
            break

        elif key == ord('w'):  # delete and next
            action = "delete"
            break

        elif key == ord('e'):  # requeue to end, decide later
            action = "requeue"
            break

        elif key == 27:  # ESC
            action = "quit"
            break

    cap.release()
    return (action or "ended"), speed, manual_skip

# ---------------- Main ----------------
def main():
    root = pick_dir()
    vids = deque(list_videos(root))
    if not vids:
        print("No videos")
        return

    total = len(vids)
    processed = 0

    # Persistent settings across videos
    speed = 1.0
    manual_skip = 0

    while vids:
        path = vids[0]
        progress = f"[{processed + 1}/{total}]"
        print(progress, path)

        act, speed, manual_skip = play_and_decide(path, progress, speed, manual_skip)

        try:
            cv2.destroyWindow(WINDOW_NAME)
        except Exception:
            pass

        if act == "delete":
            vids.popleft()
            delete_file(path)
            processed += 1

        elif act in ("next", "ended"):
            vids.popleft()
            processed += 1

        elif act == "requeue":
            vids.popleft()
            vids.append(path)
            # processed unchanged

        elif act == "quit":
            print("Exit requested")
            break

        else:
            vids.popleft()
            processed += 1

    cv2.destroyAllWindows()
    print("All videos processed or user exited.")

if __name__ == "__main__":
    main()
