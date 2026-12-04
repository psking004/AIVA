"""AIVA Distributed Node Observability & Execution CLI.

Interactive command-line tool to inspect cluster nodes, dispatch authenticated tasks,
observe real-time execution receipts, and monitor Server-Sent Events (SSE).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional


def print_header(title: str) -> None:
    print("\n" + "=" * 70)
    print(f"  {title.upper()}")
    print("=" * 70)


def format_table(headers: list, rows: list) -> None:
    col_widths = [len(h) for h in headers]
    for row in rows:
        for idx, val in enumerate(row):
            col_widths[idx] = max(col_widths[idx], len(str(val)))

    header_str = " | ".join(f"{h:<{col_widths[i]}}" for i, h in enumerate(headers))
    separator = "-+-".join("-" * col_widths[i] for i in range(len(headers)))
    print(header_str)
    print(separator)
    for row in rows:
        print(" | ".join(f"{str(val):<{col_widths[i]}}" for i, val in enumerate(row)))


def cmd_status(args: argparse.Namespace) -> None:
    gateway_url = args.gateway.rstrip("/")
    try:
        req = urllib.request.Request(f"{gateway_url}/nodes")
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            nodes = data.get("nodes", [])

        print_header("AIVA Distributed Node Cluster Status")
        print(f"Gateway: {gateway_url} | Registered Nodes: {len(nodes)}\n")

        if not nodes:
            print("No nodes currently registered with the cluster gateway.")
            return

        headers = ["Node ID", "Name", "Hostname", "Status", "Transport", "Workload", "Last Seen"]
        rows = []
        now = time.time()
        for n in nodes:
            elapsed = round(now - n.get("last_heartbeat", now), 1)
            rows.append([
                n.get("node_id"),
                n.get("name"),
                n.get("hostname"),
                n.get("status", "unknown").upper(),
                n.get("transport_url", "none"),
                n.get("current_workload", 0),
                f"{elapsed}s ago",
            ])
        format_table(headers, rows)

    except Exception as e:
        print(f"Failed to query cluster gateway at {gateway_url}: {e}", file=sys.stderr)


def cmd_dispatch(args: argparse.Namespace) -> None:
    gateway_url = args.gateway.rstrip("/")
    params = {}
    if args.params:
        try:
            params = json.loads(args.params)
        except Exception as e:
            print(f"Invalid JSON parameters: {e}", file=sys.stderr)
            sys.exit(1)

    payload = {
        "capability": args.capability,
        "action": args.action,
        "parameters": params,
        "target_node": args.target,
        "timeout_seconds": args.timeout,
    }

    print_header("Dispatching Distributed Task")
    print(f"Target Node: {args.target or 'AUTO'}")
    print(f"Capability:  {args.capability}")
    print(f"Action:      {args.action}")
    print(f"Parameters:  {json.dumps(params)}\n")

    req = urllib.request.Request(
        f"{gateway_url}/tasks/dispatch",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=args.timeout + 5) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        print("--> DISPATCH RESULT:")
        print(f"Task ID:      {result.get('task_id')}")
        print(f"Final State:  {result.get('state')}")
        print(f"Status:       {result.get('status').upper()}")

        receipt = result.get("receipt")
        if receipt:
            print("\n[EXECUTION RECEIPT]")
            print(f"  Node ID:      {receipt.get('node_id')}")
            print(f"  Duration:     {round(receipt.get('completed_at', 0) - receipt.get('started_at', 0), 3)}s")
            print(f"  Result:       {json.dumps(receipt.get('result', {}), indent=4)}")

        verification = result.get("verification")
        if verification:
            v_status = "PASS (VERIFIED)" if verification.get("verified") else "FAIL (UNVERIFIED)"
            print(f"\n[INDEPENDENT VERIFICATION] -> {v_status}")
            print(f"  Passed Checks: {', '.join(verification.get('checks_passed', []))}")
            if verification.get("checks_failed"):
                print(f"  Failed Checks: {', '.join(verification.get('checks_failed', []))}")
            print(f"  Audit Notes:   {verification.get('audit_notes')}")

    except urllib.error.HTTPError as he:
        body = he.read().decode("utf-8", errors="ignore")
        print(f"Task execution failed [HTTP {he.code}]: {body}", file=sys.stderr)
    except Exception as e:
        print(f"Failed to dispatch task: {e}", file=sys.stderr)


def cmd_events(args: argparse.Namespace) -> None:
    gateway_url = args.gateway.rstrip("/")
    url = f"{gateway_url}/events"
    print_header(f"Streaming AIVA Server-Sent Events (SSE) from {url}")
    print("Press Ctrl+C to disconnect.\n")

    try:
        req = urllib.request.Request(url, headers={"Accept": "text/event-stream"})
        with urllib.request.urlopen(req) as resp:
            event_type = ""
            event_id = ""
            for raw_line in resp:
                line = raw_line.decode("utf-8").strip()
                if not line:
                    continue
                if line.startswith("event:"):
                    event_type = line[6:].strip()
                elif line.startswith("id:"):
                    event_id = line[3:].strip()
                elif line.startswith("data:"):
                    data_str = line[5:].strip()
                    try:
                        data = json.loads(data_str)
                        ts = time.strftime("%H:%M:%S", time.localtime(data.get("timestamp", time.time())))
                        print(f"[{ts}] [{event_type.upper()}] Task: {data.get('task_id', '-')} | Node: {data.get('target_node', '-')} | State: {data.get('state', '-')}")
                    except Exception:
                        print(f"[{event_type}] {data_str}")
    except KeyboardInterrupt:
        print("\nDisconnected from event stream.")
    except Exception as e:
        print(f"Event stream error: {e}", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description="AIVA Distributed Node CLI")
    parser.add_argument("--gateway", default="http://127.0.0.1:5051", help="Cluster Gateway URL")
    subparsers = parser.add_subparsers(dest="command")

    # Status
    subparsers.add_parser("status", help="Show cluster node status and heartbeats")

    # Dispatch
    p_disp = subparsers.add_parser("dispatch", help="Dispatch a task")
    p_disp.add_argument("--capability", required=True, help="Capability (application_launch, system_info, file_operations)")
    p_disp.add_argument("--action", required=True, help="Action name")
    p_disp.add_argument("--target", default="auto", help="Target node (pc-a, pc-b, auto)")
    p_disp.add_argument("--params", default="{}", help="JSON string parameters")
    p_disp.add_argument("--timeout", type=int, default=20, help="Timeout in seconds")

    # Events
    subparsers.add_parser("events", help="Stream live Server-Sent Events (SSE)")

    args = parser.parse_args()
    if args.command == "status":
        cmd_status(args)
    elif args.command == "dispatch":
        cmd_dispatch(args)
    elif args.command == "events":
        cmd_events(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
