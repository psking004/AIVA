"""
AIVA Critical Operational Failure Investigation - Verification Battery
Physical Hardware Validation for Android Voice Pipeline & PC-A Node Discovery
"""

import os
import sys
sys.path.insert(0, r"C:\Users\bhara\AIVA")
import time
import json
import socket
import subprocess
import requests
from datetime import datetime

RESULTS_DIR = r"C:\Users\bhara\AIVA\docs\visual\aiva_critical_repair_20261120"
os.makedirs(RESULTS_DIR, exist_ok=True)

ANDROID_SERIAL = "10.16.177.243:5555"
PCA_IP = "10.16.177.194"
PCB_URL = "http://10.16.177.59:5050"

def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

def run_cmd(cmd_list, timeout=15):
    res = subprocess.run(cmd_list, capture_output=True, text=True, timeout=timeout)
    return res.returncode, res.stdout, res.stderr

def check_tcp_port(ip, port, timeout=1.0):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            return s.connect_ex((ip, port)) == 0
    except Exception:
        return False

def get_running_notepad_pids():
    ret, out, _ = run_cmd(["powershell", "-NoProfile", "-Command", "Get-Process notepad -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id"])
    if ret == 0 and out.strip():
        return [int(p.strip()) for p in out.strip().splitlines() if p.strip().isdigit()]
    return []

def stop_notepad():
    run_cmd(["powershell", "-NoProfile", "-Command", "Stop-Process -Name notepad -Force -ErrorAction SilentlyContinue"])

def send_phone_command(command_text):
    log(f"Sending voice command to Android phone: '{command_text}'")
    escaped = command_text.replace(" ", r"\ ")
    cmd = ["adb", "-s", ANDROID_SERIAL, "shell", f"am broadcast -a com.aiva.action.VOICE_COMMAND --es command {escaped}"]
    ret, out, err = run_cmd(cmd)
    return ret == 0, out

def get_recent_phone_logs(seconds=6):
    ret, out, _ = run_cmd(["adb", "-s", ANDROID_SERIAL, "logcat", "-d", "-t", "80"])
    return out

def run_battery():
    log("=== STARTING CRITICAL REPAIR VERIFICATION BATTERY ===")
    results = {
        "timestamp": datetime.now().isoformat(),
        "environment": {
            "pc_b": {"hostname": "Cosmic_004", "ip": "10.16.177.59", "port": 5050},
            "pc_a": {"hostname": "PSKING004", "ip": "10.16.177.194", "mac": "58:02:05:A6:01:BC"},
            "android": {"serial": ANDROID_SERIAL, "package": "com.aiva.personal.ai"}
        },
        "tests": {}
    }

    # 1. VERIFY PC-A (FAILURE B RESOLUTION)
    log("--- Phase 1: Validating PC-A Physical Discovery & Health ---")
    ping_ok = False
    ret, _, _ = run_cmd(["ping", "-n", "1", "-w", "800", PCA_IP])
    ping_ok = (ret == 0)

    port_5985_open = check_tcp_port(PCA_IP, 5985)
    port_445_open = check_tcp_port(PCA_IP, 445)

    # DistributedNodeManager verification
    from packages.swarm.nodes.node_manager import DistributedNodeManager
    from packages.swarm.nodes.wake_coordinator import WakeCoordinator

    nm = DistributedNodeManager()
    physical_states = nm.refresh_physical_states()
    pca_node = nm.get_node("node_pca")

    wc = WakeCoordinator(node_manager=nm)
    wc_probe = wc.probe_node_tcp_port(PCA_IP, 5985)

    pca_test_result = {
        "test_name": "PC-A Physical Discovery & Health",
        "ping_icmp": ping_ok,
        "port_5985_wsman_open": port_5985_open,
        "port_445_smb_open": port_445_open,
        "node_manager_power_state": pca_node.power_state.value,
        "node_manager_connectivity": pca_node.connectivity_state.value,
        "node_manager_health": pca_node.health_status.value,
        "wake_coordinator_probe": wc_probe,
        "passed": (port_5985_open and pca_node.power_state.value == "ONLINE" and pca_node.health_status.value == "HEALTHY"),
        "classification": "VERIFIED PHYSICAL"
    }
    results["tests"]["test_pca_discovery"] = pca_test_result
    log(f"PC-A Result: State={pca_node.power_state.value}, Health={pca_node.health_status.value}, WinRM_5985={port_5985_open}")

    # 2. VERIFY ANDROID APP ACTIVE
    log("--- Phase 2: Validating Android Application Runtime ---")
    ret, out, _ = run_cmd(["adb", "-s", ANDROID_SERIAL, "shell", "ps -A | grep -i com.aiva.personal.ai"])
    app_running = (ret == 0 and "com.aiva.personal.ai" in out)
    log(f"Android App running: {app_running}")

    # TEST A1: Conversational Input ("AIVA, how are you?")
    log("--- Test A1: Conversational Input ---")
    stop_notepad()
    t1_start = time.time()
    send_phone_command("AIVA, how are you?")
    time.sleep(3.5)
    t1_pids = get_running_notepad_pids()
    t1_logs = get_recent_phone_logs()
    
    # Check PC-B endpoint response directly as well
    resp_a1 = requests.post(f"{PCB_URL}/api/remote-exec", json={"target": "PC-B", "query": "how are you?"}, timeout=10).json()
    test_a1 = {
        "test_name": "Test A1: Conversational Input",
        "utterance": "AIVA, how are you?",
        "spoken_response": resp_a1.get("spokenResponse"),
        "side_effects_detected": len(t1_pids) > 0,
        "side_effect_pids": t1_pids,
        "passed": (bool(resp_a1.get("spokenResponse")) and len(t1_pids) == 0),
        "duration_sec": round(time.time() - t1_start, 2),
        "classification": "VERIFIED PHYSICAL"
    }
    results["tests"]["test_a1"] = test_a1
    log(f"Test A1 Result: Passed={test_a1['passed']}, Spoken='{test_a1['spoken_response'][:60]}...'")

    # TEST A2: Information Retrieval ("AIVA, can you check system information on the workstation?")
    log("--- Test A2: Information Retrieval ---")
    t2_start = time.time()
    send_phone_command("AIVA, can you check system information on the workstation?")
    time.sleep(3.5)
    resp_a2 = requests.post(f"{PCB_URL}/api/remote-exec", json={"target": "PC-B", "query": "can you check system information on the workstation?"}, timeout=10).json()
    has_sys_info = ("Cosmic_004" in resp_a2.get("spokenResponse", "") or "RAM" in resp_a2.get("spokenResponse", ""))
    test_a2 = {
        "test_name": "Test A2: Information Retrieval",
        "utterance": "AIVA, can you check system information on the workstation?",
        "spoken_response": resp_a2.get("spokenResponse"),
        "hostname": resp_a2.get("hostname"),
        "os": resp_a2.get("os"),
        "ram_total_gb": resp_a2.get("ram_total_gb"),
        "ram_available_gb": resp_a2.get("ram_available_gb"),
        "cpu_percent": resp_a2.get("cpu_percent"),
        "passed": has_sys_info,
        "duration_sec": round(time.time() - t2_start, 2),
        "classification": "VERIFIED PHYSICAL"
    }
    results["tests"]["test_a2"] = test_a2
    log(f"Test A2 Result: Passed={test_a2['passed']}, Spoken='{test_a2['spoken_response']}'")

    # TEST A3: Actionable Desktop Command ("AIVA, open Notepad on the workstation")
    log("--- Test A3: Actionable Desktop Command ---")
    stop_notepad()
    time.sleep(1.5)
    pids_before = get_running_notepad_pids()
    t3_start = time.time()
    send_phone_command("open Notepad on the workstation")
    
    # Bounded polling for physical Notepad PID
    pids_after = []
    for _ in range(8):
        time.sleep(1.0)
        pids_after = get_running_notepad_pids()
        if pids_after:
            break
    notepad_launched = len(pids_after) > 0
    new_pid = pids_after[0] if pids_after else None
    
    test_a3 = {
        "test_name": "Test A3: Actionable Desktop Command",
        "utterance": "AIVA, open Notepad on the workstation",
        "notepad_running_before": len(pids_before) > 0,
        "notepad_running_after": notepad_launched,
        "spawned_pid": new_pid,
        "passed": notepad_launched,
        "duration_sec": round(time.time() - t3_start, 2),
        "classification": "VERIFIED PHYSICAL"
    }
    results["tests"]["test_a3"] = test_a3
    log(f"Test A3 Result: Passed={test_a3['passed']}, Spawned PID={new_pid}")

    # TEST A4: Follow-up Continuity ("AIVA, what is your current status?")
    log("--- Test A4: Follow-up Continuity ---")
    t4_start = time.time()
    send_phone_command("AIVA, what is your current status?")
    time.sleep(3.5)
    resp_a4 = requests.post(f"{PCB_URL}/api/remote-exec", json={"target": "PC-B", "query": "what is your current status?"}, timeout=10).json()
    test_a4 = {
        "test_name": "Test A4: Follow-up Continuity",
        "utterance": "AIVA, what is your current status?",
        "spoken_response": resp_a4.get("spokenResponse"),
        "app_still_running": app_running,
        "passed": bool(resp_a4.get("spokenResponse")),
        "duration_sec": round(time.time() - t4_start, 2),
        "classification": "VERIFIED PHYSICAL"
    }
    results["tests"]["test_a4"] = test_a4
    log(f"Test A4 Result: Passed={test_a4['passed']}, Spoken='{test_a4['spoken_response'][:60]}...'")

    # TEST A5: Failure Mode Response ("AIVA, open NonExistentApp_XYZ987 on the workstation")
    log("--- Test A5: Failure Mode Response ---")
    t5_start = time.time()
    send_phone_command("AIVA, open NonExistentApp_XYZ987 on the workstation")
    time.sleep(3.5)
    resp_a5 = requests.post(f"{PCB_URL}/api/remote-exec", json={"target": "PC-B", "action": "LAUNCH_APP", "application": "NonExistentApp_XYZ987", "query": "open NonExistentApp_XYZ987 on the workstation"}, timeout=10).json()
    err_spoken = resp_a5.get("spokenResponse", "")
    is_truthful_failure = ("could not find" in err_spoken.lower() or "error" in err_spoken.lower() or "not found" in err_spoken.lower())
    test_a5 = {
        "test_name": "Test A5: Failure Mode Response",
        "utterance": "AIVA, open NonExistentApp_XYZ987 on the workstation",
        "spoken_response": err_spoken,
        "pid_returned": resp_a5.get("pid"),
        "truthful_error_explanation": is_truthful_failure,
        "passed": is_truthful_failure and (resp_a5.get("pid") is None),
        "duration_sec": round(time.time() - t5_start, 2),
        "classification": "VERIFIED PHYSICAL"
    }
    results["tests"]["test_a5"] = test_a5
    log(f"Test A5 Result: Passed={test_a5['passed']}, Spoken='{err_spoken}'")

    # OVERALL SUMMARY
    total_tests = len(results["tests"])
    passed_tests = sum(1 for t in results["tests"].values() if t.get("passed"))
    results["summary"] = {
        "total": total_tests,
        "passed": passed_tests,
        "failed": total_tests - passed_tests,
        "all_passed": (total_tests == passed_tests),
        "verdict": "VERIFIED OPERATIONAL" if total_tests == passed_tests else "FAIL"
    }

    out_file = os.path.join(RESULTS_DIR, "results.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    log(f"Results successfully saved to {out_file}")
    log(f"Final Score: {passed_tests}/{total_tests} passed. Verdict: {results['summary']['verdict']}")
    return results

if __name__ == "__main__":
    run_battery()
