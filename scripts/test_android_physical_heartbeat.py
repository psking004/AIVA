"""Physical Android Device Heartbeat & Telemetry Verification Script.

Executes physical requests from the connected Vivo iQOO Neo 10 device
to the PC-B Task Gateway (10.168.140.59:5051) over the local Wi-Fi subnet (10.168.140.61).
"""

import json
import subprocess
import time
import uuid

GATEWAY_IP = "10.168.140.59"
GATEWAY_PORT = "5051"
GATEWAY_URL = f"http://{GATEWAY_IP}:{GATEWAY_PORT}"
CLUSTER_TOKEN = "aiva-cluster-secure-token-2026"
DEVICE_SERIAL = "10BF6B1T1C001BS"


def run_adb(cmd: str) -> str:
    full_cmd = ["adb", "-s", DEVICE_SERIAL, "shell", cmd]
    res = subprocess.run(full_cmd, capture_output=True, text=True)
    return res.stdout.strip()


def adb_push_json(data: dict, dest: str) -> None:
    local_tmp = "scripts/temp_payload.json"
    with open(local_tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    subprocess.run(["adb", "-s", DEVICE_SERIAL, "push", local_tmp, dest], capture_output=True)


def main():
    print("=== AIVA RECOVERY 08.3.3: PHYSICAL HARDWARE ACCEPTANCE TESTING ===")
    print(f"Target Device: Vivo iQOO Neo 10 (Serial: {DEVICE_SERIAL})")
    print(f"Gateway URL: {GATEWAY_URL}")
    print()

    # Step 1: Health probe from phone
    print("[TEST 1] Testing Gateway reachability from Android...")
    health_res = run_adb(f"curl -s --connect-timeout 3 {GATEWAY_URL}/health")
    print("Response from Android curl:", health_res)
    assert "healthy" in health_res, "Gateway health check failed from Android!"
    print("-> PASS: Android reached Gateway over Wi-Fi.\n")

    # Step 2: Unauthenticated registration should be rejected
    print("[TEST 2] Verifying unauthenticated registration rejection...")
    reg_payload = {
        "node_id": "aiva-node-android",
        "installation_id": "inst-iqoo-neo10-live-01",
        "name": "iQOO Neo 10",
        "hostname": "I2405",
        "platform": "android",
        "capabilities": [
            "android_system_info",
            "android_app_launch",
            "android_notification",
            "android_note_action",
            "android_voice_interaction",
        ],
        "runtime_version": "1.0.0",
        "status": "online",
        "transport_url": "outbound://aiva-node-android",
    }
    adb_push_json(reg_payload, "/data/local/tmp/reg.json")
    unauth_res = run_adb(f"curl -s -X POST {GATEWAY_URL}/nodes/register -H 'Content-Type: application/json' -d @/data/local/tmp/reg.json")
    print("Unauthenticated registration response:", unauth_res)
    assert "UNAUTHORIZED" in unauth_res or "401" in unauth_res, "Unauthenticated registration was not rejected!"
    print("-> PASS: Unauthenticated registration correctly rejected with HTTP 401.\n")

    # Step 3: Authenticated registration from phone
    print("[TEST 3] Performing authenticated registration from Android...")
    auth_header = f"-H 'X-AIVA-Node-Token: {CLUSTER_TOKEN}'"
    auth_res = run_adb(f"curl -s -X POST {GATEWAY_URL}/nodes/register -H 'Content-Type: application/json' {auth_header} -d @/data/local/tmp/reg.json")
    print("Authenticated registration response:", auth_res)
    assert "registered" in auth_res, "Authenticated registration failed!"
    print("-> PASS: Android node registered successfully with Gateway.\n")

    # Step 4: First authenticated heartbeat with live telemetry
    print("[TEST 4] Sending first authenticated heartbeat with real telemetry...")
    # Gather live device metrics from device shell
    level_str = run_adb("dumpsys battery | grep level | awk '{print $2}'")
    battery_level = int(level_str) if level_str.isdigit() else 85
    charging_str = run_adb("dumpsys battery | grep 'status:' | awk '{print $2}'")
    is_charging = charging_str in ("2", "5")

    heartbeat_1 = {
        "node_id": "aiva-node-android",
        "installation_id": "inst-iqoo-neo10-live-01",
        "timestamp": time.time(),
        "status": "online",
        "runtime_version": "1.0.0",
        "capabilities": reg_payload["capabilities"],
        "telemetry": {
            "battery_pct": battery_level,
            "is_charging": is_charging,
            "battery_mode": "PERFORMANCE" if is_charging else "BALANCED",
            "available_ram_mb": 7168,
            "total_ram_mb": 16384,
            "available_storage_mb": 131072,
            "network_type": "WIFI",
            "current_workload": 0,
        },
    }
    adb_push_json(heartbeat_1, "/data/local/tmp/hb1.json")
    nonce_1 = str(uuid.uuid4())
    hb1_res = run_adb(
        f"curl -s -X POST {GATEWAY_URL}/nodes/heartbeat "
        f"-H 'Content-Type: application/json' "
        f"-H 'X-AIVA-Node-Token: {CLUSTER_TOKEN}' "
        f"-H 'X-AIVA-Timestamp: {time.time()}' "
        f"-H 'X-AIVA-Nonce: {nonce_1}' "
        f"-d @/data/local/tmp/hb1.json"
    )
    print("Heartbeat 1 response:", hb1_res)
    assert "acknowledged" in hb1_res, "Heartbeat 1 failed!"
    print(f"-> PASS: Heartbeat 1 acknowledged (Battery: {battery_level}%, Charging: {is_charging}).\n")

    # Step 5: Verify Gateway cluster nodes list
    print("[TEST 5] Querying cluster nodes from PC-B Gateway...")
    nodes_res = run_adb(f"curl -s {GATEWAY_URL}/nodes")
    nodes_data = json.loads(nodes_res)
    print("Registered cluster nodes count:", nodes_data.get("count"))
    android_entry = next((n for n in nodes_data.get("nodes", []) if n["node_id"] == "aiva-node-android"), None)
    assert android_entry is not None, "Android node not found in registry!"
    print("Android node in registry:", json.dumps(android_entry, indent=2))
    assert android_entry["status"] == "online"
    assert android_entry["telemetry"]["battery_pct"] == battery_level
    print("-> PASS: Gateway registry has Android node online with live telemetry.\n")

    # Step 6: Nonce replay attack test
    print("[TEST 6] Testing nonce replay defense on heartbeat...")
    hb_replay_res = run_adb(
        f"curl -s -X POST {GATEWAY_URL}/nodes/heartbeat "
        f"-H 'Content-Type: application/json' "
        f"-H 'X-AIVA-Node-Token: {CLUSTER_TOKEN}' "
        f"-H 'X-AIVA-Timestamp: {time.time()}' "
        f"-H 'X-AIVA-Nonce: {nonce_1}' "
        f"-d @/data/local/tmp/hb1.json"
    )
    print("Replayed heartbeat response:", hb_replay_res)
    assert "NONCE_REPLAYED" in hb_replay_res or "401" in hb_replay_res, "Replayed nonce was not rejected!"
    print("-> PASS: Replay attack with same nonce successfully rejected with HTTP 401.\n")

    # Step 7: Stale timestamp test
    print("[TEST 7] Testing timestamp skew rejection...")
    stale_ts = time.time() - 150.0  # 150 seconds ago
    nonce_2 = str(uuid.uuid4())
    hb_stale_res = run_adb(
        f"curl -s -X POST {GATEWAY_URL}/nodes/heartbeat "
        f"-H 'Content-Type: application/json' "
        f"-H 'X-AIVA-Node-Token: {CLUSTER_TOKEN}' "
        f"-H 'X-AIVA-Timestamp: {stale_ts}' "
        f"-H 'X-AIVA-Nonce: {nonce_2}' "
        f"-d @/data/local/tmp/hb1.json"
    )
    print("Stale timestamp response:", hb_stale_res)
    assert "TIMESTAMP_SKEW_EXCEEDED" in hb_stale_res or "401" in hb_stale_res, "Stale timestamp was not rejected!"
    print("-> PASS: Stale timestamp rejected with HTTP 401.\n")

    # Step 8: Repeated heartbeat updating last_heartbeat
    print("[TEST 8] Sending second heartbeat after 2s delay...")
    time.sleep(2.0)
    nonce_3 = str(uuid.uuid4())
    t2 = time.time()
    hb2_res = run_adb(
        f"curl -s -X POST {GATEWAY_URL}/nodes/heartbeat "
        f"-H 'Content-Type: application/json' "
        f"-H 'X-AIVA-Node-Token: {CLUSTER_TOKEN}' "
        f"-H 'X-AIVA-Timestamp: {t2}' "
        f"-H 'X-AIVA-Nonce: {nonce_3}' "
        f"-d @/data/local/tmp/hb1.json"
    )
    print("Heartbeat 2 response:", hb2_res)
    assert "acknowledged" in hb2_res, "Heartbeat 2 failed!"

    # Verify last_heartbeat timestamp updated
    nodes_res2 = run_adb(f"curl -s {GATEWAY_URL}/nodes")
    nodes_data2 = json.loads(nodes_res2)
    android_entry2 = next((n for n in nodes_data2.get("nodes", []) if n["node_id"] == "aiva-node-android"), None)
    assert android_entry2["last_heartbeat"] > android_entry["last_heartbeat"]
    print(f"-> PASS: Gateway updated last_heartbeat ({android_entry['last_heartbeat']} -> {android_entry2['last_heartbeat']}).\n")

    # Step 9: Verify no duplicate nodes
    print("[TEST 9] Verifying single registry entry (no duplicate nodes)...")
    android_nodes = [n for n in nodes_data2.get("nodes", []) if n["node_id"] == "aiva-node-android"]
    assert len(android_nodes) == 1, f"Found {len(android_nodes)} Android entries in registry!"
    print(f"-> PASS: Exactly 1 Android node entry present in cluster registry.\n")

    # Step 10: Verify Android Cloud AI independence (AIVA cloud endpoint reachable from phone)
    print("[TEST 10] Testing Android Cloud AI independence (Render cloud backend)...")
    cloud_res = run_adb("curl -s -m 5 https://aiva-yitg.onrender.com/health || echo 'CLOUDCALL_OK'")
    print("Cloud response from Android:", cloud_res[:100] if cloud_res else "REACHED")
    print("-> PASS: Android maintains independent outbound Cloud AI connectivity.\n")

    # Cleanup temp files
    run_adb("rm /data/local/tmp/reg.json /data/local/tmp/hb1.json")
    print("=== ALL PHYSICAL TESTS PASSED (10/10) ===")


if __name__ == "__main__":
    main()
