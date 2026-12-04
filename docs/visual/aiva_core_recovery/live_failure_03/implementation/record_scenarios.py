import subprocess
import time
import os
import sys
import threading
import cv2
import numpy as np
from PIL import ImageGrab

DEVICE = "10.16.177.243:5555"
EVIDENCE_DIR = r"C:\Users\bhara\AIVA\docs\visual\aiva_core_recovery\live_failure_03\implementation\evidence\recovery_04"
os.makedirs(EVIDENCE_DIR, exist_ok=True)

class DesktopRecorder:
    def __init__(self, filename, fps=10.0):
        self.output_path = os.path.join(EVIDENCE_DIR, filename)
        self.fps = fps
        self.running = False
        self.thread = None

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._record_loop)
        self.thread.start()

    def _record_loop(self):
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(self.output_path, fourcc, self.fps, (1920, 1080))
        interval = 1.0 / self.fps
        while self.running:
            t0 = time.time()
            try:
                img = ImageGrab.grab()
                frame = np.array(img)
                frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
                frame = cv2.resize(frame, (1920, 1080))
                out.write(frame)
            except Exception as e:
                print(f"[DesktopRecorder] Frame grab error: {e}", flush=True)
            elapsed = time.time() - t0
            sleep_time = interval - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)
        out.release()
        print(f"[DesktopRecorder] Saved: {self.output_path}", flush=True)

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join()

class AndroidRecorder:
    def __init__(self, filename, time_limit=30):
        self.filename = filename
        self.remote_path = f"/sdcard/{filename}"
        self.local_path = os.path.join(EVIDENCE_DIR, filename)
        self.time_limit = time_limit
        self.proc = None

    def start(self):
        # Remove any existing file on sdcard
        subprocess.run(["adb", "-s", DEVICE, "shell", "rm", "-f", self.remote_path], capture_output=True)
        # Start screenrecord in background
        cmd = ["adb", "-s", DEVICE, "shell", "screenrecord", "--time-limit", str(self.time_limit), self.remote_path]
        self.proc = subprocess.Popen(cmd)
        time.sleep(1.0) # allow recording to initialize

    def stop(self):
        if self.proc:
            # Send SIGINT to screenrecord on device
            subprocess.run(["adb", "-s", DEVICE, "shell", "pkill", "-2", "screenrecord"], capture_output=True)
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()
        time.sleep(1.5) # allow device to flush and finalize mp4 container
        # Pull file
        res = subprocess.run(["adb", "-s", DEVICE, "pull", self.remote_path, self.local_path], capture_output=True, text=True)
        print(f"[AndroidRecorder] Pulled: {self.local_path} ({res.stdout.strip()})", flush=True)
        # Clean remote
        subprocess.run(["adb", "-s", DEVICE, "shell", "rm", "-f", self.remote_path], capture_output=True)

def adb_cmd(cmd_list):
    res = subprocess.run(["adb", "-s", DEVICE] + cmd_list, capture_output=True, text=True)
    return res.stdout.strip(), res.stderr.strip()

def ensure_aiva_foreground():
    # Force stop target apps that might be open
    for app in ["com.vivo.calculator", "com.vivo.gallery", "com.android.camera", "com.android.settings"]:
        adb_cmd(["shell", "am", "force-stop", app])
    # Bring AIVA to foreground
    adb_cmd(["shell", "monkey", "-p", "com.aiva.personal.ai", "-c", "android.intent.category.LAUNCHER", "1"])
    time.sleep(1.5)

def run_scenarios():
    print("=== STARTING RECOVERY 04 RECORDED SCENARIOS ===", flush=True)

    # -------------------------------------------------------------
    # Scenario 1: Android App Launch (Calculator) -> android_app_launch.mp4
    # -------------------------------------------------------------
    print("\n--- Running Scenario 1: Android App Launch (Calculator) ---", flush=True)
    ensure_aiva_foreground()
    rec1 = AndroidRecorder("android_app_launch.mp4", time_limit=25)
    rec1.start()
    
    # 1. Wake word
    print("Injecting wake-word 'AIVA'...", flush=True)
    adb_cmd(["shell", "am", "broadcast", "-a", "com.aiva.action.VOICE_COMMAND", "-p", "com.aiva.personal.ai", "--es", "command", "AIVA"])
    time.sleep(2.0)

    # 2. Command
    print("Injecting voice command 'open calculator'...", flush=True)
    adb_cmd(["shell", "am", "broadcast", "-a", "com.aiva.action.VOICE_COMMAND", "-p", "com.aiva.personal.ai", "--es", "command", "'open calculator'"])
    time.sleep(5.0)

    rec1.stop()
    print("Scenario 1 finished.\n", flush=True)

    # -------------------------------------------------------------
    # Scenario 2: Non-existent application -> android_invalid_app.mp4
    # -------------------------------------------------------------
    print("\n--- Running Scenario 2: Non-existent application ---", flush=True)
    ensure_aiva_foreground()
    rec2 = AndroidRecorder("android_invalid_app.mp4", time_limit=25)
    rec2.start()

    # 1. Wake word
    print("Injecting wake-word 'AIVA'...", flush=True)
    adb_cmd(["shell", "am", "broadcast", "-a", "com.aiva.action.VOICE_COMMAND", "-p", "com.aiva.personal.ai", "--es", "command", "AIVA"])
    time.sleep(2.0)

    # 2. Non-existent app command
    print("Injecting voice command 'open supercalifragilistic'...", flush=True)
    adb_cmd(["shell", "am", "broadcast", "-a", "com.aiva.action.VOICE_COMMAND", "-p", "com.aiva.personal.ai", "--es", "command", "'open supercalifragilistic'"])
    time.sleep(6.0)

    rec2.stop()
    print("Scenario 2 finished.\n", flush=True)

    # -------------------------------------------------------------
    # Scenario 3: Explicit PC-B Launch (Notepad) -> pc_b_notepad_execution.mp4
    # -------------------------------------------------------------
    print("\n--- Running Scenario 3: Explicit PC-B Launch (Notepad) ---", flush=True)
    subprocess.run(["powershell", "-Command", "Stop-Process -Name notepad -Force -ErrorAction SilentlyContinue"], capture_output=True)
    ensure_aiva_foreground()
    rec_pc3 = DesktopRecorder("pc_b_notepad_execution.mp4", fps=10.0)
    rec_pc3.start()

    # 1. Wake word
    adb_cmd(["shell", "am", "broadcast", "-a", "com.aiva.action.VOICE_COMMAND", "-p", "com.aiva.personal.ai", "--es", "command", "AIVA"])
    time.sleep(2.0)

    # 2. Command
    print("Injecting voice command 'open notepad on PC-B'...", flush=True)
    adb_cmd(["shell", "am", "broadcast", "-a", "com.aiva.action.VOICE_COMMAND", "-p", "com.aiva.personal.ai", "--es", "command", "'open notepad on PC-B'"])
    time.sleep(6.0)

    rec_pc3.stop()
    print("Scenario 3 finished.\n", flush=True)

    # -------------------------------------------------------------
    # Scenario 4: Second PC-B Launch (Calculator) -> pc_b_application_launch.mp4
    # -------------------------------------------------------------
    print("\n--- Running Scenario 4: Second PC-B Launch (Calculator) ---", flush=True)
    subprocess.run(["powershell", "-Command", "Stop-Process -Name CalculatorApp, calc -Force -ErrorAction SilentlyContinue"], capture_output=True)
    ensure_aiva_foreground()
    rec_pc4 = DesktopRecorder("pc_b_application_launch.mp4", fps=10.0)
    rec_pc4.start()

    # 1. Wake word
    adb_cmd(["shell", "am", "broadcast", "-a", "com.aiva.action.VOICE_COMMAND", "-p", "com.aiva.personal.ai", "--es", "command", "AIVA"])
    time.sleep(2.0)

    # 2. Command
    print("Injecting voice command 'open calculator on PC-B'...", flush=True)
    adb_cmd(["shell", "am", "broadcast", "-a", "com.aiva.action.VOICE_COMMAND", "-p", "com.aiva.personal.ai", "--es", "command", "'open calculator on PC-B'"])
    time.sleep(6.0)

    rec_pc4.stop()
    print("Scenario 4 finished.\n", flush=True)

    # -------------------------------------------------------------
    # Scenarios 5 & 6: Cross-Device Isolation -> cross_device_routing_android.mp4 & cross_device_routing_pc.mp4
    # -------------------------------------------------------------
    print("\n--- Running Scenarios 5 & 6: Cross-Device Isolation (Camera Launch) ---", flush=True)
    # Ensure camera closed on phone, notepad/calc closed on PC
    subprocess.run(["powershell", "-Command", "Stop-Process -Name notepad, CalculatorApp -Force -ErrorAction SilentlyContinue"], capture_output=True)
    ensure_aiva_foreground()

    rec_cross_android = AndroidRecorder("cross_device_routing_android.mp4", time_limit=25)
    rec_cross_pc = DesktopRecorder("cross_device_routing_pc.mp4", fps=10.0)

    rec_cross_android.start()
    rec_cross_pc.start()

    # 1. Wake word
    adb_cmd(["shell", "am", "broadcast", "-a", "com.aiva.action.VOICE_COMMAND", "-p", "com.aiva.personal.ai", "--es", "command", "AIVA"])
    time.sleep(2.0)

    # 2. Command for Mobile only
    print("Injecting voice command 'open camera'...", flush=True)
    adb_cmd(["shell", "am", "broadcast", "-a", "com.aiva.action.VOICE_COMMAND", "-p", "com.aiva.personal.ai", "--es", "command", "'open camera'"])
    time.sleep(6.0)

    rec_cross_android.stop()
    rec_cross_pc.stop()
    print("Scenarios 5 & 6 finished.\n", flush=True)

    print("=== ALL RECORDINGS COMPLETED SUCCESSFULLY ===", flush=True)

if __name__ == "__main__":
    run_scenarios()
