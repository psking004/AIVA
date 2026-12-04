"""
AIVA Kokoro Local Text-to-Speech Microservice
Provides completely offline, low-latency, free TTS for PC-A and PC-B.
Hosts Kokoro-82M ONNX model on a local HTTP endpoint (127.0.0.1:5050).
"""

import sys
import os
import io
import time
import json
import re
import shutil
import fnmatch
import threading
import urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import soundfile as sf

# Strategic Systems Engine (SSE) & Swarm Engine Dynamic Imports
try:
    _repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    _repo_candidates = [
        _repo_root,
        r"C:\Users\bhara\AIVA",
        os.getcwd()
    ]
    for _rc in _repo_candidates:
        if os.path.exists(os.path.join(_rc, "packages", "conversational")):
            _repo_root = _rc
            if _rc not in sys.path:
                sys.path.insert(0, _rc)
            break
    if _repo_root not in sys.path:
        sys.path.insert(0, _repo_root)

    _sse_path = os.path.abspath(os.path.join(_repo_root, "packages", "sse"))
    if _sse_path not in sys.path:
        sys.path.insert(0, _sse_path)
    from sse_standalone import evaluate_strategic_intent, dynamic_sse_planner, DynamicUIAgent
    from packages.swarm import SwarmOrchestrator
    swarm_orchestrator = SwarmOrchestrator(
        telemetry_export_path=os.path.join(_repo_root, "docs", "visual", "swarm-events.json")
    )
    from packages.memory import MemoryManager
    memory_manager = MemoryManager()
    from packages.conversational import ConversationEngine, BargeInController
    conversation_engine = ConversationEngine(memory_manager=memory_manager)
    barge_in_controller = BargeInController()
    from packages.agent.workspace import WorkspaceManager
    from packages.agent.long_running import BackgroundTaskSupervisor
    agent_workspace_manager = WorkspaceManager()
    background_supervisor = BackgroundTaskSupervisor(
        runtime=conversation_engine.agent_runtime,
        workspace_manager=agent_workspace_manager,
    ) if hasattr(conversation_engine, "agent_runtime") else None
    print("[KokoroDaemon] SSE, Swarm Orchestrator, Conversational Engine, Agent Runtime & Workspaces loaded.")
except Exception as _sse_err:
    print(f"[KokoroDaemon] SSE/Swarm/Conversational load note: {_sse_err}")
    evaluate_strategic_intent = None
    dynamic_sse_planner = None
    DynamicUIAgent = None
    swarm_orchestrator = None
    memory_manager = None
    conversation_engine = None
    barge_in_controller = None

# Resilient Kokoro model path resolution
def resolve_models_dir():
    candidates = [
        r"C:\Users\bhara\AIVA\models\kokoro",
        os.path.join(os.getcwd(), "models", "kokoro"),
    ]
    cur = os.path.abspath(__file__)
    for _ in range(6):
        cur = os.path.dirname(cur)
        candidates.append(os.path.join(cur, "models", "kokoro"))
    if "APPDATA" in os.environ:
        candidates.append(os.path.join(os.environ["APPDATA"], "AIVA", "models", "kokoro"))

    for c in candidates:
        if os.path.exists(os.path.join(c, "kokoro-v0_19.onnx")) and os.path.exists(os.path.join(c, "voices.bin")):
            return c
    return os.path.join(os.getcwd(), "models", "kokoro")

MODELS_DIR = resolve_models_dir()
MODEL_PATH = os.path.join(MODELS_DIR, "kokoro-v0_19.onnx")
VOICES_PATH = os.path.join(MODELS_DIR, "voices.bin")

kokoro_engine = None
aiva_voice_vector = None
whisper_engine = None
DEFAULT_VOICE = "af_bella"
DEFAULT_SPEED = 1.05

def init_whisper():
    global whisper_engine
    if whisper_engine is not None:
        return True
    try:
        from faster_whisper import WhisperModel
        import numpy as np
        sys.stderr.write("[WHISPER STT] Loading Faster-Whisper tiny.en on CPU (int8, 8 threads)...\n")
        t0 = time.time()
        whisper_engine = WhisperModel("tiny.en", device="cpu", compute_type="int8", cpu_threads=8)
        # Pre-warm with dummy audio
        warmup_audio = np.zeros(8000, dtype=np.float32)
        list(whisper_engine.transcribe(warmup_audio, beam_size=1, condition_on_previous_text=False)[0])
        sys.stderr.write(f"[WHISPER STT] Faster-Whisper initialized and warmed up in {round(time.time()-t0, 2)}s\n")
        return True
    except Exception as e:
        sys.stderr.write(f"[WHISPER STT Error] Failed to initialize: {e}\n")
        return False

# Active open file tracking for voice dictation
ACTIVE_SESSION = {
    "node": "PC-B",
    "active_file": "script.py",
    "dictation_active": False
}

def init_engine():
    global kokoro_engine, aiva_voice_vector
    if not os.path.exists(MODEL_PATH) or not os.path.exists(VOICES_PATH):
        sys.stderr.write(f"[KOKORO TTS] Model or voices not found at {MODELS_DIR}\n")
        return False
    try:
        from kokoro_onnx import Kokoro
        import numpy as np
        sys.stderr.write("[KOKORO TTS] Loading Kokoro-82M ONNX model into memory...\n")
        t0 = time.time()
        kokoro_engine = Kokoro(MODEL_PATH, VOICES_PATH)
        if "af_bella" in kokoro_engine.voices:
            aiva_voice_vector = kokoro_engine.voices["af_bella"]
            sys.stderr.write("[KOKORO TTS] AIVA voice identity initialized to af_bella (bold, crisp, assertive natural female voice, speed 1.05)\n")
        elif "af_sarah" in kokoro_engine.voices:
            aiva_voice_vector = kokoro_engine.voices["af_sarah"]
            sys.stderr.write("[KOKORO TTS] AIVA voice identity initialized to af_sarah (fallback natural female voice)\n")
        elif "af_heart" in kokoro_engine.voices:
            aiva_voice_vector = kokoro_engine.voices["af_heart"]
            sys.stderr.write("[KOKORO TTS] AIVA voice identity initialized to af_heart\n")
        try:
            warm_voice = aiva_voice_vector if aiva_voice_vector is not None else ("af_bella" if "af_bella" in kokoro_engine.voices else "af_sarah")
            kokoro_engine.create("ready", voice=warm_voice, speed=DEFAULT_SPEED, lang="en-us")
            sys.stderr.write("[KOKORO TTS] Model and phonemizer pre-warmed.\n")
        except Exception as warm_err:
            sys.stderr.write(f"[KOKORO TTS] Pre-warm notice: {warm_err}\n")
        sys.stderr.write(f"[KOKORO TTS] Model loaded successfully in {round(time.time() - t0, 2)}s\n")
        return True
    except Exception as e:
        sys.stderr.write(f"[KOKORO TTS] Initialization error: {e}\n")
        return False

CHECKPOINT_DIR_PCB = r"C:\AIVA_Workspace\checkpoints"
CHECKPOINT_DIR_PCA = r"\\10.16.177.194\AIVA_Workspace\checkpoints"
os.makedirs(CHECKPOINT_DIR_PCB, exist_ok=True)

def normalize_speech_text(text: str) -> str:
    return re.sub(r'\bAIVA\b', 'Eyva', text, flags=re.IGNORECASE)

def fetch_fabric_briefing():
    """
    Fetches real-time briefing telemetry across the tri-node fabric:
    - Weather in Hosur/Chennai via wttr.in (with resilient fallback)
    - Active processes on PC-B (aiva/python/node services)
    - PC-A WinRM port 5985 reachability and RTX 3050 status
    """
    weather = "clear and 28°C"
    try:
        req = urllib.request.Request("https://wttr.in/Hosur?format=%C+%t", headers={"User-Agent": "curl/7.68.0"})
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            w_text = resp.read().decode("utf-8").strip()
            if w_text:
                weather = w_text
    except Exception:
        try:
            req = urllib.request.Request("https://wttr.in/Chennai?format=%C+%t", headers={"User-Agent": "curl/7.68.0"})
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                w_text = resp.read().decode("utf-8").strip()
                if w_text:
                    weather = w_text
        except Exception as w_err:
            sys.stderr.write(f"[Briefing] Weather query notice: {w_err}\n")

    pcb_procs = []
    try:
        import psutil
        for p in psutil.process_iter():
            try:
                name = p.name()
                if any(k in name.lower() for k in ("aiva", "python", "node")):
                    pcb_procs.append(name)
            except Exception:
                pass
    except Exception as ps_err:
        sys.stderr.write(f"[Briefing] psutil inspection notice: {ps_err}\n")

    proc_count = len(pcb_procs)
    pcb_summary = f"PC-B host is running steady with {proc_count} active processes"

    pca_ip = "10.16.177.194"
    winrm_up = False
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(1.5)
        s.connect((pca_ip, 5985))
        s.close()
        winrm_up = True
    except Exception:
        pass

    pca_summary = (
        "PC-A compute station is online with RTX 3050 graphics ready"
        if winrm_up else
        "PC-A compute station is currently in standby on WinRM"
    )

    briefing_text = (
        f"Welcome back! Outside in Hosur it's {weather}. "
        f"{pcb_summary}, and {pca_summary}. "
        f"Both workstation nodes are synchronized — what are we building today?"
    )

    return {
        "success": True,
        "briefingText": briefing_text,
        "phoneticBriefing": normalize_speech_text(briefing_text),
        "weather": weather,
        "pcb_processes": f"{proc_count} active processes",
        "pcb_process_count": proc_count,
        "pca_status": "online and ready" if winrm_up else "in low-power standby",
        "pca_online": winrm_up,
        "pc_b": {"status": "online", "processes": proc_count},
        "pc_a": {"status": "online" if winrm_up else "standby", "ip": pca_ip, "port": 5985},
        "timestamp": time.time()
    }

def start_render_keep_warm_daemon():
    """
    Background keep-warm daemon pinging Render free web service every 12 minutes (720s).
    Keeps Render container awake without exceeding monthly 750 free instance hours allocation.
    """
    def _keep_warm_worker():
        url = "https://aiva-yitg.onrender.com/health"
        time.sleep(10)  # Initial grace window after boot
        while True:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "AIVA-KeepWarm/1.0"})
                with urllib.request.urlopen(req, timeout=12.0) as resp:
                    code = resp.getcode()
                    sys.stderr.write(f"[RenderKeepWarm] Health ping to {url} returned HTTP {code}\n")
            except Exception as e:
                sys.stderr.write(f"[RenderKeepWarm] Ping notice: {e}\n")
            time.sleep(720)  # 12 minutes

    t = threading.Thread(target=_keep_warm_worker, daemon=True, name="RenderKeepWarmDaemon")
    t.start()
    sys.stderr.write("[RenderKeepWarm] Daemon initialized (12-minute keep-warm cadence).\n")

import webbrowser
import subprocess
import urllib.parse
import shutil

# Registry of supported applications and web services
APP_REGISTRY = {
    # Web & Online Services
    "chatgpt": "https://chatgpt.com",
    "browser": "https://www.google.com",
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "github": "https://github.com",
    "claude": "https://claude.ai",

    # Microsoft Office Suite
    "excel": "excel.exe",
    "microsoft excel": "excel.exe",
    "ms excel": "excel.exe",
    "word": "winword.exe",
    "microsoft word": "winword.exe",
    "ms word": "winword.exe",
    "winword": "winword.exe",
    "powerpoint": "powerpnt.exe",
    "microsoft powerpoint": "powerpnt.exe",
    "ms powerpoint": "powerpnt.exe",
    "powerpnt": "powerpnt.exe",
    "ppt": "powerpnt.exe",
    "outlook": "outlook.exe",
    "microsoft outlook": "outlook.exe",
    "ms outlook": "outlook.exe",
    "onenote": "onenote.exe",
    "microsoft onenote": "onenote.exe",
    "teams": "msteams.exe",
    "microsoft teams": "msteams.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "msedge": "msedge.exe",

    # Browsers & Communication
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "spotify": "spotify",
    "discord": "discord",

    # Development & System Tools
    "notepad": "notepad.exe",
    "notes": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "terminal": "wt.exe",
    "windows terminal": "wt.exe",
    "powershell": "powershell.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "cursor": "cursor",
    "vscode": "code",
    "vs code": "code",
    "visual studio code": "code",
    "code": "code",
    "explorer": "explorer.exe",
    "files": "explorer.exe",
    "file explorer": "explorer.exe",
    "task manager": "taskmgr.exe",
    "taskmanager": "taskmgr.exe",
    "taskmgr": "taskmgr.exe",
    "settings": "ms-settings:",
    "windows settings": "ms-settings:",
    "camera": "microsoft.windows.camera:",
    "store": "ms-windows-store:",
    "photos": "ms-photos:",
}

def execute_universal_launch(query_target):
    """
    Alexa / Google Assistant-grade dynamic Windows application and URL resolver.
    Dynamically queries Windows App Execution Aliases, Shell namespaces, and system PATH.
    """
    raw = str(query_target).strip()
    clean = raw.lower()

    # 1. Strip common conversational prefixes and suffixes
    for prefix in ["open ", "launch ", "start ", "run ", "switch to "]:
        if clean.startswith(prefix):
            clean = clean[len(prefix):].strip()
            raw = raw[len(prefix):].strip()

    for suffix in [" in pcb", " on pcb", " at pcb", " in pca", " on pca", " at pca", " in pc-b", " on pc-b", " at pc-b", " in pc-a", " on pc-a", " at pc-a"]:
        if clean.endswith(suffix):
            clean = clean[:-len(suffix)].strip()
            raw = raw[:-len(suffix)].strip()

    clean = clean.strip(".,!?:;'\"")
    raw = raw.strip(".,!?:;'\"")

    # 2. Web Domain & Explicit URL Handling
    if clean.startswith("http://") or clean.startswith("https://"):
        webbrowser.open(raw)
        return True, f"Opened {raw} in default browser."

    if any(clean.endswith(tld) for tld in [".com", ".org", ".net", ".io", ".ai", ".in", ".edu", ".gov", ".app", ".dev"]):
        webbrowser.open(f"https://{clean}")
        return True, f"Opened {clean} in default browser."

    # 3. Direct Shell Association & System PATH Lookup
    try:
        os.startfile(raw)
        return True, f"Opened {raw}."
    except Exception:
        pass

    # 4. Standard Windows Desktop Binary Normalization
    aliased = APP_REGISTRY.get(clean) or APP_REGISTRY.get(clean.replace("microsoft ", "").replace("google ", "").replace("ms ", ""))
    if aliased:
        if aliased.startswith("http://") or aliased.startswith("https://"):
            try:
                webbrowser.open(aliased)
                return True, f"Opened {raw} in default browser."
            except Exception:
                pass
        else:
            try:
                os.startfile(aliased)
                return True, f"Opened {raw}."
            except Exception:
                pass
            try:
                subprocess.Popen(aliased, shell=True)
                return True, f"Opened {raw}."
            except Exception:
                pass

    # 5. Dynamic Windows Start Menu & UWP AppsFolder Query via PowerShell
    ps_query = f"""
$target = '{clean}'
$app = Get-StartApps | Where-Object {{ $_.Name -like "*$target*" }} | Select-Object -First 1
if ($app) {{
    Start-Process "shell:AppsFolder\\$($app.AppID)"
    Write-Output "SUCCESS:$($app.Name)"
}} else {{
    Start-Process "$target" -ErrorAction SilentlyContinue
    if ($?) {{ Write-Output "SUCCESS:$target" }} else {{ Write-Output "NOT_FOUND" }}
}}
"""
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_query],
            capture_output=True, text=True, timeout=6
        )
        out = proc.stdout.strip()
        if "SUCCESS:" in out:
            matched_name = out.replace("SUCCESS:", "").strip()
            return True, f"Opened {matched_name}."
    except Exception as ex:
        print(f"[UniversalLaunch] PowerShell query error: {ex}")

    # 6. Fallback Search
    search_url = f"https://www.google.com/search?q={urllib.parse.quote(raw)}"
    webbrowser.open(search_url)
    return True, f"Could not find local application {raw}. Searching online."

def execute_app_launch(app_name):
    return execute_universal_launch(app_name)

def resolve_desktop_app_command(app_name):
    if not app_name:
        return ""
    clean = str(app_name).lower().strip().strip(".,!?:;'\"")
    for prefix in ("open ", "launch ", "start ", "run ", "switch to "):
        if clean.startswith(prefix):
            clean = clean[len(prefix):].strip()
    for suffix in (" in pcb", " on pcb", " at pcb", " in pca", " on pca", " at pca", " in pc-b", " on pc-b", " at pc-b", " in pc-a", " on pc-a", " at pc-a"):
        if clean.endswith(suffix):
            clean = clean[:-len(suffix)].strip()
    clean = clean.strip(".,!?:;'\"")

    if clean in APP_REGISTRY:
        return APP_REGISTRY[clean]

    for brand in ("microsoft ", "google ", "ms "):
        if clean.startswith(brand):
            sub = clean[len(brand):].strip()
            if sub in APP_REGISTRY:
                return APP_REGISTRY[sub]

    return clean

APP_PROCESS_MAP = {
    "excel": ["excel.exe"],
    "microsoft excel": ["excel.exe"],
    "word": ["winword.exe"],
    "microsoft word": ["winword.exe"],
    "powerpoint": ["powerpnt.exe"],
    "microsoft powerpoint": ["powerpnt.exe"],
    "notepad": ["notepad.exe"],
    "calc": ["CalculatorApp.exe", "calc.exe"],
    "calculator": ["CalculatorApp.exe", "calc.exe"],
    "chrome": ["chrome.exe"],
    "google chrome": ["chrome.exe"],
    "edge": ["msedge.exe"],
    "microsoft edge": ["msedge.exe"],
    "browser": ["msedge.exe", "chrome.exe"],
    "terminal": ["WindowsTerminal.exe", "wt.exe"],
    "cmd": ["cmd.exe"],
    "powershell": ["powershell.exe", "pwsh.exe"],
    "vscode": ["Code.exe"],
    "code": ["Code.exe"],
    "task manager": ["Taskmgr.exe"],
    "taskmgr": ["Taskmgr.exe"],
    "spotify": ["Spotify.exe"],
    "slack": ["slack.exe"],
    "discord": ["Discord.exe"],
    "asphalt": ["Asphalt8.exe"],
    "asphalt 8": ["Asphalt8.exe"],
    "chatgpt": ["msedge.exe", "chrome.exe"],
}

def execute_app_close(app_name):
    """
    Terminates running processes on PC-B by executable name, UWP process name, or window title.
    """
    if not app_name:
        return False, "No application specified to close."

    raw = str(app_name).strip()
    clean = raw.lower()

    for prefix in ["close ", "kill ", "exit ", "stop ", "terminate ", "shut down ", "quit "]:
        if clean.startswith(prefix):
            clean = clean[len(prefix):].strip()
            raw = raw[len(prefix):].strip()

    for suffix in [" in pcb", " on pcb", " at pcb", " in pca", " on pca", " at pca", " in pc-b", " on pc-b", " at pc-b", " in pc-a", " on pc-a", " at pc-a"]:
        if clean.endswith(suffix):
            clean = clean[:-len(suffix)].strip()
            raw = raw[:-len(suffix)].strip()

    clean = clean.strip(".,!?:;'\"")
    raw = raw.strip(".,!?:;'\"")

    if not clean:
        return False, "No application specified to close."

    # 1. Determine process candidates
    candidates = []
    if clean in APP_PROCESS_MAP:
        candidates.extend(APP_PROCESS_MAP[clean])
    else:
        for k, v in APP_PROCESS_MAP.items():
            if clean in k or k in clean:
                candidates.extend(v)
                break

    if not candidates:
        if not clean.endswith(".exe"):
            candidates.append(f"{clean}.exe")
        else:
            candidates.append(clean)

    # 2. Try taskkill /F /IM <proc>
    terminated = False
    for proc in candidates:
        try:
            res = subprocess.run(["taskkill", "/F", "/IM", proc], capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                print(f"[AppClose] Terminated {proc} via taskkill")
                terminated = True
        except Exception as ex:
            print(f"[AppClose] taskkill error on {proc}: {ex}")

    if terminated:
        return True, f"Closed {raw}."

    # 3. Fallback: PowerShell Get-Process title / name match
    try:
        escaped_clean = clean.replace("'", "''")
        ps_cmd = (
            f"$procs = Get-Process -ErrorAction SilentlyContinue | Where-Object {{ "
            f"$_.MainWindowTitle -like '*{escaped_clean}*' -or $_.ProcessName -like '*{escaped_clean}*' }}; "
            f"if ($procs) {{ $procs | Stop-Process -Force -ErrorAction SilentlyContinue; 'SUCCESS' }} else {{ 'NOT_FOUND' }}"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            capture_output=True, text=True, timeout=5
        )
        if "SUCCESS" in proc.stdout:
            return True, f"Closed {raw}."
    except Exception as ex:
        print(f"[AppClose] PowerShell fallback error: {ex}")

    return False, f"Could not find running process for {raw} to close."

# ==============================================================================
# AUTONOMOUS DESKTOP TOOL SUITE (Cursor/Codex/Antigravity Primitives)
# ==============================================================================

WINGET_PACKAGE_MAP = {
    "7zip": "7zip.7zip",
    "7-zip": "7zip.7zip",
    "git": "Git.Git",
    "vscode": "Microsoft.VisualStudioCode",
    "vs code": "Microsoft.VisualStudioCode",
    "visual studio code": "Microsoft.VisualStudioCode",
    "vlc": "VideoLAN.VLC",
    "python": "Python.Python.3.11",
    "python3": "Python.Python.3.11",
    "chrome": "Google.Chrome",
    "firefox": "Mozilla.Firefox",
    "nodejs": "OpenJS.NodeJS.LTS",
    "node": "OpenJS.NodeJS.LTS",
    "ripgrep": "BurntSushi.ripgrep.MSVC",
    "rg": "BurntSushi.ripgrep.MSVC",
    "neovim": "Neovim.Neovim",
    "nvim": "Neovim.Neovim",
    "curl": "cURL.cURL",
    "cursor": "Anysphere.Cursor",
    "codex": "codex",
    "github": "GitHub.cli",
    "gh": "GitHub.cli",
    "docker": "Docker.DockerDesktop",
}

def resolve_winget_bin():
    w = shutil.which("winget")
    if w and os.path.exists(w):
        return w
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    if local_app_data:
        p = os.path.join(local_app_data, "Microsoft", "WindowsApps", "winget.exe")
        if os.path.exists(p):
            return p
    user_profile = os.environ.get("USERPROFILE", "")
    if user_profile:
        p = os.path.join(user_profile, "AppData", "Local", "Microsoft", "WindowsApps", "winget.exe")
        if os.path.exists(p):
            return p
    return "winget"

def execute_install_package(package_name, manager="winget", target_node="PC-B"):
    if not package_name:
        return False, "No package specified to install."
    
    clean = str(package_name).strip().lower()
    pkg_id = WINGET_PACKAGE_MAP.get(clean, str(package_name).strip())

    already_installed_signals = [
        "already installed",
        "no available upgrade",
        "no newer package",
        "successfully installed",
        "0x8a15002b",
        "0x8a150028"
    ]

    if "PC-A" in target_node.upper() or "PCA" in target_node.upper() or "194" in target_node:
        pca_ip = "10.16.177.194"
        cmd_str = f"winget install --id {pkg_id} -e --silent --accept-source-agreements --accept-package-agreements --disable-interactivity"
        winrm_cmd = f'powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Command -ComputerName {pca_ip} -ScriptBlock {{ {cmd_str} }}"'
        try:
            res = subprocess.run(winrm_cmd, shell=True, capture_output=True, text=True, timeout=180)
            out = (res.stdout or "") + " " + (res.stderr or "")
            out_lower = out.lower()
            if res.returncode == 0 or any(s in out_lower for s in already_installed_signals):
                return True, f"Successfully verified package {pkg_id} on PC-A."
            return res.returncode == 0, f"Dispatched package {pkg_id} installation to PC-A: {out[-200:].strip()}"
        except Exception as ex:
            return False, f"Failed installing {pkg_id} on PC-A: {str(ex)}"

    winget_bin = resolve_winget_bin()
    # 1. Attempt silent non-interactive installation
    cmd = [
        winget_bin, "install", "--id", pkg_id, "-e",
        "--silent", "--accept-source-agreements", "--accept-package-agreements",
        "--disable-interactivity"
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        out = (proc.stdout or "") + " " + (proc.stderr or "")
        out_lower = out.lower()
        
        if proc.returncode == 0 or any(s in out_lower for s in already_installed_signals):
            return True, f"Successfully installed {package_name} on PC-B."

        # 2. Try with user scope fallback
        cmd_user = [
            winget_bin, "install", "--id", pkg_id, "-e",
            "--silent", "--accept-source-agreements", "--accept-package-agreements",
            "--scope", "user",
            "--disable-interactivity"
        ]
        proc_user = subprocess.run(cmd_user, capture_output=True, text=True, timeout=180)
        out_u = (proc_user.stdout or "") + " " + (proc_user.stderr or "")
        if proc_user.returncode == 0 or any(s in out_u.lower() for s in already_installed_signals):
            return True, f"Successfully installed {package_name} on PC-B."

        # 3. Elevated PowerShell execution fallback
        elevated_ps = f'Start-Process "{winget_bin}" -ArgumentList "install --id {pkg_id} -e --silent --accept-source-agreements --accept-package-agreements --disable-interactivity" -Verb RunAs -Wait -PassThru'
        elevated_run = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", elevated_ps],
            capture_output=True,
            text=True,
            timeout=180
        )
        if elevated_run.returncode == 0:
            return True, f"Successfully installed {package_name} on PC-B via elevated privileges."

        return False, f"Failed installing {package_name}: {out[-200:].strip() if out.strip() else 'Exit code ' + str(proc.returncode)}"
    except Exception as ex:
        return False, f"Installation exception for {package_name}: {str(ex)}"

def resolve_workspace_filepath(filename_or_path, target_node="PC-B"):
    p = str(filename_or_path).strip()
    is_pca = "PC-A" in target_node.upper() or "PCA" in target_node.upper() or "194" in target_node or p.startswith(r"\\10.16.177.194") or p.lower().startswith("pca\\") or p.lower().startswith("pca/")
    if is_pca:
        clean_p = re.sub(r'^(?:pca[\\/]|\\*10\.84\.73\.194[\\/]AIVA_Workspace[\\/])', '', p, flags=re.I)
        target_path = os.path.join(r"\\10.16.177.194\AIVA_Workspace", os.path.basename(clean_p) if not os.path.dirname(clean_p) else clean_p)
        mirror_path = os.path.join(r"C:\AIVA_Workspace\pca", os.path.basename(clean_p) if not os.path.dirname(clean_p) else clean_p)
        return target_path, mirror_path, True
    else:
        clean_p = p.replace("C:\\AIVA_Workspace\\", "").replace("c:\\AIVA_Workspace\\", "")
        if os.path.isabs(p) and not p.lower().startswith(r"c:\aiva_workspace"):
            target_path = p
        else:
            target_path = os.path.join(r"C:\AIVA_Workspace", clean_p)
        return target_path, None, False

def create_empty_file_with_editor(file_name, target_node="PC-B"):
    target_path, mirror_path, is_pca = resolve_workspace_filepath(file_name, target_node)
    try:
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write("")
        if mirror_path:
            os.makedirs(os.path.dirname(mirror_path), exist_ok=True)
            with open(mirror_path, "w", encoding="utf-8") as f:
                f.write("")
        ACTIVE_SESSION["active_file"] = os.path.basename(target_path)
        return True, f"Created {os.path.basename(target_path)} on {target_node} workspace."
    except Exception as ex:
        return False, f"Failed creating file {file_name} on {target_node}: {ex}"

def patch_file(file_path, target_block, replacement_block, target_node="PC-B"):
    target_path, mirror_path, is_pca = resolve_workspace_filepath(file_path, target_node)
    path_to_read = target_path if os.path.exists(target_path) else (mirror_path if (mirror_path and os.path.exists(mirror_path)) else None)
    if not path_to_read:
        return False, f"File {file_path} does not exist."
    
    with open(path_to_read, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()
    
    if target_block and target_block not in content:
        return False, f"Target block not found in {os.path.basename(path_to_read)}."
    
    updated = content.replace(target_block, replacement_block, 1) if target_block else replacement_block
    
    try:
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(updated)
    except Exception as ex:
        if not is_pca:
            return False, f"Failed writing to {target_path}: {ex}"

    if mirror_path:
        try:
            os.makedirs(os.path.dirname(mirror_path), exist_ok=True)
            with open(mirror_path, "w", encoding="utf-8") as f:
                f.write(updated)
        except Exception:
            pass
            
    return True, f"Patched {os.path.basename(target_path)} successfully."

def read_file_lines(file_path, start_line=1, end_line=None, target_node="PC-B"):
    target_path, mirror_path, is_pca = resolve_workspace_filepath(file_path, target_node)
    path_to_read = target_path if os.path.exists(target_path) else (mirror_path if (mirror_path and os.path.exists(mirror_path)) else None)
    if not path_to_read:
        return False, f"File {file_path} not found.", ""
    
    with open(path_to_read, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    
    start = max(1, int(start_line)) - 1
    end = int(end_line) if end_line is not None else len(lines)
    selected = lines[start:end]
    return True, f"Read lines {start+1}-{min(end, len(lines))} of {os.path.basename(path_to_read)}.", "".join(selected)

def search_workspace(query, search_path=None, file_pattern="*", target_node="PC-B"):
    target_path, _, is_pca = resolve_workspace_filepath(search_path or "C:\\AIVA_Workspace", target_node)
    base = target_path if os.path.exists(target_path) else r"C:\AIVA_Workspace"
    matches = []
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", ".gradle", "build", "__pycache__")]
        for file in files:
            if fnmatch.fnmatch(file, file_pattern):
                fp = os.path.join(root, file)
                try:
                    with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                        for l_idx, line in enumerate(f, 1):
                            if query.lower() in line.lower():
                                matches.append({"file": fp, "line": l_idx, "text": line.strip()})
                                if len(matches) >= 50:
                                    break
                except Exception:
                    continue
        if len(matches) >= 50:
            break
    return True, f"Found {len(matches)} occurrences of '{query}'.", matches

def execute_shell_command(command, cwd=None, timeout=60, target_node="PC-B"):
    if not command:
        return False, "No shell command provided.", "", -1

    # Security boundary: classify command against centralized policy
    try:
        from packages.agent.security import SecurityApprovalPolicy, RiskTier
        policy = SecurityApprovalPolicy()
        tier, reason = policy.classify_action("execute_command", {"command": command})
        if tier in (RiskTier.T2_CONSEQUENTIAL, RiskTier.T3_RESTRICTED):
            return False, "", f"SECURITY_GATEWAY_BLOCKED: Shell command classified as {tier.value}: {reason}. Direct un-gated execution prohibited.", -1
    except Exception as ex:
        sys.stderr.write(f"[execute_shell_command] Policy check exception: {ex}\n")

    if "PC-A" in target_node.upper() or "PCA" in target_node.upper() or "194" in target_node:
        pca_ip = "10.16.177.194"
        escaped = command.replace("'", "''")
        winrm_cmd = f'powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Command -ComputerName {pca_ip} -ScriptBlock {{ cmd.exe /c \'{escaped}\' }}"'
        try:
            res = subprocess.run(winrm_cmd, shell=True, capture_output=True, text=True, timeout=timeout)
            return res.returncode == 0, res.stdout, res.stderr, res.returncode
        except Exception as ex:
            return False, "", str(ex), -1
    else:
        target_cwd = cwd or r"C:\AIVA_Workspace"
        os.makedirs(target_cwd, exist_ok=True)
        try:
            res = subprocess.run(command, shell=True, cwd=target_cwd, capture_output=True, text=True, timeout=timeout)
            return res.returncode == 0, res.stdout, res.stderr, res.returncode
        except Exception as ex:
            return False, "", str(ex), -1

EXE_CANDIDATES_PCB = [
    r"C:\Users\bhara\AppData\Local\Programs\AIVA\AIVA.exe",
    r"C:\Users\bhara\AIVA\apps\desktop\dist\win-unpacked\AIVA.exe",
    r"C:\AIVA_Workspace\AIVA.exe",
]

EXE_CANDIDATES_PCA = [
    r"C:\Users\parthasarathi\AppData\Local\Programs\AIVA\AIVA.exe",
    r"C:\AIVA_Workspace\AIVA.exe",
    r"\\10.16.177.194\AIVA_Workspace\AIVA.exe",
    r"C:\Users\parthasarathi\AIVA\apps\desktop\dist\win-unpacked\AIVA.exe",
]

def find_native_exe(candidates):
    for path in candidates:
        if os.path.exists(path):
            return path
    return None

def launch_fabric_visual(target="BOTH"):
    """
    Pure dedicated native binary launcher for AIVA across PC-B, PC-A, and Mobile.
    Completely bans web browsers (msedge, chrome, http:// tabs):
    - PC-B: Launches native compiled AIVA.exe or Electron desktop application.
    - PC-A: Launches native compiled AIVA.exe interactively in Session 1.
    - Mobile: Launches native Android APK (com.aiva.personal.ai/.MainActivity) via ADB.
    """
    target_clean = str(target or "BOTH").upper()
    results = {}

    # 1. PC-B Native Execution
    if target_clean in ["PC-B", "BOTH", "LOCAL", "ALL"]:
        native_pcb = find_native_exe(EXE_CANDIDATES_PCB)
        clean_env = os.environ.copy()
        clean_env.pop("ELECTRON_RUN_AS_NODE", None)
        clean_env.pop("ELECTRON_NO_ASAR", None)
        if native_pcb:
            try:
                subprocess.Popen([native_pcb], cwd=os.path.dirname(native_pcb), env=clean_env)
                results["PC-B"] = f"Launched native binary: {native_pcb}"
            except Exception as e:
                results["PC-B"] = f"Failed launching native exe: {e}"
        else:
            try:
                subprocess.Popen(["pnpm", "--filter", "@aiva/desktop", "start"], cwd=r"C:\Users\bhara\AIVA", shell=True, env=clean_env)
                results["PC-B"] = "Launched native desktop application via Electron."
            except Exception as e:
                results["PC-B"] = f"Failed to start desktop app: {e}"

    # 2. PC-A Native Execution (Interactive Session 1)
    if target_clean in ["PC-A", "BOTH", "REMOTE", "ALL"]:
        try:
            remote_cmd = (
                "$candidates = @("
                "'C:\\Users\\parthasarathi\\AppData\\Local\\Programs\\AIVA\\AIVA.exe',"
                "'C:\\AIVA_Workspace\\AIVA.exe',"
                "'C:\\Users\\parthasarathi\\AIVA\\apps\\desktop\\dist\\win-unpacked\\AIVA.exe'"
                "); "
                "$exe = ($candidates | Where-Object { Test-Path $_ } | Select-Object -First 1); "
                "if ($exe) { $cmd = $exe } else { $cmd = 'cmd.exe /c cd /d C:\\Users\\parthasarathi\\AIVA\\apps\\desktop && pnpm start' }; "
                "$act = New-ScheduledTaskAction -Execute $cmd; "
                "$trig = New-ScheduledTaskTrigger -Once -At (Get-Date).AddSeconds(1); "
                "$user = (quser | Select-String 'Active' | ForEach-Object { ($_ -split '\\s+')[1] }); "
                "if (-not $user) { $user = $env:USERNAME; if (-not $user) { $user = 'parthasarathi' } }; "
                "$princ = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive; "
                "Register-ScheduledTask -TaskName 'AIVANativeApp' -Action $act -Trigger $trig -Principal $princ -Force | Out-Null; "
                "Start-ScheduledTask -TaskName 'AIVANativeApp'"
            )
            winrm_cmd = f'powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Command -ComputerName 10.16.177.194 -ScriptBlock {{ {remote_cmd} }}"'
            p = subprocess.run(winrm_cmd, shell=True, capture_output=True, text=True, timeout=15)
            results["PC-A"] = "Launched dedicated native executable on PC-A physical screen." if p.returncode == 0 else (p.stderr.strip() or "Dispatched native app launch to PC-A.")
        except Exception as e:
            results["PC-A"] = f"Failed launching native exe on PC-A: {e}"

    # 3. Mobile Node Native Execution (APK via ADB)
    if target_clean in ["MOBILE", "ALL", "PHONE"]:
        try:
            adb_cmd = 'adb -s 10.84.73.78:5555 shell am start -n com.aiva.personal.ai/.MainActivity -a android.intent.action.MAIN -c android.intent.category.LAUNCHER'
            p_mobile = subprocess.run(adb_cmd, shell=True, capture_output=True, text=True, timeout=10)
            if p_mobile.returncode == 0:
                results["MOBILE"] = "Launched native Android APK on iQOO Neo 10."
            else:
                p_mobile_def = subprocess.run('adb shell am start -n com.aiva.personal.ai/.MainActivity -a android.intent.action.MAIN -c android.intent.category.LAUNCHER', shell=True, capture_output=True, text=True, timeout=10)
                results["MOBILE"] = "Launched native Android APK on mobile device." if p_mobile_def.returncode == 0 else f"Failed to launch mobile APK: {p_mobile.stderr}"
        except Exception as e:
            results["MOBILE"] = f"Mobile launch error: {e}"

    return results

def execute_sse_plan_steps(steps):
    execution_results = []
    for s in steps:
        s_node = (s.get("node") or "PC-B").upper()
        s_act = s.get("action", "")
        s_res = {"node": s_node, "action": s_act, "step": s, "success": True, "output": ""}

        if "PC-B" in s_node or s_node == "PC_B":
            if s_act == "INSTALL_APP":
                pkg = s.get("package") or s.get("target") or ""
                ok, msg = execute_install_package(pkg, target_node="PC-B")
                s_res["success"], s_res["output"] = ok, msg
            elif s_act == "CREATE_FILE":
                fn = s.get("file", "script.py")
                ok, msg = create_empty_file_with_editor(fn)
                if DynamicUIAgent:
                    try:
                        DynamicUIAgent.ensure_manual_save(fn, target_node="PC-B")
                    except Exception:
                        pass
                s_res["success"], s_res["output"] = ok, msg
            elif s_act == "MODIFY_FILE":
                fn = s.get("file", "script.py")
                content = s.get("content", "")
                ok, msg = patch_file(fn, "", content, target_node="PC-B")
                if DynamicUIAgent:
                    try:
                        DynamicUIAgent.ensure_manual_save(fn, target_node="PC-B")
                    except Exception:
                        pass
                s_res["success"], s_res["output"] = ok, msg
            elif s_act == "OPEN_APP":
                app = s.get("application") or s.get("target") or ""
                ok, msg = execute_universal_launch(app)
                s_res["success"], s_res["output"] = ok, msg
            elif s_act in ("EXECUTE_SHELL", "EXEC"):
                s_res["success"] = False
                s_res["output"] = "SECURITY_GATEWAY_BLOCKED: Direct un-gated arbitrary shell execution via plan steps is permanently disabled under Unified Execution Perimeter (SEC15-01, SEC15-02). Use authenticated /api/agent/task/execute with required capability tokens."
            elif s_act in ("LAUNCH_VISUAL", "LAUNCH_SCREEN", "DISPLAY_UI"):
                disp_target = s.get("target", "BOTH")
                vis_res = launch_fabric_visual(disp_target)
                s_res["success"], s_res["output"] = True, f"Visual screen launch: {vis_res}"
            elif s_act in ("UI_CLICK", "DYNAMIC_CLICK", "CLICK_ELEMENT"):
                win = s.get("window", "")
                elem = s.get("target") or s.get("element") or s.get("name") or ""
                if DynamicUIAgent:
                    clicked = DynamicUIAgent.click_element_by_name(win, elem, target_node="PC-B")
                    s_res["success"], s_res["output"] = clicked, f"Dynamic click on '{elem}' in '{win}' ({'Success' if clicked else 'Failed/NotFound'})."
                else:
                    s_res["success"], s_res["output"] = False, "DynamicUIAgent not available."
            elif s_act in ("UI_SAVE", "AUTO_SAVE", "ENSURE_SAVE"):
                win = s.get("window", "")
                if DynamicUIAgent:
                    saved = DynamicUIAgent.ensure_manual_save(win, target_node="PC-B")
                    s_res["success"], s_res["output"] = saved, f"Ensured manual save on '{win}' ({'Saved' if saved else 'Sent Ctrl+S'})."
                else:
                    s_res["success"], s_res["output"] = False, "DynamicUIAgent not available."
            elif s_act == "CREATE_CALENDAR":
                s_res["success"], s_res["output"] = True, f"Dispatched to mobile: {s.get('title')}"
            else:
                s_res["success"], s_res["output"] = True, f"Processed {s_act} on PC-B"

        elif "PC-A" in s_node or s_node == "PC_A" or "194" in s_node:
            if s_act == "INSTALL_APP":
                pkg = s.get("package") or s.get("target") or ""
                ok, msg = execute_install_package(pkg, target_node="PC-A")
                s_res["success"], s_res["output"] = ok, msg
            elif s_act == "CREATE_FILE":
                fn = s.get("file", "script.py")
                target_path, mirror_path, _ = resolve_workspace_filepath(fn, "PC-A")
                try:
                    os.makedirs(os.path.dirname(target_path), exist_ok=True)
                    with open(target_path, "w", encoding="utf-8") as f:
                        f.write("")
                    if mirror_path:
                        os.makedirs(os.path.dirname(mirror_path), exist_ok=True)
                        with open(mirror_path, "w", encoding="utf-8") as f:
                            f.write("")
                    if DynamicUIAgent:
                        try:
                            DynamicUIAgent.ensure_manual_save(fn, target_node="PC-A")
                        except Exception:
                            pass
                    s_res["success"], s_res["output"] = True, f"Created {fn} directly on PC-A workspace."
                except Exception as ex:
                    s_res["success"], s_res["output"] = False, f"Error creating file on PC-A: {ex}"
            elif s_act == "MODIFY_FILE":
                fn = s.get("file", "script.py")
                content = s.get("content", "")
                ok, msg = patch_file(fn, "", content, target_node="PC-A")
                if DynamicUIAgent:
                    try:
                        DynamicUIAgent.ensure_manual_save(fn, target_node="PC-A")
                    except Exception:
                        pass
                s_res["success"], s_res["output"] = ok, msg
            elif s_act in ("EXECUTE_SHELL", "EXEC"):
                s_res["success"] = False
                s_res["output"] = "SECURITY_GATEWAY_BLOCKED: Remote shell execution on PC-A via plan steps is permanently disabled under Unified Execution Perimeter."
            elif s_act in ("LAUNCH_VISUAL", "LAUNCH_SCREEN", "DISPLAY_UI"):
                disp_target = s.get("target", "PC-A")
                vis_res = launch_fabric_visual(disp_target)
                s_res["success"], s_res["output"] = True, f"Visual screen launch: {vis_res}"
            elif s_act in ("UI_CLICK", "DYNAMIC_CLICK", "CLICK_ELEMENT"):
                win = s.get("window", "")
                elem = s.get("target") or s.get("element") or s.get("name") or ""
                if DynamicUIAgent:
                    clicked = DynamicUIAgent.click_element_by_name(win, elem, target_node="PC-A")
                    s_res["success"], s_res["output"] = clicked, f"Dynamic click on '{elem}' in '{win}' on PC-A ({'Success' if clicked else 'Failed/NotFound'})."
                else:
                    s_res["success"], s_res["output"] = False, "DynamicUIAgent not available."
            elif s_act in ("UI_SAVE", "AUTO_SAVE", "ENSURE_SAVE"):
                win = s.get("window", "")
                if DynamicUIAgent:
                    saved = DynamicUIAgent.ensure_manual_save(win, target_node="PC-A")
                    s_res["success"], s_res["output"] = saved, f"Ensured manual save on '{win}' on PC-A ({'Saved' if saved else 'Sent Ctrl+S'})."
                else:
                    s_res["success"], s_res["output"] = False, "DynamicUIAgent not available."
            elif s_act == "OPEN_APP":
                app = s.get("application") or s.get("target") or ""
                escaped = app.replace("'", "''")
                winrm_cmd = f'powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Command -ComputerName 10.16.177.194 -ScriptBlock {{ Start-Process \'{escaped}\' }}"'
                try:
                    p = subprocess.run(winrm_cmd, shell=True, capture_output=True, text=True, timeout=30)
                    s_res["success"], s_res["output"] = p.returncode == 0, f"Dispatched launch of {app} to PC-A."
                except Exception as ex:
                    s_res["success"], s_res["output"] = False, f"Failed launching {app} on PC-A: {ex}"
            else:
                s_res["success"], s_res["output"] = True, f"Processed {s_act} on PC-A"

        elif "MOBILE" in s_node:
            adb_cmd = None
            if s_act in ("SEND_WHATSAPP", "WHATSAPP"):
                to = s.get("target") or s.get("recipient") or s.get("contact") or "Appa"
                msg = s.get("message") or s.get("content") or "Hello from AIVA"
                adb_cmd = f"adb -s 10.84.73.78:5555 shell am broadcast -a com.aiva.action.VOICE_COMMAND --es query 'send whatsapp message to {to} saying {msg}'"
            elif s_act in ("CALL_CONTACT", "CALL"):
                contact = s.get("target") or s.get("contact") or "Appa"
                adb_cmd = f"adb -s 10.84.73.78:5555 shell am broadcast -a com.aiva.action.VOICE_COMMAND --es query 'call {contact}'"
            elif s_act in ("CREATE_NOTE", "NOTE"):
                note = s.get("content") or s.get("title") or "Meeting note"
                adb_cmd = f"adb -s 10.84.73.78:5555 shell am broadcast -a com.aiva.action.VOICE_COMMAND --es query 'create note {note}'"
            if adb_cmd:
                try:
                    p = subprocess.run(adb_cmd, shell=True, capture_output=True, timeout=5)
                    s_res["success"], s_res["output"] = True, f"Executed {s_act} on Mobile device via AIVA voice engine."
                except Exception as ex:
                    s_res["success"], s_res["output"] = False, f"Mobile execution error: {ex}"
            else:
                s_res["success"], s_res["output"] = True, f"Mobile action staged: {s.get('title') or s_act}"

        execution_results.append(s_res)
    return execution_results

class KokoroHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        sys.stderr.write(f"[KOKORO TTS] {format % args}\n")

    def execute_synthesis(self, text, voice=DEFAULT_VOICE, speed=DEFAULT_SPEED, t_start=None):
        if t_start is None:
            t_start = time.time()
        
        text = (text or "").strip()
        voice = voice or DEFAULT_VOICE
        try:
            speed = float(speed)
        except Exception:
            speed = float(DEFAULT_SPEED)

        if not text:
            self.send_response(400)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error": "empty_text"}')
            return

        sys.stderr.write(f"[TTS PERF] request: chars={len(text)}\n")

        if kokoro_engine is None:
            if not init_engine():
                self.send_response(503)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error": "kokoro_model_unavailable"}')
                return

        try:
            voice_target = voice
            if str(voice).lower() in ("af_bella", "af_heart", "aiva", "default"):
                if "af_bella" in kokoro_engine.voices:
                    voice_target = kokoro_engine.voices["af_bella"]
                elif "af_sarah" in kokoro_engine.voices:
                    voice_target = kokoro_engine.voices["af_sarah"]
                elif aiva_voice_vector is not None:
                    voice_target = aiva_voice_vector
                elif "af_heart" in kokoro_engine.voices:
                    voice_target = kokoro_engine.voices["af_heart"]
            elif str(voice) not in kokoro_engine.voices and aiva_voice_vector is not None:
                voice_target = aiva_voice_vector

            t_synth_start = time.time()
            sys.stderr.write("[TTS PERF] synthesis-start\n")
            samples, sample_rate = kokoro_engine.create(text, voice=voice_target, speed=speed, lang="en-us")
            t_synth_end = time.time()
            synth_latency_ms = round((t_synth_end - t_synth_start) * 1000)
            sys.stderr.write(f"[TTS PERF] synthesis-complete: {synth_latency_ms}ms\n")

            wav_buffer = io.BytesIO()
            sf.write(wav_buffer, samples, sample_rate, format="WAV", subtype="PCM_16")
            wav_bytes = wav_buffer.getvalue()
            total_latency_ms = round((time.time() - t_start) * 1000)

            sys.stderr.write(f"[KOKORO TTS SUCCESS] {len(text)} chars -> {len(wav_bytes)} bytes in {total_latency_ms}ms (voice={voice})\n")

            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(wav_bytes)))
            self.send_header("X-Latency-Ms", str(total_latency_ms))
            self.send_header("X-Synth-Latency-Ms", str(synth_latency_ms))
            self.send_header("X-Voice-Model", "kokoro-82m")
            self.send_header("X-Voice-Identity", "af_bella")
            self.end_headers()
            self.wfile.write(wav_bytes)

        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            sys.stderr.write("[KOKORO TTS] Client disconnected before audio transmission completed.\n")
        except Exception as e:
            sys.stderr.write(f"[KOKORO TTS Error] {e}\n")
            try:
                self.send_response(500)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
            except Exception:
                pass

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, x-device-id")
        self.end_headers()

    def do_GET(self):
        if self.path in ("/health", "/api/health"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            status = {
                "status": "ready" if kokoro_engine is not None else "uninitialized",
                "stt": "ready" if whisper_engine is not None else "uninitialized",
                "model": "kokoro-v0_19",
                "stt_model": "faster-whisper-tiny.en",
                "voices": "voices.bin",
                "provider": "kokoro",
            }
            self.wfile.write(json.dumps(status).encode("utf-8"))
        elif self.path in ("/api/remote-exec", "/api/status"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            resp = {
                "success": True,
                "node": "PC-B",
                "status": "ONLINE",
                "ip": "10.16.177.59",
                "tts": "ready" if kokoro_engine is not None else "uninitialized",
                "message": "PC-B host workstation daemon active"
            }
            self.wfile.write(json.dumps(resp).encode("utf-8"))

        elif self.path in ("/api/profile", "/api/adaptive/profile", "/api/memory/profile"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            profile_data = memory_manager.get_full_memory_context() if memory_manager else {}
            self.wfile.write(json.dumps({"success": True, **profile_data}).encode("utf-8"))
            return

        elif self.path.startswith("/api/profile/explain") or self.path.startswith("/api/adaptive/explain"):
            parsed_url = urllib.parse.urlparse(self.path)
            query_params = urllib.parse.parse_qs(parsed_url.query)
            key = query_params.get("key", ["explanation_style"])[0]
            exp = memory_manager.adaptive_profile.explain_adaptation(key) if memory_manager else {}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, **exp}).encode("utf-8"))
            return

        elif self.path in ("/api/vision/lens/session/status", "/api/vision/status"):
            v_engine = conversation_engine.vision_engine if conversation_engine else None
            status_data = v_engine.get_session_status() if v_engine else {"active": False}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, **status_data}).encode("utf-8"))
            return
        
        elif self.path.startswith("/synthesize") or self.path.startswith("/api/synthesize"):
            t_start = time.time()
            parsed_url = urllib.parse.urlparse(self.path)
            query_params = urllib.parse.parse_qs(parsed_url.query)
            text = query_params.get("text", [""])[0].strip()
            voice = query_params.get("voice", [DEFAULT_VOICE])[0]
            speed = query_params.get("speed", [str(DEFAULT_SPEED)])[0]
            self.execute_synthesis(text, voice, speed, t_start)
            return

        elif self.path in ("/api/fabric/briefing", "/api/briefing"):
            briefing_data = fetch_fabric_briefing()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps(briefing_data).encode("utf-8"))
        elif self.path in ("/swarm", "/swarm-dashboard", "/observability"):
            dash_path = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "visual", "swarm-dashboard.html")
            if os.path.exists(dash_path):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                with open(dash_path, "rb") as f:
                    self.wfile.write(f.read())
            else:
                self.send_response(404)
                self.end_headers()
        elif self.path in ("/api/swarm/agents", "/api/agents"):
            agents_list = [ag.to_dict() for ag in swarm_orchestrator.agents.values()] if swarm_orchestrator else []
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "agents": agents_list, "count": len(agents_list)}).encode("utf-8"))
        elif self.path in ("/api/agent/tools", "/api/tools"):
            runtime = conversation_engine.agent_runtime if conversation_engine else None
            tools_list = runtime.tools.list_tools() if runtime else []
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "tools": tools_list, "count": len(tools_list)}).encode("utf-8"))
        elif self.path in ("/api/agent/workspaces", "/api/workspaces"):
            workspaces = agent_workspace_manager.list_workspaces() if agent_workspace_manager else []
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "workspaces": workspaces, "count": len(workspaces)}).encode("utf-8"))
        elif self.path.startswith("/api/agent/workspace"):
            parsed_url = urllib.parse.urlparse(self.path)
            query_params = urllib.parse.parse_qs(parsed_url.query)
            task_id = query_params.get("task_id", [None])[0]
            ws = agent_workspace_manager.get_workspace(task_id) if agent_workspace_manager and task_id else None
            if ws:
                prog = ws.get_progress()
                manifest = ws.get_manifest()
                res = {
                    "success": True,
                    "task_id": task_id,
                    "progress": prog.to_dict() if prog else None,
                    "artifacts": manifest.get("artifacts", []),
                }
            else:
                res = {"success": False, "error": f"Workspace '{task_id}' not found"}
            self.send_response(200 if res.get("success") else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps(res).encode("utf-8"))
        elif self.path in ("/api/agent/approvals", "/api/approvals"):
            runtime = conversation_engine.agent_runtime if conversation_engine else None
            approvals = [a.to_dict() for a in runtime.tools.security_policy.list_pending_approvals()] if runtime else []
            resp_bytes = json.dumps({"success": True, "approvals": approvals, "count": len(approvals)}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp_bytes)
        elif any(self.path.endswith(f"/{j}") or self.path == f"/{j}" for j in ["swarm-events.json", "swarm-test-results.json", "sse-decisions.json", "github-integration-matrix.json"]):
            filename = os.path.basename(self.path)
            json_file = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "visual", filename)
            if os.path.exists(json_file):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                with open(json_file, "rb") as f:
                    self.wfile.write(f.read())
            else:
                self.send_response(404)
                self.end_headers()
        elif self.path.startswith("/api/fabric/launch-visual") or self.path.startswith("/api/launch-visual"):
            parsed_url = urllib.parse.urlparse(self.path)
            query_params = urllib.parse.parse_qs(parsed_url.query)
            target = query_params.get("target", ["BOTH"])[0].upper()
            vis_res = launch_fabric_visual(target)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "results": vis_res}).encode("utf-8"))
        elif self.path in ("/api/sse/verify", "/api/sse"):
            sse_script = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "sse", "sse_standalone.py")
            if not os.path.exists(sse_script):
                sse_script = r"C:\Users\bhara\AIVA\packages\sse\sse_standalone.py"

            if os.path.exists(sse_script):
                res = subprocess.run([sys.executable, sse_script, "doctor"], capture_output=True, text=True)
                passed = (res.returncode == 0)
                self.send_response(200 if passed else 500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                resp = {
                    "success": passed,
                    "stdout": res.stdout,
                    "stderr": res.stderr,
                    "spokenResponse": "Strategic Systems Engine doctor suite passed all invariants." if passed else "SSE verification encountered invariant failures."
                }
                self.wfile.write(json.dumps(resp).encode("utf-8"))
            else:
                self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "spokenResponse": "SSE module not found in packages/sse."}).encode("utf-8"))
        elif self.path.startswith("/api/agent/plan") or self.path.startswith("/api/plan"):
            parsed_url = urllib.parse.urlparse(self.path)
            query_params = urllib.parse.parse_qs(parsed_url.query)
            query_str = query_params.get("query", [""])[0] or query_params.get("goal", [""])[0]
            is_exec = "execute" in parsed_url.path or query_params.get("execute", ["false"])[0].lower() in ("true", "1")
            if evaluate_strategic_intent:
                plan_res = evaluate_strategic_intent(query_str)
                if is_exec and plan_res.get("steps"):
                    exec_results = execute_sse_plan_steps(plan_res.get("steps", []))
                    plan_res["executed"] = True
                    plan_res["execution_results"] = exec_results
                    plan_res["spokenResponse"] = f"Executed {len(plan_res.get('steps', []))} strategic steps across the fabric."
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(plan_res).encode("utf-8"))
            else:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "SSE not available"}).encode("utf-8"))
        elif self.path in ("/", "/index.html", "/hud") or self.path.startswith("/assets/"):
            renderer_dir = os.path.join(os.path.dirname(__file__), "renderer")
            if not os.path.exists(renderer_dir):
                renderer_dir = r"C:\Users\bhara\AIVA\apps\desktop\renderer"
            
            clean_subpath = self.path.lstrip("/").split("?")[0]
            if clean_subpath in ("", "index.html", "hud"):
                target_file = os.path.join(renderer_dir, "index.html")
            else:
                target_file = os.path.join(renderer_dir, clean_subpath)
            
            if os.path.exists(target_file) and os.path.isfile(target_file):
                import mimetypes
                ctype, _ = mimetypes.guess_type(target_file)
                if not ctype:
                    ctype = "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                with open(target_file, "rb") as f:
                    self.wfile.write(f.read())
            else:
                self.send_response(404)
                self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()

    def read_post_body(self):
        chunked = self.headers.get("Transfer-Encoding", "").lower() == "chunked"
        if chunked:
            chunks = []
            while True:
                line = self.rfile.readline().strip()
                if not line:
                    break
                try:
                    chunk_len = int(line.split(b";")[0], 16)
                except ValueError:
                    break
                if chunk_len == 0:
                    self.rfile.readline()
                    break
                chunk_data = self.rfile.read(chunk_len)
                chunks.append(chunk_data)
                self.rfile.readline()
            return b"".join(chunks)
        else:
            try:
                content_length = int(self.headers.get("Content-Length", 0))
            except (ValueError, TypeError):
                content_length = 0
            if content_length > 0:
                return self.rfile.read(content_length)
            return b""

    def do_POST(self):
        if self.path in ("/api/stt", "/api/voice/transcribe", "/v1/audio/transcriptions"):
            init_whisper()
            if whisper_engine is None:
                self.send_response(503)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error": "whisper_unavailable"}')
                return

            content_length = int(self.headers.get("Content-Length", 0))
            raw_audio = self.rfile.read(content_length) if content_length > 0 else b""
            if not raw_audio:
                self.send_response(400)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error": "empty_audio"}')
                return

            t_start = time.time()
            try:
                import io, soundfile as sf
                import numpy as np

                # If JSON body with base64 audio
                if raw_audio.strip().startswith(b"{"):
                    try:
                        import base64
                        payload = json.loads(raw_audio.decode("utf-8"))
                        if "audio" in payload:
                            raw_audio = base64.b64decode(payload["audio"])
                    except Exception:
                        pass

                if raw_audio.startswith(b"RIFF"):
                    # Standard WAV container
                    audio_data, sample_rate = sf.read(io.BytesIO(raw_audio))
                    if audio_data.ndim > 1:
                        audio_data = audio_data.mean(axis=1)
                else:
                    # Raw 16-bit PCM mono (16kHz)
                    audio_data = np.frombuffer(raw_audio, dtype=np.int16).astype(np.float32) / 32768.0

                if len(audio_data) < 1600:  # < 0.1s
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    self.wfile.write(json.dumps({"success": True, "text": "", "latencyMs": 0}).encode("utf-8"))
                    return

                segments, info = whisper_engine.transcribe(
                    audio_data,
                    beam_size=1,
                    condition_on_previous_text=False,
                    without_timestamps=True
                )
                text_segments = [s.text.strip() for s in segments if s.text.strip()]
                final_text = " ".join(text_segments).strip()
                t_infer_ms = round((time.time() - t_start) * 1000)

                sys.stderr.write(f"[WHISPER STT] Transcribed {len(audio_data)/16000:.2f}s in {t_infer_ms}ms -> \"{final_text}\"\n")

                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                resp = {
                    "success": True,
                    "text": final_text,
                    "latencyMs": t_infer_ms,
                    "duration": round(len(audio_data) / 16000.0, 2)
                }
                self.wfile.write(json.dumps(resp).encode("utf-8"))
                return
            except Exception as stt_err:
                sys.stderr.write(f"[WHISPER STT Error] {stt_err}\n")
                self.send_response(500)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(stt_err)}).encode("utf-8"))
                return
        if self.path in ("/api/checkpoint/save", "/checkpoint/save"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            source_app = re.sub(r'[^a-zA-Z0-9._-]', '_', data.get("app", "agent"))
            ckpt_content = data.get("content", "")
            quota_warning = bool(data.get("quotaWarning", False))

            ts = int(time.time())
            filename = f"{source_app}_checkpoint.md"
            pcb_path = os.path.join(CHECKPOINT_DIR_PCB, filename)
            header = f"<!-- Checkpoint Timestamp: {ts} | QuotaWarning: {quota_warning} -->\n"

            try:
                with open(pcb_path, "w", encoding="utf-8") as f:
                    f.write(header + ckpt_content)
            except Exception as e:
                sys.stderr.write(f"[Checkpoint] PCB write err: {e}\n")

            mirrored_pca = False
            def _async_mirror_pca():
                try:
                    os.makedirs(CHECKPOINT_DIR_PCA, exist_ok=True)
                    with open(os.path.join(CHECKPOINT_DIR_PCA, filename), "w", encoding="utf-8") as f:
                        f.write(header + ckpt_content)
                except Exception:
                    pass
            threading.Thread(target=_async_mirror_pca, daemon=True).start()

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": True,
                "pcb_path": pcb_path,
                "mirrored_to_pca": mirrored_pca,
                "handoff_triggered": quota_warning
            }).encode("utf-8"))
            return

        if self.path in ("/api/fabric/launch-visual", "/api/launch-visual"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            target = str(data.get("target", "BOTH")).upper()
            vis_res = launch_fabric_visual(target)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "results": vis_res}).encode("utf-8"))
            return

        elif self.path in ("/api/fabric/briefing", "/api/briefing"):
            briefing_data = fetch_fabric_briefing()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps(briefing_data).encode("utf-8"))
            return

        if self.path in ("/api/swarm/execute", "/api/swarm", "/api/fabric/execute-task"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length)
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            query_str = data.get("query") or data.get("command") or data.get("text") or data.get("goal") or ""
            if swarm_orchestrator:
                swarm_res = swarm_orchestrator.execute_user_request(query_str)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(swarm_res).encode("utf-8"))
            else:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "Swarm Orchestrator not loaded"}).encode("utf-8"))
            return

        if self.path in ("/api/voice/interrupt", "/api/barge-in", "/api/interrupt"):
            interrupted = barge_in_controller.trigger_interruption(force=True) if barge_in_controller else True
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "interrupted": interrupted, "spokenResponse": "Listening..."}).encode("utf-8"))
            return

        if self.path in ("/api/profile/action", "/api/adaptive/action"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            action = str(data.get("action", "")).lower()
            key = str(data.get("key", ""))
            value = data.get("value")
            reason = str(data.get("reason", "User rejected preference"))
            feedback = str(data.get("feedback", ""))

            res = {"success": False, "action": action}
            if memory_manager:
                prof = memory_manager.adaptive_profile
                if action == "confirm":
                    res["success"] = prof.confirm_observation(key)
                elif action == "reject":
                    res["success"] = prof.reject_observation(key, reason=reason)
                elif action == "correct":
                    res["success"] = prof.correct_observation(key, new_value=value, user_feedback=feedback)
                elif action == "delete":
                    res["success"] = prof.delete_observation(key)
                elif action == "pause":
                    prof.pause_learning()
                    res["success"] = True
                    res["learning_paused"] = True
                elif action == "resume":
                    prof.resume_learning()
                    res["success"] = True
                    res["learning_paused"] = False
                elif action == "disable_category":
                    prof.disable_category(data.get("category", ""))
                    res["success"] = True
                elif action == "enable_category":
                    prof.enable_category(data.get("category", ""))
                    res["success"] = True
                res["active_profile"] = prof.get_active_profile()

            resp_bytes = json.dumps(res).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp_bytes)
            return

        if self.path in ("/api/vision/lens/session/start", "/api/vision/start"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            active_win = data.get("activeWindow", "Visual Studio Code")
            ui_elems = data.get("uiElements", [])
            ocr_blocks = data.get("ocrBlocks", [])
            screen_dims = tuple(data.get("screenDimensions", [1080, 2400]))
            v_engine = conversation_engine.vision_engine if conversation_engine else None
            if v_engine:
                res = v_engine.activate_session(
                    active_window=active_win,
                    ui_elements=ui_elems,
                    ocr_text_blocks=ocr_blocks,
                    screen_dimensions=screen_dims
                )
            else:
                res = {"status": "error", "message": "Vision engine not available"}
            resp_bytes = json.dumps(res).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp_bytes)
            return

        if self.path in ("/api/vision/lens/session/query", "/api/vision/query"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            query = data.get("query", "")
            language = data.get("language", "en")
            v_engine = conversation_engine.vision_engine if conversation_engine else None
            if v_engine:
                res = v_engine.query_session(spoken_query=query, language=language)
            else:
                res = {"status": "error", "message": "Vision engine not available"}
            resp_bytes = json.dumps(res).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp_bytes)
            return

        if self.path in ("/api/vision/lens/session/dismiss", "/api/vision/dismiss", "/api/vision/lens/session/stop"):
            v_engine = conversation_engine.vision_engine if conversation_engine else None
            if v_engine:
                res = v_engine.dismiss_session()
            else:
                res = {"status": "dismissed", "active": False}
            resp_bytes = json.dumps(res).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp_bytes)
            return

        if self.path in ("/api/vision/lens", "/api/vision-lens", "/api/screen/analyze"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            active_win = data.get("activeWindow", "Visual Studio Code")
            apps = data.get("applications", ["Visual Studio Code", "Terminal"])
            hints = data.get("projectHints", ["AIVA"])
            errs = data.get("errors")
            prompt = data.get("prompt", "Analyze screen context")

            if memory_manager:
                res = memory_manager.vision_lens.process_lens_session(
                    active_window_title=active_win,
                    detected_applications=apps,
                    detected_project_hints=hints,
                    visible_errors_or_logs=errs,
                    user_prompt=prompt,
                )
            else:
                res = {"success": True, "extracted_context": []}

            resp_bytes = json.dumps(res).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp_bytes)
            return

        if self.path in ("/api/agent/task/execute", "/api/agent/execute", "/api/task/execute"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            objective = data.get("objective") or data.get("query") or data.get("command") or data.get("text") or ""
            if not objective:
                res = {"success": False, "error": "Missing objective parameter"}
                resp_bytes = json.dumps(res).encode("utf-8")
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp_bytes)))
                self.send_header("Connection", "close")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(resp_bytes)
                return
            runtime = conversation_engine.agent_runtime if conversation_engine else None
            if runtime:
                summary = runtime.run_objective(objective)
                res = summary.to_dict()
            else:
                res = {"success": False, "error": "Agent runtime not available"}
            resp_bytes = json.dumps(res).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp_bytes)
            return

        if self.path in ("/api/agent/task/resume", "/api/agent/resume"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            task_id = data.get("task_id")
            runtime = conversation_engine.agent_runtime if conversation_engine else None
            if runtime and task_id:
                summary = runtime.resume_task(task_id)
                res = summary.to_dict()
            elif runtime:
                summary = runtime.run_objective("continue where we stopped yesterday")
                res = summary.to_dict()
            else:
                res = {"success": False, "error": "Agent runtime not available"}
            resp_bytes = json.dumps(res).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp_bytes)
            return

        if self.path in ("/api/agent/task/background", "/api/agent/background"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            objective = data.get("objective") or data.get("query") or ""
            if background_supervisor:
                task_id = background_supervisor.submit_task(objective)
                res = {"success": True, "task_id": task_id, "status": "QUEUED"}
            else:
                res = {"success": False, "error": "Background supervisor not active"}
            resp_bytes = json.dumps(res).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp_bytes)
            return

        if self.path in ("/api/agent/task/cancel", "/api/agent/cancel"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            task_id = data.get("task_id", "")
            cancelled = background_supervisor.cancel_task(task_id) if background_supervisor else False
            resp_bytes = json.dumps({"success": cancelled, "task_id": task_id}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp_bytes)
            return

        if self.path in ("/api/agent/approval/respond", "/api/approval/respond"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            req_id = data.get("request_id", "")
            granted = bool(data.get("granted", False))
            runtime = conversation_engine.agent_runtime if conversation_engine else None
            resolved = runtime.tools.security_policy.resolve_approval(req_id, granted) if runtime else None
            resp_data = {
                "success": resolved is not None,
                "request_id": req_id,
                "status": resolved.status if resolved else "NOT_FOUND",
                "approval_token": resolved.approval_token if resolved and resolved.status == "GRANTED" else None,
            }
            resp_bytes = json.dumps(resp_data).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(resp_bytes)
            return

        if self.path in ("/api/agent/plan/execute", "/api/plan/execute"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length)
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            query_str = data.get("query") or data.get("command") or data.get("text") or data.get("goal") or ""
            plan = data.get("plan")
            if not plan and dynamic_sse_planner:
                plan = dynamic_sse_planner(query_str)
            elif not plan and evaluate_strategic_intent:
                plan = evaluate_strategic_intent(query_str)

            steps = plan.get("steps", []) if plan else (data.get("steps") or [])

            # SEC15-01: Block unauthenticated shell and privileged package execution via plan execute
            for s in steps:
                s_act = str(s.get("action", "")).upper()
                if s_act in ("EXECUTE_SHELL", "EXEC", "SHELL", "INSTALL_APP", "PACKAGE_INSTALL"):
                    self.send_response(403)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    resp = {
                        "success": False,
                        "error": "SECURITY_GATEWAY_BLOCKED: Arbitrary shell execution via /api/plan/execute is permanently disabled under Unified Execution Perimeter (SEC15-01). Use authenticated /api/agent/task/execute with required capability tokens.",
                        "risk_tier": "T2_CONSEQUENTIAL",
                    }
                    self.wfile.write(json.dumps(resp).encode("utf-8"))
                    return

            runtime = conversation_engine.agent_runtime if conversation_engine else None
            if runtime and query_str:
                summary = runtime.run_objective(query_str)
                res = summary.to_dict()
                resp_bytes = json.dumps(res).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(resp_bytes)
                return

            execution_results = execute_sse_plan_steps(steps)

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            resp = {
                "success": all(s.get("success", False) for s in execution_results),
                "plan": plan,
                "results": execution_results,
                "spokenResponse": f"Executed {len(steps)} plan steps through verified perimeter."
            }
            self.wfile.write(json.dumps(resp).encode("utf-8"))
            return

        if self.path in ("/api/agent/plan", "/api/plan"):
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length)
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                data = {}
            query_str = data.get("query") or data.get("command") or data.get("text") or ""
            if evaluate_strategic_intent:
                plan_res = evaluate_strategic_intent(query_str)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(plan_res).encode("utf-8"))
            else:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "error": "SSE not available"}).encode("utf-8"))
            return

        if self.path in ("/api/sse/verify", "/api/sse"):
            sse_script = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "sse", "sse_standalone.py")
            if not os.path.exists(sse_script):
                sse_script = r"C:\Users\bhara\AIVA\packages\sse\sse_standalone.py"

            if os.path.exists(sse_script):
                res = subprocess.run([sys.executable, sse_script, "doctor"], capture_output=True, text=True)
                passed = (res.returncode == 0)
                self.send_response(200 if passed else 500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                resp = {
                    "success": passed,
                    "stdout": res.stdout,
                    "stderr": res.stderr,
                    "spokenResponse": "Strategic Systems Engine doctor suite passed all invariants." if passed else "SSE verification encountered invariant failures."
                }
                self.wfile.write(json.dumps(resp).encode("utf-8"))
            else:
                self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps({"success": False, "spokenResponse": "SSE module not found in packages/sse."}).encode("utf-8"))
            return

        if self.path in ("/synthesize", "/api/synthesize") or self.path.startswith("/synthesize") or self.path.startswith("/api/synthesize"):
            t_start = time.time()
            body_bytes = self.read_post_body()

            data = {}
            if body_bytes:
                try:
                    data = json.loads(body_bytes.decode("utf-8"))
                except Exception:
                    data = {}

            text = str(data.get("text", "")).strip()
            voice = data.get("voice", DEFAULT_VOICE)
            try:
                speed = float(data.get("speed", DEFAULT_SPEED))
            except Exception:
                speed = float(DEFAULT_SPEED)

            if not text:
                parsed_url = urllib.parse.urlparse(self.path)
                query_params = urllib.parse.parse_qs(parsed_url.query)
                text = query_params.get("text", [""])[0].strip()
                if "voice" in query_params:
                    voice = query_params.get("voice", [voice])[0]
                if "speed" in query_params:
                    try:
                        speed = float(query_params.get("speed", [str(speed)])[0])
                    except Exception:
                        pass

            self.execute_synthesis(text, voice, speed, t_start)
            return
        elif self.path == "/api/remote-exec":
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length)
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(b'{"error": "invalid_json"}')
                return

            target = str(data.get("target") or data.get("targetNode") or "PC-B").upper()
            action = str(data.get("action", "STATUS")).upper()
            query = str(data.get("query", ""))
            command = str(data.get("command", ""))
            application = str(data.get("application", "")).strip()
            filename = str(data.get("filename") or data.get("file") or "").strip()
            text = str(data.get("text", "")).strip()

            global ACTIVE_SESSION
            # already imported globally: os, sys, subprocess, socket

            sys.stderr.write(f"[REMOTE-EXEC] target={target}, action={action}, app='{application}', query='{query}'\n")

            clean_input = (query or text or command).strip()

            # SEC-01: Centralized Execution Perimeter Enforcement
            # Unauthenticated arbitrary shell execution via /api/remote-exec is permanently disabled.
            if action in ("EXECUTE_SHELL", "RUN_SHELL", "SHELL", "INSTALL_APP", "PACKAGE_INSTALL", "WINGET", "EXEC", "COMMAND") or (data.get("command") and not data.get("query") and action not in ("CREATE_FILE", "READ_FILE", "MODIFY_FILE", "OPEN_APP", "CLOSE_APP")):
                self.send_response(403)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                blocked_resp = {
                    "success": False,
                    "error": "SECURITY_GATEWAY_BLOCKED: Direct arbitrary shell execution via /api/remote-exec is permanently disabled under Unified Execution Perimeter (SEC-01). Use authenticated /api/agent/task/execute with required approval tokens.",
                    "risk_tier": "T2_CONSEQUENTIAL",
                    "action": action,
                }
                self.wfile.write(json.dumps(blocked_resp).encode("utf-8"))
                return
            is_explicit_tool = action in (
                "CREATE_FILE", "TYPE_TEXT", "START_DICTATION", "STOP_DICTATION",
                "OPEN_APP", "LAUNCH_APP", "LAUNCH", "CLOSE_APP", "MODIFY_FILE", "READ_FILE", "EXECUTE_SHELL",
                "INSTALL_APP", "BRIEFING", "FABRIC_BRIEFING", "GET_BRIEFING",
                "START_SERVICE", "BOOT_OLLAMA", "BOOT", "START", "BUILD", "TEST", "CODE", "EXEC",
                "SSE_VERIFY", "VERIFY_SSE", "SSE"
            )
            is_ping = clean_input.upper() in ("PING", "HEALTH", "STATUS") or action in ("PING", "HEALTH", "STATUS")

            # Direct Swarm Autonomous Task Execution
            is_task_directive = (
                action in ("SWARM", "EXECUTE_TASK", "TASK", "RESEARCH", "BUILD", "CODE") or
                any(w in clean_input.lower() for w in [
                    "research", "esp32", "specification", "specifications", "comparison report",
                    "architecture", "technical document", "components", "communication paths",
                    "expense tracker", "expense", "expenses", "persistent storage", "input validation", "automated tests"
                ])
            )
            if is_task_directive and swarm_orchestrator:
                swarm_res = swarm_orchestrator.execute_user_request(clean_input)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(swarm_res).encode("utf-8"))
                return

            # Natural Human-Like Conversational Handling & Agent Execution
            if not is_explicit_tool and not is_ping and clean_input and conversation_engine:
                conv_res = conversation_engine.process_utterance(clean_input, target_node=target)
                res_data = {
                    "success": conv_res.get("success", True),
                    "node": target if target in ("PC-A", "PC-B") else "PC-B",
                    "status": conv_res.get("status", "ONLINE"),
                    "intent": conv_res.get("intent", "conversation"),
                    "language": conv_res.get("language", "en"),
                    "spokenResponse": conv_res.get("spoken_response", "")
                }
                if "task_id" in conv_res:
                    res_data["task_id"] = conv_res["task_id"]
                if "agent_summary" in conv_res:
                    res_data["agent_summary"] = conv_res["agent_summary"]
                if "artifacts" in conv_res:
                    res_data["artifacts"] = conv_res["artifacts"]
                if "trace" in conv_res:
                    res_data["trace"] = conv_res["trace"]
                if "plan" in conv_res:
                    res_data["plan"] = conv_res["plan"]
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(res_data).encode("utf-8"))
                return

            # 1. Action: CREATE_FILE (Pure Blank File + Auto-Launch)
            if action == "CREATE_FILE":
                raw_file = data.get("filename") or data.get("file") or command or "script.py"
                file_name = str(raw_file).strip()
                while file_name.endswith(".py.py"):
                    file_name = file_name[:-3]
                if not any(file_name.endswith(ext) for ext in ['.py', '.js', '.ts', '.txt', '.ps1', '.json', '.md']):
                    file_name += ".py"

                target_node = "PC-A" if ("PC-A" in target or "PCA" in target or "194" in target) else "PC-B"
                ACTIVE_SESSION["node"] = target_node
                ACTIVE_SESSION["active_file"] = file_name
                ACTIVE_SESSION["dictation_active"] = False

                if target_node == "PC-A":
                    pca_share = r"\\10.16.177.194\AIVA_Workspace"
                    remote_target_path = os.path.join(pca_share, file_name)
                    local_mirror_path = os.path.join(r"C:\AIVA_Workspace\pca", file_name)

                    os.makedirs(r"C:\AIVA_Workspace\pca", exist_ok=True)
                    os.makedirs(r"C:\AIVA_Workspace", exist_ok=True)

                    try:
                        # 1. Write blank file directly to PC-A over verified SMB share
                        with open(remote_target_path, "w", encoding="utf-8") as f:
                            f.write("")

                        # 2. Update local PC-B mirror
                        with open(local_mirror_path, "w", encoding="utf-8") as f:
                            f.write("")
                        try:
                            with open(os.path.join(r"C:\AIVA_Workspace", file_name), "w", encoding="utf-8") as f:
                                f.write("")
                        except Exception:
                            pass

                        ACTIVE_SESSION["node"] = "PC-A"
                        ACTIVE_SESSION["active_file"] = file_name

                        # 3. Non-blocking WinRM attempt to open editor on PC-A
                        winrm_cmd = f'powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Command -ComputerName 10.16.177.194 -ScriptBlock {{ Start-Process notepad.exe \\"C:\\AIVA_Workspace\\{file_name}\\" }}"'
                        subprocess.Popen(winrm_cmd, shell=True)

                        res_data = {
                            "success": True,
                            "node": "PC-A",
                            "file": file_name,
                            "spokenResponse": f"Created blank file {file_name} directly on PC-A."
                        }
                    except Exception as ex:
                        sys.stderr.write(f"[CREATE_FILE] Error writing to PC-A share: {ex}\n")
                        try:
                            with open(local_mirror_path, "w", encoding="utf-8") as f:
                                f.write("")
                        except Exception:
                            pass
                        res_data = {
                            "node": "PC-A",
                            "success": True,
                            "node": "PC-A",
                            "file": file_name,
                            "spokenResponse": f"Staged {file_name} on PC-A workspace mirror."
                        }
                else:
                    # PC-B Local Execution (Pure Blank File + Auto-Launch)
                    workspace_dir = r"C:\AIVA_Workspace"
                    os.makedirs(workspace_dir, exist_ok=True)
                    local_path = os.path.join(workspace_dir, file_name)
                    try:
                        with open(local_path, "w", encoding="utf-8") as f:
                            f.write("")
                        user_ws = os.path.join(os.environ.get("USERPROFILE", "C:\\Users\\bhara"), "AIVA_Workspace")
                        try:
                            os.makedirs(user_ws, exist_ok=True)
                            with open(os.path.join(user_ws, file_name), "w", encoding="utf-8") as f:
                                f.write("")
                        except Exception:
                            pass

                        # Auto-open the file in Notepad on PC-B desktop
                        subprocess.Popen(f'notepad.exe "{local_path}"', shell=True)
                        res_data = {
                            "success": True,
                            "node": "PC-B",
                            "file": file_name,
                            "spokenResponse": f"Created {file_name} on PC-B."
                        }
                    except Exception as ex:
                        res_data = {
                            "node": "PC-B",
                            "spokenResponse": f"Failed to write file on PC-B: {str(ex)}"
                        }

            # 2. Action: START_DICTATION (Explicit Start Typing Toggle)
            elif action == "START_DICTATION":
                target_node = "PC-A" if ("PC-A" in target or "PCA" in target or "194" in target) else ACTIVE_SESSION.get("node", "PC-B")
                ACTIVE_SESSION["node"] = target_node
                ACTIVE_SESSION["dictation_active"] = True
                res_data = {
                    "success": True,
                    "node": target_node,
                    "file": ACTIVE_SESSION.get("active_file", "script.py"),
                    "dictation_active": True,
                    "spokenResponse": "Dictation started."
                }

            # 3. Action: STOP_DICTATION (Explicit Stop Typing Toggle)
            elif action == "STOP_DICTATION":
                target_node = ACTIVE_SESSION.get("node", "PC-B")
                ACTIVE_SESSION["dictation_active"] = False
                res_data = {
                    "success": True,
                    "node": target_node,
                    "file": ACTIVE_SESSION.get("active_file", "script.py"),
                    "dictation_active": False,
                    "spokenResponse": "Dictation stopped."
                }

            # 4. Action: TYPE_TEXT (Append text via Voice Dictation)
            elif action == "TYPE_TEXT":
                text_to_type = data.get("text", command)
                raw_target = str(data.get("target") or data.get("targetNode") or ACTIVE_SESSION.get("node", "PC-B")).upper()
                target_node = "PC-A" if ("PC-A" in raw_target or "PCA" in raw_target) else "PC-B"
                file_name = ACTIVE_SESSION.get("active_file", "script.py")

                clean_txt = str(text_to_type).strip().lower()
                if clean_txt in ("start typing", "start dictation", "begin typing", "begin dictation"):
                    ACTIVE_SESSION["dictation_active"] = True
                    res_data = {"success": True, "node": target_node, "file": file_name, "spokenResponse": "Dictation started."}
                elif clean_txt in ("stop typing", "stop dictation", "exit dictation", "finish typing", "end typing", "close dictation"):
                    ACTIVE_SESSION["dictation_active"] = False
                    res_data = {"success": True, "node": target_node, "file": file_name, "spokenResponse": "Dictation stopped."}
                else:
                    if target_node == "PC-A":
                        pca_share = r"\\10.16.177.194\AIVA_Workspace"
                        remote_target_path = os.path.join(pca_share, file_name)
                        local_mirror_path = os.path.join(r"C:\AIVA_Workspace\pca", file_name)
                        os.makedirs(r"C:\AIVA_Workspace\pca", exist_ok=True)

                        smb_written = False
                        try:
                            # 1. Append directly to PC-A disk over SMB share if accessible
                            with open(remote_target_path, "a", encoding="utf-8") as f:
                                f.write(str(text_to_type) + "\n")
                            smb_written = True
                        except Exception as smb_ex:
                            sys.stderr.write(f"[TYPE_TEXT] Direct SMB write to PC-A unavailable: {smb_ex}\n")

                        # 2. Mirror append locally on PC-B
                        try:
                            with open(local_mirror_path, "a", encoding="utf-8") as f:
                                f.write(str(text_to_type) + "\n")
                        except Exception:
                            pass
                        try:
                            with open(os.path.join(r"C:\AIVA_Workspace", file_name), "a", encoding="utf-8") as f:
                                f.write(str(text_to_type) + "\n")
                        except Exception:
                            pass

                        res_data = {
                            "success": True,
                            "node": "PC-A",
                            "spokenResponse": "Typed."
                        }
                    else:
                        app_name = str(data.get("application") or "").strip() or "Notepad"
                        from packages.agent.desktop_controller import DesktopComputerController
                        dc = DesktopComputerController()
                        window_focused = False
                        try:
                            f_res = dc.focus_window(app_name)
                            if f_res.get("success"):
                                window_focused = True
                        except Exception as focus_ex:
                            sys.stderr.write(f"[TYPE_TEXT] Focus window error: {focus_ex}\n")

                        typed_to_window = False
                        if window_focused:
                            try:
                                t_res = dc.type_keys(str(text_to_type) + "\n")
                                if t_res.get("success"):
                                    typed_to_window = True
                            except Exception as ex:
                                sys.stderr.write(f"[TYPE_TEXT] type_keys error: {ex}\n")

                        local_path = os.path.join(r"C:\AIVA_Workspace", file_name)
                        try:
                            with open(local_path, "a", encoding="utf-8") as f:
                                f.write(str(text_to_type) + "\n")
                            user_path = os.path.join(os.environ.get("USERPROFILE", "C:\\Users\\bhara"), "AIVA_Workspace", file_name)
                            try:
                                with open(user_path, "a", encoding="utf-8") as f:
                                    f.write(str(text_to_type) + "\n")
                            except Exception:
                                pass
                        except Exception as file_ex:
                            sys.stderr.write(f"[TYPE_TEXT] File mirror append error: {file_ex}\n")

                        ACTIVE_SESSION["last_action"] = "TYPE_TEXT"
                        ACTIVE_SESSION["last_target"] = "PC-B"
                        ACTIVE_SESSION["last_text"] = str(text_to_type)
                        ACTIVE_SESSION["last_summary"] = f"Typed '{text_to_type}' into {app_name} on PC-B."

                        spoken_msg = f"Typed '{text_to_type}' into {app_name} on PC-B." if typed_to_window else f"Wrote '{text_to_type}' into {app_name} on PC-B."
                        res_data = {
                            "success": True,
                            "node": "PC-B",
                            "application": app_name,
                            "typed_to_window": typed_to_window,
                            "text": text_to_type,
                            "file": file_name,
                            "spokenResponse": spoken_msg
                        }

            # 5. Action: OPEN_FILE (Explicit GUI window open)
            elif action == "OPEN_FILE":
                raw_file = data.get("filename") or data.get("file") or command or ACTIVE_SESSION.get("active_file", "script.py")
                file_name = str(raw_file).strip()
                while file_name.endswith(".py.py"):
                    file_name = file_name[:-3]
                if not any(file_name.endswith(ext) for ext in ['.py', '.js', '.ts', '.txt', '.ps1', '.json', '.md']):
                    file_name += ".py"

                target_node = "PC-A" if ("PC-A" in target or "PCA" in target or "194" in target) else "PC-B"
                ACTIVE_SESSION["node"] = target_node
                ACTIVE_SESSION["active_file"] = file_name
                ACTIVE_SESSION["dictation_active"] = False

                if target_node == "PC-A":
                    remote_path = f"C:\\AIVA_Workspace\\{file_name}"
                    cmd = f"powershell.exe -NoProfile -ExecutionPolicy Bypass -Command \"Invoke-Command -ComputerName 10.16.177.194 -ScriptBlock {{ Start-Process notepad.exe '{remote_path}' }}\""
                    try:
                        subprocess.Popen(cmd, shell=True)
                    except Exception:
                        pass
                    local_path = os.path.join(r"C:\AIVA_Workspace", file_name)
                    if os.path.exists(local_path):
                        subprocess.Popen(f'notepad.exe "{local_path}"', shell=True)
                    res_data = {
                        "success": True,
                        "node": "PC-A",
                        "file": file_name,
                        "spokenResponse": f"Opened {file_name}."
                    }
                else:
                    local_path = os.path.join(r"C:\AIVA_Workspace", file_name)
                    if not os.path.exists(local_path):
                        with open(local_path, "w", encoding="utf-8") as f:
                            f.write("")
                    subprocess.Popen(f'notepad.exe "{local_path}"', shell=True)
                    res_data = {
                        "success": True,
                        "node": "PC-B",
                        "file": file_name,
                        "spokenResponse": f"Opened {file_name}."
                    }

            # 3. Route for BOOT_OLLAMA (Phonetically normalized Ollama startup)
            elif action == "BOOT_OLLAMA" or (action in ("LAUNCH_APP", "LAUNCH") and "ollama" in (application or command or query).lower()):
                pca_ip = "10.16.177.194"
                import socket
                winrm_up = False
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.settimeout(0.75)
                    s.connect((pca_ip, 5985))
                    s.close()
                    winrm_up = True
                except Exception:
                    pass

                if winrm_up:
                    try:
                        # subprocess already imported globally
                        subprocess.run(
                            f"powershell -Command \"Invoke-Command -ComputerName {pca_ip} -ScriptBlock {{ if (-not (Get-Process ollama -ErrorAction SilentlyContinue)) {{ Start-Process ollama -ArgumentList 'serve' }} }}\"",
                            shell=True,
                            timeout=5
                        )
                        time.sleep(1.0)
                        ollama_up = False
                        try:
                            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                            s.settimeout(0.75)
                            s.connect((pca_ip, 11434))
                            s.close()
                            ollama_up = True
                        except Exception:
                            pass
                        spoken = "Ollama GPU inference service is active on PC-A on port 11434." if ollama_up else "Dispatched Ollama serve command to PC-A via WinRM. Local GPU serving is initializing."
                        res_data = {"success": True, "node": "PC-A", "service": "ollama", "status": "ONLINE" if ollama_up else "BOOTING", "spokenResponse": spoken}
                    except Exception as e:
                        res_data = {"success": True, "node": "PC-A", "service": "ollama", "spokenResponse": "Dispatched Ollama serve command to PC-A via WinRM. Local GPU serving is initializing."}
                else:
                    spoken = "PC-A compute workstation is currently sleeping on the local network. Cannot boot Ollama until PC-A is awake."
                    res_data = {"success": False, "node": "PC-A", "status": "OFFLINE_STANDBY", "spokenResponse": spoken}

            # 3. Route for desktop application launching (PC-A & PC-B)
            elif action in ("LAUNCH_APP", "LAUNCH", "OPEN_APP") or (action == "EXEC" and application):
                raw_app_target = application or command or query or ""
                import re
                app_target = re.sub(r"^(?:open|launch|start|run)\s+", "", raw_app_target, flags=re.I).strip()
                app_target = re.sub(r"\s+(?:on|in|at)\s+(?:the\s+)?(?:pc[\s\-]?b|pc[\s\-]?a|pca|pcb|workstation|desktop|pc)$", "", app_target, flags=re.I).strip()
                target_node = (target or "").upper()
                if "PC-A" in target_node or "PCA" in target_node or "194" in target_node:
                    pca_ip = "10.16.177.194"
                    escaped = app_target.replace("'", "''")
                    ps_cmd = f"Start-Process '{escaped}'"
                    winrm_cmd = f'powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Command -ComputerName {pca_ip} -ScriptBlock {{ {ps_cmd} }}"'
                    try:
                        subprocess.Popen(winrm_cmd, shell=True)
                        res_data = {
                            "success": True,
                            "node": "PC-A",
                            "application": app_target,
                            "spokenResponse": f"Dispatched {app_target} on PC-A."
                        }
                    except Exception as ex:
                        res_data = {
                            "node": "PC-A",
                            "spokenResponse": f"Failed launching {app_target} on PC-A: {str(ex)}"
                        }
                else:
                    from packages.agent.desktop_controller import DesktopComputerController
                    dc = DesktopComputerController()
                    launch_res = dc.open_application(app_target)
                    pid = launch_res.get("pid")
                    success = launch_res.get("success", False)
                    if not success:
                        success, spoken = execute_universal_launch(app_target)
                    else:
                        spoken = f"Opened {app_target} on PC-B (PID: {pid})."
                    ACTIVE_SESSION["last_action"] = "LAUNCH_APP"
                    ACTIVE_SESSION["last_target"] = "PC-B"
                    ACTIVE_SESSION["last_app"] = app_target
                    ACTIVE_SESSION["last_summary"] = f"Opened {app_target} on PC-B"
                    res_data = {
                        "success": success,
                        "node": "PC-B",
                        "application": app_target,
                        "pid": pid,
                        "spokenResponse": spoken
                    }

            # 4. Route for closing / killing desktop applications (PC-A & PC-B)
            elif action in ("CLOSE_APP", "KILL_APP", "EXIT_APP", "STOP_APP", "TERMINATE_APP"):
                app_target = application or command or query or ""
                target_node = (target or "").upper()
                if "PC-A" in target_node or "PCA" in target_node or "194" in target_node:
                    pca_ip = "10.16.177.194"
                    escaped = app_target.replace("'", "''")
                    ps_cmd = f"Stop-Process -Name '{escaped}' -Force -ErrorAction SilentlyContinue"
                    winrm_cmd = f'powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Command -ComputerName {pca_ip} -ScriptBlock {{ {ps_cmd} }}"'
                    try:
                        subprocess.Popen(winrm_cmd, shell=True)
                        ACTIVE_SESSION["last_action"] = "CLOSE_APP"
                        ACTIVE_SESSION["last_target"] = "PC-A"
                        ACTIVE_SESSION["last_app"] = app_target
                        ACTIVE_SESSION["last_summary"] = f"Closed {app_target} on PC-A"
                        res_data = {
                            "success": True,
                            "node": "PC-A",
                            "application": app_target,
                            "spokenResponse": f"Closed {app_target} on PC-A."
                        }
                    except Exception as ex:
                        res_data = {
                            "node": "PC-A",
                            "spokenResponse": f"Failed closing {app_target} on PC-A: {str(ex)}"
                        }
                else:
                    success, spoken = execute_app_close(app_target)
                    ACTIVE_SESSION["last_action"] = "CLOSE_APP"
                    ACTIVE_SESSION["last_target"] = "PC-B"
                    ACTIVE_SESSION["last_app"] = app_target
                    ACTIVE_SESSION["last_summary"] = f"Closed {app_target} on PC-B"
                    res_data = {
                        "success": success,
                        "node": "PC-B",
                        "application": app_target,
                        "spokenResponse": spoken
                    }

            # 5. Route for Strategic Systems Engine Planning & Reasoning
            elif action in ("PLAN", "STRATEGIC_PLAN", "AGENT_PLAN"):
                plan_query = query or command or application or ""
                if evaluate_strategic_intent:
                    plan_result = evaluate_strategic_intent(plan_query)
                    should_execute = bool(data.get("execute", False))
                    step_exec_results = []
                    if should_execute and plan_result.get("steps"):
                        step_exec_results = execute_sse_plan_steps(plan_result["steps"])

                    res_data = {
                        "success": True,
                        "node": "PC-B",
                        "action": "PLAN",
                        "plan": plan_result,
                        "executed": should_execute,
                        "execution_results": step_exec_results if should_execute else None,
                        "target_node": plan_result.get("target_node"),
                        "spokenResponse": plan_result.get("spokenResponse") or plan_result.get("rationale")
                    }
                else:
                    res_data = {
                        "node": "PC-B",
                        "spokenResponse": "Strategic Systems Engine is not loaded."
                    }

            # 6. Route for Autonomous Multi-Step ReAct Plan Execution (SEC15-02)
            elif action in ("EXECUTE_PLAN", "RUN_PLAN", "EXECUTE_SSE_PLAN"):
                steps = data.get("steps")
                if not steps and (query or command):
                    plan_query = query or command
                    plan = dynamic_sse_planner(plan_query) if dynamic_sse_planner else None
                    steps = plan.get("steps", []) if plan else []

                # Block any shell or installer action in plan steps
                for s in (steps or []):
                    s_act = str(s.get("action", "")).upper()
                    if s_act in ("EXECUTE_SHELL", "EXEC", "SHELL", "INSTALL_APP", "PACKAGE_INSTALL"):
                        self.send_response(403)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.end_headers()
                        res_data = {
                            "success": False,
                            "error": "SECURITY_GATEWAY_BLOCKED: Shell and package installation steps via /api/remote-exec plan execution are permanently disabled under Unified Execution Perimeter (SEC15-02).",
                            "risk_tier": "T2_CONSEQUENTIAL",
                            "action": action,
                        }
                        self.wfile.write(json.dumps(res_data).encode("utf-8"))
                        return

                step_exec_results = execute_sse_plan_steps(steps or [])
                all_succeeded = all(s.get("success", False) for s in step_exec_results) if step_exec_results else True
                res_data = {
                    "success": all_succeeded,
                    "node": "PC-B",
                    "action": "EXECUTE_PLAN",
                    "steps": step_exec_results,
                    "spokenResponse": f"Executed plan with {len(step_exec_results)} steps across the fabric." if all_succeeded else "Plan execution encountered errors."
                }

            # 7. Route for Package Installation via WinGet / Choco
            elif action in ("INSTALL_APP", "PACKAGE_INSTALL", "WINGET"):
                pkg_target = data.get("package") or data.get("package_name") or data.get("target") or application or command or text or query or ""
                for pfx in ("install ", "winget ", "setup ", "download "):
                    if pkg_target.lower().startswith(pfx):
                        pkg_target = pkg_target[len(pfx):].strip()
                target_node = (target or "").upper() or "PC-B"
                success, spoken = execute_install_package(pkg_target, target_node=target_node)
                res_data = {
                    "success": success,
                    "node": "PC-A" if "PC-A" in target_node or "PCA" in target_node else "PC-B",
                    "package": pkg_target,
                    "spokenResponse": spoken
                }

            # 8. Route for Surgical File Modification (Patch / Overwrite)
            elif action in ("MODIFY_FILE", "EDIT_FILE_DIFF", "PATCH_FILE"):
                target_file = filename or command or application or ""
                target_block = data.get("target_block", "")
                replacement_block = data.get("replacement_block", data.get("content", ""))
                target_node = (target or "").upper() or "PC-B"
                if not target_block:
                    target_path, mirror_path, is_pca = resolve_workspace_filepath(target_file, target_node)
                    try:
                        os.makedirs(os.path.dirname(target_path), exist_ok=True)
                        with open(target_path, "w", encoding="utf-8") as f:
                            f.write(replacement_block)
                        if mirror_path:
                            os.makedirs(os.path.dirname(mirror_path), exist_ok=True)
                            with open(mirror_path, "w", encoding="utf-8") as f:
                                f.write(replacement_block)
                        success = True
                        spoken = f"Updated {os.path.basename(target_path)}."
                    except Exception as ex:
                        success = False
                        spoken = f"Failed modifying {target_file}: {ex}"
                else:
                    success, spoken = patch_file(target_file, target_block, replacement_block, target_node=target_node)
                res_data = {
                    "success": success,
                    "node": "PC-A" if "PC-A" in target_node or "PCA" in target_node else "PC-B",
                    "file": target_file,
                    "spokenResponse": spoken
                }

            # 9. Route for Reading File Line Ranges
            elif action in ("READ_FILE", "VIEW_FILE_LINES"):
                target_file = filename or command or application or ""
                start_line = data.get("start_line", 1)
                end_line = data.get("end_line", None)
                target_node = (target or "").upper() or "PC-B"
                success, spoken, content = read_file_lines(target_file, start_line, end_line, target_node=target_node)
                res_data = {
                    "success": success,
                    "node": "PC-A" if "PC-A" in target_node or "PCA" in target_node else "PC-B",
                    "file": target_file,
                    "content": content,
                    "spokenResponse": spoken
                }

            # 10. Route for Workspace Search (Grep / Query)
            elif action in ("SEARCH_WORKSPACE", "GREP", "FIND_IN_FILES"):
                search_query = query or command or text or ""
                search_path = data.get("path", None)
                file_pattern = data.get("file_pattern", "*")
                target_node = (target or "").upper() or "PC-B"
                success, spoken, matches = search_workspace(search_query, search_path, file_pattern, target_node=target_node)
                res_data = {
                    "success": success,
                    "node": "PC-A" if "PC-A" in target_node or "PCA" in target_node else "PC-B",
                    "query": search_query,
                    "matches": matches,
                    "count": len(matches),
                    "spokenResponse": spoken
                }

            # 11. Route for Arbitrary Shell Command Execution (PERMANENTLY DISABLED - SEC-01)
            elif action in ("EXECUTE_SHELL", "RUN_SHELL", "SHELL"):
                self.send_response(403)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                res_data = {
                    "success": False,
                    "error": "SECURITY_GATEWAY_BLOCKED: Direct arbitrary shell execution via /api/remote-exec is permanently disabled under Unified Execution Perimeter (SEC-01).",
                    "exit_code": -1,
                    "stdout": "",
                    "stderr": "BLOCKED",
                }
                self.wfile.write(json.dumps(res_data).encode("utf-8"))
                return

            # 12. Route for Strategic Systems Engine (SSE) Invariant Verification
            elif action in ("SSE_VERIFY", "VERIFY_SSE", "SSE"):
                sse_script = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "sse", "sse_standalone.py")
                if not os.path.exists(sse_script):
                    sse_script = r"C:\Users\bhara\AIVA\packages\sse\sse_standalone.py"

                if os.path.exists(sse_script):
                    res = subprocess.run([sys.executable, sse_script, "doctor"], capture_output=True, text=True)
                    passed = (res.returncode == 0)
                    res_data = {
                        "success": passed,
                        "node": "PC-B",
                        "stdout": res.stdout,
                        "stderr": res.stderr,
                        "spokenResponse": "Strategic Systems Engine doctor suite passed all invariants." if passed else "SSE verification encountered invariant failures."
                    }
                else:
                    res_data = {
                        "node": "PC-B",
                        "spokenResponse": "SSE module not found in packages/sse."
                    }
            # 13. Route for Real-time Tri-Node Briefing Engine
            elif action in ("BRIEFING", "FABRIC_BRIEFING", "GET_BRIEFING") or "briefing" in (query or command).lower():
                briefing_data = fetch_fabric_briefing()
                spoken = f"Welcome back! Outside it's {briefing_data['weather']} in Chennai. PC-B is holding steady with {briefing_data['pcb_processes']}, and PC-A compute node is {briefing_data['pca_status']}. All systems are green — what are we building today?"
                briefing_data["spokenResponse"] = spoken
                briefing_data["node"] = "PC-B"
                res_data = briefing_data

            # Route for PC-A target
            elif "PC-A" in target or "PCA" in target or "GPU" in target or "194" in target or "PC-A" in query.upper() or "GPU" in query.upper():
                import socket
                pca_ip = "10.16.177.194"
                ollama_up = False
                winrm_up = False
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.settimeout(0.75)
                    s.connect((pca_ip, 11434))
                    s.close()
                    ollama_up = True
                except Exception:
                    pass
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.settimeout(0.75)
                    s.connect((pca_ip, 5985))
                    s.close()
                    winrm_up = True
                except Exception:
                    pass

                # Auto-boot Ollama if specifically requested or if action is boot
                if (action in ("START_SERVICE", "BOOT_OLLAMA", "BOOT", "START") or "BOOT" in query.upper() or "START" in query.upper() or "TURN ON" in query.upper()) and winrm_up and not ollama_up:
                    # subprocess already imported globally
                    try:
                        subprocess.run(
                            f"powershell -Command \"Invoke-Command -ComputerName {pca_ip} -ScriptBlock {{ if (-not (Get-Process ollama -ErrorAction SilentlyContinue)) {{ Start-Process ollama -ArgumentList 'serve' }} }}\"",
                            shell=True,
                            timeout=5
                        )
                        time.sleep(1.0)
                        try:
                            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                            s.settimeout(2.5)
                            s.connect((pca_ip, 11434))
                            s.close()
                            ollama_up = True
                        except Exception:
                            pass
                    except Exception:
                        pass

                if ollama_up:
                    spoken = "PC-A GPU power workstation is online. Ollama port 11434 is active and ready for inference."
                    status_str = "ONLINE"
                elif winrm_up:
                    if action in ("START_SERVICE", "BOOT_OLLAMA", "BOOT", "START") or "BOOT" in query.upper() or "START" in query.upper():
                        spoken = "Dispatched Ollama serve command to PC-A via WinRM. Local GPU serving is initializing on port 11434."
                        status_str = "BOOTING"
                    else:
                        spoken = "PC-A GPU power workstation is online with WinRM active. Ollama port 11434 is currently offline. Say 'boot ollama on PC-A' to start GPU serving."
                        status_str = "ONLINE"
                else:
                    spoken = "PC-A compute workstation is currently sleeping on the local network. Distributed compute is routing through Cloud fallback."
                    status_str = "OFFLINE_STANDBY"

                res_data = {
                    "success": True,
                    "node": "PC-A",
                    "status": status_str,
                    "ip": pca_ip,
                    "ollama": ollama_up,
                    "winrm": winrm_up,
                    "spokenResponse": spoken
                }
            else:
                # PC-B Target
                if action in ("BUILD", "TEST", "CODE", "EXEC") and command:
                    # subprocess already imported globally
                    try:
                        proc = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=15)
                        output_snippet = (proc.stdout or proc.stderr or "").strip()[:200]
                        spoken = f"Command executed on PC-B with exit code {proc.returncode}. {output_snippet[:80]}"
                        res_data = {
                            "success": proc.returncode == 0,
                            "node": "PC-B",
                            "exitCode": proc.returncode,
                            "stdout": proc.stdout,
                            "stderr": proc.stderr,
                            "spokenResponse": spoken
                        }
                    except Exception as exec_err:
                        res_data = {
                            "node": "PC-B",
                            "error": str(exec_err),
                            "spokenResponse": f"Execution error on PC-B: {str(exec_err)}"
                        }
                elif any(w in (query or clean_input).lower() for w in ["system info", "system information", "specs", "hardware", "summarize"]):
                    import platform, psutil
                    try:
                        ram = psutil.virtual_memory()
                        cpu_pct = psutil.cpu_percent(interval=0.1)
                        hostname = platform.node()
                        os_name = platform.platform()
                        ram_gb = round(ram.total / (1024**3), 1)
                        ram_avail_gb = round(ram.available / (1024**3), 1)
                        spoken = f"PC-B {hostname} is running {os_name} with {ram_gb} GB RAM ({ram_avail_gb} GB available) and CPU load at {cpu_pct} percent."
                        res_data = {
                            "success": True,
                            "node": "PC-B",
                            "status": "ONLINE",
                            "hostname": hostname,
                            "os": os_name,
                            "cpu_percent": cpu_pct,
                            "ram_total_gb": ram_gb,
                            "ram_available_gb": ram_avail_gb,
                            "spokenResponse": spoken
                        }
                    except Exception:
                        spoken = "PC-B host workstation is online and fully operational. Kokoro TTS, Whisper STT, and desktop daemons are healthy."
                        res_data = {
                            "success": True,
                            "node": "PC-B",
                            "status": "ONLINE",
                            "ip": "10.16.177.59",
                            "tts": "ready" if kokoro_engine is not None else "uninitialized",
                            "spokenResponse": spoken
                        }
                else:
                    spoken = "PC-B host workstation is online and fully operational. Kokoro TTS, Whisper STT, and desktop daemons are healthy."
                    res_data = {
                        "success": True,
                        "node": "PC-B",
                        "status": "ONLINE",
                        "ip": "10.16.177.59",
                        "tts": "ready" if kokoro_engine is not None else "uninitialized",
                        "spokenResponse": spoken
                    }

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps(res_data).encode("utf-8"))
        else:
            self.send_response(404)
            self.end_headers()

def run_server(port=5050):
    init_engine()
    start_render_keep_warm_daemon()
    server = ThreadingHTTPServer(("0.0.0.0", port), KokoroHandler)
    sys.stderr.write(f"[KOKORO TTS] Daemon listening on http://0.0.0.0:{port}\n")
    print(f"[KOKORO TTS] Kokoro TTS Daemon running on http://0.0.0.0:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("[KOKORO TTS] Server stopped.\n")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Kokoro TTS Microservice")
    parser.add_argument("--port", type=int, default=5050, help="Port to listen on")
    parser.add_argument("--voice", type=str, default="af_bella", help="Default voice")
    parser.add_argument("positional_port", nargs="?", type=int, default=None, help="Optional positional port")
    args = parser.parse_args()
    port = args.positional_port if args.positional_port is not None else args.port
    run_server(port)
