import subprocess
import time
import os
import sys
import threading
import cv2
import numpy as np
from PIL import ImageGrab

DEVICE = "10.16.177.243:5555"
EVIDENCE_DIR = r"C:\Users\bhara\AIVA\docs\visual\aiva_core_recovery\live_failure_03\implementation\evidence\recovery_06"
os.makedirs(EVIDENCE_DIR, exist_ok=True)

STOP_FLAG = os.path.join(EVIDENCE_DIR, "stop_recording.flag")
if os.path.exists(STOP_FLAG):
    os.remove(STOP_FLAG)

ANDROID_REMOTE_PATH = "/sdcard/android_speech_acceptance.mp4"
ANDROID_LOCAL_PATH = os.path.join(EVIDENCE_DIR, "android_speech_acceptance.mp4")
PCB_LOCAL_PATH = os.path.join(EVIDENCE_DIR, "pc_b_speech_acceptance.mp4")

desktop_running = True

def record_desktop():
    global desktop_running
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(PCB_LOCAL_PATH, fourcc, 10.0, (1920, 1080))
    interval = 0.1
    print(f"[Desktop] Recording started: {PCB_LOCAL_PATH}", flush=True)
    frame_count = 0
    while desktop_running:
        t0 = time.time()
        try:
            img = ImageGrab.grab()
            frame = np.array(img)
            frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
            frame = cv2.resize(frame, (1920, 1080))
            out.write(frame)
            frame_count += 1
        except Exception as e:
            print(f"[Desktop] Frame error: {e}", flush=True)
        elapsed = time.time() - t0
        rem = interval - elapsed
        if rem > 0:
            time.sleep(rem)
    out.release()
    print(f"[Desktop] Recording stopped. Total frames: {frame_count}", flush=True)

def main():
    global desktop_running
    print("=== INITIALIZING RECOVERY 06 CONTINUOUS RECORDINGS ===", flush=True)

    # 1. Clean previous recordings on Android
    subprocess.run(["adb", "-s", DEVICE, "shell", "rm", "-f", ANDROID_REMOTE_PATH], capture_output=True)

    # 2. Launch Android screen recording
    print(f"[Android] Launching screenrecord to {ANDROID_REMOTE_PATH}...", flush=True)
    android_cmd = [
        "adb", "-s", DEVICE, "shell",
        "screenrecord", "--bit-rate", "6000000", "--time-limit", "0", ANDROID_REMOTE_PATH
    ]
    android_proc = subprocess.Popen(android_cmd)
    time.sleep(1.5)

    # 3. Launch Desktop screen recording in thread
    desktop_thread = threading.Thread(target=record_desktop)
    desktop_thread.start()

    print("\n>>> BOTH RECORDERS ARE ACTIVE AND RECORDING LIVE <<<", flush=True)
    print(f"Watch for stop signal: {STOP_FLAG}", flush=True)

    try:
        while True:
            if os.path.exists(STOP_FLAG):
                print("\nStop flag detected! Stopping recordings...", flush=True)
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nKeyboardInterrupt detected! Stopping recordings...", flush=True)

    # Stop Desktop recording
    desktop_running = False
    desktop_thread.join()

    # Stop Android recording
    print("[Android] Stopping screenrecord...", flush=True)
    subprocess.run(["adb", "-s", DEVICE, "shell", "pkill", "-2", "screenrecord"], capture_output=True)
    try:
        android_proc.wait(timeout=5)
    except Exception:
        subprocess.run(["adb", "-s", DEVICE, "shell", "pkill", "-9", "screenrecord"], capture_output=True)

    time.sleep(2.0)

    # Pull Android video to local evidence directory
    print(f"[Android] Pulling recording to {ANDROID_LOCAL_PATH}...", flush=True)
    subprocess.run(["adb", "-s", DEVICE, "pull", ANDROID_REMOTE_PATH, ANDROID_LOCAL_PATH])

    if os.path.exists(ANDROID_LOCAL_PATH):
        size = os.path.getsize(ANDROID_LOCAL_PATH)
        print(f"[Android] Pulled successfully! Size: {size} bytes", flush=True)
    else:
        print("[Android] FAILED to pull recording!", flush=True)

    if os.path.exists(PCB_LOCAL_PATH):
        size = os.path.getsize(PCB_LOCAL_PATH)
        print(f"[Desktop] Desktop recording verified! Size: {size} bytes", flush=True)

    print("\n=== RECOVERY 06 RECORDING HARVEST COMPLETE ===", flush=True)

if __name__ == "__main__":
    main()
