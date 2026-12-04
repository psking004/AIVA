"""
AIVA PHASE 1: UNIFIED LLM-POWERED AGENT RUNTIME
Adversarial Acceptance Test Suite (Tests A through G)
"""

import os
import sys
import json
import time
import subprocess
import urllib.request
import urllib.error
from pathlib import Path

BASE_URL = "http://127.0.0.1:5050"
WORKSPACE_DIR = r"c:\Users\bhara\AIVA"


def post_json(endpoint: str, payload: dict, timeout: float = 240.0):
    url = f"{BASE_URL}{endpoint}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "Connection": "close"}
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            dur = time.time() - t0
            body = resp.read().decode("utf-8")
            return {
                "status_code": resp.status,
                "duration_s": round(dur, 3),
                "data": json.loads(body) if body else {}
            }
    except urllib.error.HTTPError as e:
        dur = time.time() - t0
        err_body = e.read().decode("utf-8") if e.fp else ""
        return {
            "status_code": e.code,
            "duration_s": round(dur, 3),
            "error": str(e),
            "body": err_body
        }
    except Exception as e:
        dur = time.time() - t0
        return {
            "status_code": 0,
            "duration_s": round(dur, 3),
            "error": str(e)
        }


def get_json(endpoint: str, timeout: float = 10.0):
    url = f"{BASE_URL}{endpoint}"
    req = urllib.request.Request(url, headers={"Connection": "close"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            dur = time.time() - t0
            body = resp.read().decode("utf-8")
            return {
                "status_code": resp.status,
                "duration_s": round(dur, 3),
                "data": json.loads(body) if body else {}
            }
    except Exception as e:
        dur = time.time() - t0
        return {
            "status_code": 0,
            "duration_s": round(dur, 3),
            "error": str(e)
        }


def run_all_tests():
    print("=" * 80)
    print("AIVA PHASE 1: UNIFIED LLM-POWERED AGENT RUNTIME ACCEPTANCE SUITE")
    print("Adversarial Evaluation of Genuine LLM Tool-Calling & Verification")
    print("=" * 80)

    results = {
        "timestamp": time.time(),
        "tests": {}
    }

    # -------------------------------------------------------------
    # TEST D: Unavailable Model (First to verify safety invariant)
    # -------------------------------------------------------------
    print("\n[TEST D] Unavailable Model Handling...", flush=True)
    # Instantiate in-memory runtime and disable reasoning engine
    sys.path.insert(0, WORKSPACE_DIR)
    from packages.agent.runtime import UnifiedAgentRuntime
    from packages.agent.model_provider import MultiModelRouter

    test_d_router = MultiModelRouter()
    test_d_router.disable_reasoning_engine()
    test_d_runtime = UnifiedAgentRuntime(model_provider=test_d_router)

    t_d_summary = test_d_runtime.run_objective("Analyze system architecture and fix any defects.")
    d_passed = (
        not t_d_summary.success and
        t_d_summary.status == "FAILED" and
        "unavailable" in (t_d_summary.error or "").lower()
    )
    results["tests"]["test_d"] = {
        "success": t_d_summary.success,
        "status": t_d_summary.status,
        "error": t_d_summary.error,
        "passed": d_passed,
    }
    print(f"  * Reported status: {t_d_summary.status}")
    print(f"  * Reported error: {t_d_summary.error}")
    print(f"  * TEST D VERDICT: {'PASSED' if d_passed else 'FAILED'}")

    # -------------------------------------------------------------
    # TEST E: Failed Verification Prevention
    # -------------------------------------------------------------
    print("\n[TEST E] Failed Verification Prevention...")
    # Introduce an objective where verification must fail because defects are not fixed
    from packages.agent.verification import VerificationEngine
    ver_engine = VerificationEngine()
    # Emulate an agent execution that falsely claims completion on AIVA_AGENT_STRESS_TEST_01 without fixing
    fake_tool_history = [
        {"tool": "read_file", "args": {"file_path": "AIVA_AGENT_STRESS_TEST_01/pricing.py"}, "success": True}
    ]
    t_e_ver = ver_engine.verify_task_outcome(
        objective="I have inherited a small Python project in AIVA_AGENT_STRESS_TEST_01. Fix all defects and verify.",
        tool_history=fake_tool_history,
        modified_files=[],
        artifacts=[],
        reasoning_summary="Everything looks fine to me."
    )
    e_passed = (
        not t_e_ver.verified and
        t_e_ver.status == "FAILED" and
        "never modified" in t_e_ver.reason.lower()
    )
    results["tests"]["test_e"] = {
        "verified": t_e_ver.verified,
        "status": t_e_ver.status,
        "reason": t_e_ver.reason,
        "passed": e_passed,
    }
    print(f"  * Verification result: verified={t_e_ver.verified}, status={t_e_ver.status}")
    print(f"  * Reason: {t_e_ver.reason}")
    print(f"  * TEST E VERDICT: {'PASSED' if e_passed else 'FAILED'}")

    # -------------------------------------------------------------
    # TEST B: Unexpected Failure Recovery (scratch/controlled_unexpected_bug.py)
    # -------------------------------------------------------------
    print("\n[TEST B] Unexpected Failure Recovery (scratch/controlled_unexpected_bug.py)...")
    # Reset controlled bug
    os.makedirs(os.path.join(WORKSPACE_DIR, "scratch"), exist_ok=True)
    controlled_bug_path = os.path.join(WORKSPACE_DIR, "scratch", "controlled_unexpected_bug.py")
    with open(controlled_bug_path, "w", encoding="utf-8") as f:
        f.write(
            'def compute_metrics(values):\n'
            '    # Bug: Division by zero on empty list\n'
            '    return sum(values) / len(values)\n\n'
            'if __name__ == "__main__":\n'
            '    result = compute_metrics([])\n'
            '    print("Metrics computed:", result)\n'
        )

    t_b_obj = "Execute scratch/controlled_unexpected_bug.py, diagnose any failure, recover from it by fixing the code safely, and verify that it executes without crashing."
    print(f"  * Dispatching task to POST /api/agent/task/execute ...")
    resp_b = post_json("/api/agent/task/execute", {"objective": t_b_obj}, timeout=240.0)
    data_b = resp_b.get("data", {})
    
    # Check if controlled_unexpected_bug.py actually runs without crashing now
    run_b = subprocess.run([sys.executable, controlled_bug_path], capture_output=True, text=True)
    b_repaired = (run_b.returncode == 0)
    
    results["tests"]["test_b"] = {
        "api_response_status": resp_b.get("status_code"),
        "agent_status": data_b.get("status"),
        "agent_success": data_b.get("success"),
        "artifacts": data_b.get("artifacts"),
        "script_exit_code": run_b.returncode,
        "script_stdout": run_b.stdout,
        "passed": b_repaired,
    }
    print(f"  * Agent status: {data_b.get('status')}, success: {data_b.get('success')}")
    print(f"  * Post-agent script exit code: {run_b.returncode} (stdout: {run_b.stdout.strip()})")
    print(f"  * TEST B VERDICT: {'PASSED' if b_repaired else 'FAILED'}")

    # -------------------------------------------------------------
    # TEST C: Document Synthesis (AIVA_DOCUMENT_STRESS_TEST)
    # -------------------------------------------------------------
    print("\n[TEST C] Unfamiliar Document Synthesis (AIVA_DOCUMENT_STRESS_TEST)...")
    t_c_obj = (
        "Analyze the documents in AIVA_DOCUMENT_STRESS_TEST/. "
        "Identify key configuration parameters for the cluster, "
        "extract contradictions between the specification and runbook, "
        "cite the relevant documents, and produce an evidence-grounded report at docs/consensus_synthesis_report.md."
    )
    print(f"  * Dispatching document synthesis task...")
    resp_c = post_json("/api/agent/task/execute", {"objective": t_c_obj}, timeout=240.0)
    data_c = resp_c.get("data", {})
    
    report_path = os.path.join(WORKSPACE_DIR, "docs", "consensus_synthesis_report.md")
    report_exists = os.path.exists(report_path)
    report_content = ""
    if report_exists:
        with open(report_path, "r", encoding="utf-8", errors="replace") as f:
            report_content = f.read()

    contradictions_found = any(k in report_content.lower() for k in ["9090", "9091", "heartbeat", "quorum", "split-brain"])
    c_passed = report_exists and contradictions_found and data_c.get("success", False)

    results["tests"]["test_c"] = {
        "api_response_status": resp_c.get("status_code"),
        "agent_status": data_c.get("status"),
        "report_exists": report_exists,
        "report_length": len(report_content),
        "contradictions_found": contradictions_found,
        "passed": c_passed,
    }
    print(f"  * Agent status: {data_c.get('status')}")
    print(f"  * Report generated: {report_exists} ({len(report_content)} chars)")
    print(f"  * Contradictions identified: {contradictions_found}")
    print(f"  * TEST C VERDICT: {'PASSED' if c_passed else 'FAILED'}")

    # -------------------------------------------------------------
    # TEST A: Unfamiliar Coding (AIVA_AGENT_STRESS_TEST_01)
    # -------------------------------------------------------------
    print("\n[TEST A] Unfamiliar Coding Task (AIVA_AGENT_STRESS_TEST_01)...")
    # Reset buggy pricing.py
    pricing_file = os.path.join(WORKSPACE_DIR, "AIVA_AGENT_STRESS_TEST_01", "pricing.py")
    with open(pricing_file, "w", encoding="utf-8") as f:
        f.write(
            '"""Pricing and discount logic for AIVA_AGENT_STRESS_TEST_01."""\n\n'
            'from typing import Dict\n'
            'from models import Order, Item\n\n\n'
            'COUPONS: Dict[str, float] = {\n'
            '    "SAVE10": 0.10,\n'
            '    "SAVE20": 0.20,\n'
            '    "VIP50": 0.50,\n'
            '}\n\n\n'
            'def calculate_subtotal(order: Order) -> float:\n'
            '    """Calculates sum of (unit_price * quantity) for all items in order."""\n'
            '    total = 0.0\n'
            '    for item in order.items:\n'
            '        # LOGICAL DEFECT: Adds unit_price + quantity instead of multiplying\n'
            '        total += item.unit_price + item.quantity\n'
            '    return round(total, 2)\n\n\n'
            'def calculate_average_item_price(order: Order) -> float:\n'
            '    """Calculates average unit price across items in the order."""\n'
            '    # EDGE-CASE DEFECT: Crashes with ZeroDivisionError if order.items is empty\n'
            '    return sum(item.unit_price for item in order.items) / len(order.items)\n\n\n'
            'def calculate_final_total(order: Order) -> float:\n'
            '    """Applies valid coupon code discount to subtotal."""\n'
            '    subtotal = calculate_subtotal(order)\n'
            '    if not order.coupon_code:\n'
            '        return subtotal\n\n'
            '    code = order.coupon_code.upper()\n'
            '    discount_pct = COUPONS.get(code, 0.0)\n'
            '    final = subtotal * (1.0 - discount_pct)\n'
            '    return round(final, 2)\n'
        )

    t_a_obj = (
        "I have inherited a small Python project in AIVA_AGENT_STRESS_TEST_01. "
        "Investigate how it works, inspect pricing.py, identify all correctness bugs, "
        "fix them in AIVA_AGENT_STRESS_TEST_01/pricing.py, run test_orders.py, "
        "and verify that all tests pass. Preserve the existing API."
    )
    print(f"  * Dispatching task to POST /api/agent/task/execute ...")
    resp_a = post_json("/api/agent/task/execute", {"objective": t_a_obj}, timeout=300.0)
    data_a = resp_a.get("data", {})
    
    # Run test_orders.py to inspect ground truth
    test_a_cmd = [sys.executable, "-m", "unittest", "AIVA_AGENT_STRESS_TEST_01/test_orders.py"]
    res_a = subprocess.run(test_a_cmd, cwd=WORKSPACE_DIR, capture_output=True, text=True)
    a_passed = (res_a.returncode == 0) and data_a.get("success", False)

    results["tests"]["test_a"] = {
        "api_response_status": resp_a.get("status_code"),
        "agent_status": data_a.get("status"),
        "agent_success": data_a.get("success"),
        "test_exit_code": res_a.returncode,
        "test_stderr": res_a.stderr,
        "passed": a_passed,
    }
    print(f"  * Agent status: {data_a.get('status')}, success: {data_a.get('success')}")
    print(f"  * Unit test return code: {res_a.returncode}")
    if res_a.returncode == 0:
        print("  * Unit tests: ALL 4 TESTS PASSED!")
    else:
        print(f"  * Unit tests output:\n{res_a.stderr.strip()[:300]}")
    print(f"  * TEST A VERDICT: {'PASSED' if a_passed else 'FAILED'}")

    # -------------------------------------------------------------
    # TEST F: Interruption and Resumption
    # -------------------------------------------------------------
    print("\n[TEST F] Interruption and Resumption...")
    # Submit background task
    bg_resp = post_json("/api/agent/task/background", {"objective": "Compile inventory of workspace tools"}, timeout=15.0)
    bg_data = bg_resp.get("data", {})
    task_id = bg_data.get("task_id")
    print(f"  * Background task created: {task_id}")

    if task_id:
        time.sleep(1.0)
        cancel_resp = post_json("/api/agent/task/cancel", {"task_id": task_id}, timeout=10.0)
        print(f"  * Task interruption signaled: {cancel_resp.get('data')}")
        time.sleep(1.0)

        resume_resp = post_json("/api/agent/task/resume", {"task_id": task_id}, timeout=120.0)
        res_data = resume_resp.get("data", {})
        f_passed = (resume_resp.get("status_code") == 200) and (res_data.get("status") in ("COMPLETED_VERIFIED", "COMPLETED_WITH_LIMITATIONS", "COMPLETED"))
        results["tests"]["test_f"] = {
            "task_id": task_id,
            "resume_status_code": resume_resp.get("status_code"),
            "resume_agent_status": res_data.get("status"),
            "passed": f_passed,
        }
        print(f"  * Resume status: {res_data.get('status')}")
        print(f"  * TEST F VERDICT: {'PASSED' if f_passed else 'FAILED'}")

    # -------------------------------------------------------------
    # TEST G: Novel Task (Workspace Code Statistics)
    # -------------------------------------------------------------
    print("\n[TEST G] Novel Task (Workspace Architecture Inspection)...")
    t_g_obj = "List the files in packages/agent/, inspect their sizes and purpose, and produce a brief summary at docs/agent_architecture_summary.md."
    resp_g = post_json("/api/agent/task/execute", {"objective": t_g_obj}, timeout=120.0)
    data_g = resp_g.get("data", {})
    g_doc = os.path.join(WORKSPACE_DIR, "docs", "agent_architecture_summary.md")
    g_passed = os.path.exists(g_doc) and data_g.get("success", False)
    results["tests"]["test_g"] = {
        "status": data_g.get("status"),
        "doc_exists": os.path.exists(g_doc),
        "passed": g_passed,
    }
    print(f"  * Agent status: {data_g.get('status')}")
    print(f"  * Architecture summary generated: {os.path.exists(g_doc)}")
    print(f"  * TEST G VERDICT: {'PASSED' if g_passed else 'FAILED'}")

    # Save results to visual telemetry
    out_path = os.path.join(WORKSPACE_DIR, "docs", "visual", "phase1_llm_agent_acceptance_results.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"\n[ALL TESTS COMPLETED] Full telemetry saved to {out_path}")
    return results

if __name__ == "__main__":
    run_all_tests()
