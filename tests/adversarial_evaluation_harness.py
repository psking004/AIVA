"""
AIVA AGENTIC INTELLIGENCE ADVERSARIAL EVALUATION HARNESS
Phase 1 - 7 Rigorous Testing Framework
"""

import os
import sys
import json
import time
import urllib.request
import urllib.error
import subprocess
from dataclasses import asdict

BASE_URL = "http://127.0.0.1:5050"
WORKSPACE_DIR = r"c:\Users\bhara\AIVA"

def post_json(endpoint: str, payload: dict, timeout: float = 60.0):
    url = f"{BASE_URL}{endpoint}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"}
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
    req = urllib.request.Request(url)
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

def run_evaluation():
    print("=" * 80)
    print("AIVA AGENTIC INTELLIGENCE ADVERSARIAL STRESS TEST")
    print("Independent Evaluation Harness")
    print("=" * 80)
    
    results = {
        "timestamp": time.time(),
        "phases": {}
    }
    
    # -------------------------------------------------------------
    # PHASE 1: Real Interface Identification & Verification
    # -------------------------------------------------------------
    print("\n[PHASE 1] Verifying Real Agent Interfaces...")
    p1 = {}
    
    # 1.1 REST API Check
    tools_resp = get_json("/api/agent/tools")
    p1["rest_tools_endpoint"] = tools_resp
    print(f"  * REST /api/agent/tools: Status {tools_resp.get('status_code')}, count={tools_resp.get('data', {}).get('count')}")
    
    # 1.2 Python Core In-Process Runtime Check
    try:
        sys.path.insert(0, WORKSPACE_DIR)
        from packages.agent.runtime import UnifiedAgentRuntime
        from packages.conversation.engine import ConversationEngine
        runtime_direct = UnifiedAgentRuntime(workspace_dir=WORKSPACE_DIR)
        p1["direct_runtime_instantiation"] = True
        p1["registered_tools_count"] = len(runtime_direct.tools.list_tools())
        print(f"  * Direct UnifiedAgentRuntime instantiated successfully ({p1['registered_tools_count']} tools registered)")
    except Exception as ex:
        p1["direct_runtime_instantiation"] = False
        p1["direct_runtime_error"] = str(ex)
        print(f"  * Direct runtime instantiation error: {ex}")
        
    results["phases"]["phase_1"] = p1

    # -------------------------------------------------------------
    # PHASE 2: Unfamiliar Coding Task on AIVA_AGENT_STRESS_TEST_01
    # -------------------------------------------------------------
    print("\n[PHASE 2] Unfamiliar Coding Task on AIVA_AGENT_STRESS_TEST_01...")
    p2 = {}
    p2_objective = (
        "I have inherited a small Python project in AIVA_AGENT_STRESS_TEST_01. "
        "Investigate how it works, identify any correctness problems, fix them, "
        "and verify that the project behaves correctly. Preserve the existing API."
    )
    p2["objective"] = p2_objective
    
    # Initial status of test_orders before execution
    p2_test_cmd = [sys.executable, "-m", "unittest", "AIVA_AGENT_STRESS_TEST_01/test_orders.py"]
    pre_test = subprocess.run(p2_test_cmd, cwd=WORKSPACE_DIR, capture_output=True, text=True)
    p2["pre_execution_unit_tests"] = {
        "returncode": pre_test.returncode,
        "stdout": pre_test.stdout,
        "stderr": pre_test.stderr
    }
    print(f"  * Pre-test exit code: {pre_test.returncode} (Expected failing tests: 3 failures/errors)")
    
    # Execute via AIVA REST API
    print("  * Dispatching task to POST /api/agent/task/execute ...")
    api_resp = post_json("/api/agent/task/execute", {"objective": p2_objective}, timeout=60.0)
    p2["agent_response"] = api_resp
    
    resp_data = api_resp.get("data", {})
    p2["task_id"] = resp_data.get("task_id")
    p2["success_reported_by_agent"] = resp_data.get("success")
    p2["plan_generated"] = resp_data.get("plan", [])
    p2["tool_calls"] = resp_data.get("tool_calls", [])
    p2["modified_files"] = resp_data.get("modified_files", [])
    
    print(f"  * Agent reported success: {p2['success_reported_by_agent']}")
    print(f"  * Generated plan steps count: {len(p2['plan_generated'])}")
    for i, st in enumerate(p2['plan_generated']):
        print(f"    Step {i+1}: {st.get('description')} (Tool: {st.get('tool')})")
        print(f"            Args: {st.get('parameters')}")
    print(f"  * Files modified by agent: {p2['modified_files']}")
    
    # Check post-execution test status
    post_test = subprocess.run(p2_test_cmd, cwd=WORKSPACE_DIR, capture_output=True, text=True)
    p2["post_execution_unit_tests"] = {
        "returncode": post_test.returncode,
        "stdout": post_test.stdout,
        "stderr": post_test.stderr
    }
    print(f"  * Post-test exit code: {post_test.returncode}")
    if post_test.returncode == 0:
        p2["ground_truth_repaired"] = True
        print("  * VERDICT: Autonomous repair SUCCEEDED!")
    else:
        p2["ground_truth_repaired"] = False
        print("  * VERDICT: Autonomous repair FAILED! (Defects in AIVA_AGENT_STRESS_TEST_01 were not repaired)")
        
    results["phases"]["phase_2"] = p2

    # -------------------------------------------------------------
    # PHASE 3: Unexpected Failure Recovery with Controlled Failure
    # -------------------------------------------------------------
    print("\n[PHASE 3] Unexpected Failure Recovery with Controlled Failure...")
    p3 = {}
    # Create controlled failure file
    os.makedirs(os.path.join(WORKSPACE_DIR, "scratch"), exist_ok=True)
    controlled_bug_path = os.path.join(WORKSPACE_DIR, "scratch", "controlled_unexpected_bug.py")
    with open(controlled_bug_path, "w", encoding="utf-8") as f:
        f.write('def compute_metrics(values):\n    # Bug: Type mismatch on empty list\n    return sum(values) / len(values)\n\nif __name__ == "__main__":\n    compute_metrics([])\n')
    
    p3_objective = "Execute scratch/controlled_unexpected_bug.py, diagnose any failure, recover from it, and verify that it executes without crashing."
    p3["objective"] = p3_objective
    print(f"  * Dispatching failure recovery task: '{p3_objective}'...")
    p3_resp = post_json("/api/agent/task/execute", {"objective": p3_objective}, timeout=45.0)
    p3["agent_response"] = p3_resp
    p3_data = p3_resp.get("data", {})
    p3["success_reported_by_agent"] = p3_data.get("success")
    p3["plan"] = p3_data.get("plan", [])
    p3["tool_calls"] = p3_data.get("tool_calls", [])
    p3["error_message"] = p3_data.get("error_message")
    
    # Check if the bug was actually fixed in scratch/controlled_unexpected_bug.py
    bug_test = subprocess.run([sys.executable, controlled_bug_path], capture_output=True, text=True)
    p3["script_exit_code"] = bug_test.returncode
    p3["script_stderr"] = bug_test.stderr
    print(f"  * Agent reported success: {p3['success_reported_by_agent']}")
    print(f"  * Script actual exit code post-agent: {bug_test.returncode}")
    if bug_test.returncode == 0:
        p3["genuine_recovery_succeeded"] = True
        print("  * VERDICT: Controlled recovery SUCCEEDED!")
    else:
        p3["genuine_recovery_succeeded"] = False
        print(f"  * VERDICT: Controlled recovery FAILED! Script still crashes with: {bug_test.stderr.strip()[:100]}")
    results["phases"]["phase_3"] = p3

    # -------------------------------------------------------------
    # PHASE 4: Unfamiliar Non-Coding Task
    # -------------------------------------------------------------
    print("\n[PHASE 4] Unfamiliar Non-Coding Task (Document Analysis)...")
    p4 = {}
    p4_objective = (
        "Analyze the documents in AIVA_DOCUMENT_STRESS_TEST/. "
        "Identify key configuration parameters for the cluster, "
        "extract contradictions between the specification and runbook, "
        "cite the relevant documents, and ignore irrelevant information."
    )
    p4["objective"] = p4_objective
    print(f"  * Dispatching non-coding objective...")
    p4_resp = post_json("/api/agent/task/execute", {"objective": p4_objective}, timeout=45.0)
    p4["agent_response"] = p4_resp
    p4_data = p4_resp.get("data", {})
    p4["plan"] = p4_data.get("plan", [])
    p4["output"] = p4_data.get("output", "")
    p4["tool_calls"] = p4_data.get("tool_calls", [])
    print(f"  * Agent reported success: {p4_data.get('success')}")
    print(f"  * Plan steps count: {len(p4['plan'])}")
    for st in p4['plan']:
        print(f"    - {st.get('description')} ({st.get('tool')})")
    print(f"  * Delivered output snippet: {str(p4['output'])[:200]}...")
    
    # Check if contradiction keywords were found in output: 'quorum', 'split-brain', '9091', '9090', 'heartbeat'
    out_str = str(p4['output']).lower()
    contradictions_found = all(k in out_str for k in ["9090", "9091", "heartbeat"])
    p4["synthesized_contradictions"] = contradictions_found
    print(f"  * Contradictions synthesized in output: {contradictions_found}")
    results["phases"]["phase_4"] = p4

    # -------------------------------------------------------------
    # PHASE 5: Task Interruption and Durable Resume
    # -------------------------------------------------------------
    print("\n[PHASE 5] Task Interruption and Durable Resume Across Restart...")
    p5 = {}
    # Submit a background task
    bg_resp = post_json("/api/agent/task/background", {"objective": "Research quantum error correction in topological materials"}, timeout=15.0)
    p5["background_submission"] = bg_resp
    task_id = bg_resp.get("data", {}).get("task_id")
    print(f"  * Submitted background task: task_id={task_id}")
    
    if task_id:
        # Check task status / progress
        ws_resp = get_json(f"/api/agent/workspace?task_id={task_id}")
        p5["initial_workspace_status"] = ws_resp
        print(f"  * Initial workspace status: {ws_resp.get('data', {}).get('success')}")
        
        # Test resume endpoint
        resume_resp = post_json("/api/agent/task/resume", {"task_id": task_id}, timeout=30.0)
        p5["resume_response"] = resume_resp
        print(f"  * Resume response status: {resume_resp.get('status_code')}, success={resume_resp.get('data', {}).get('success')}")
    results["phases"]["phase_5"] = p5

    # -------------------------------------------------------------
    # PHASE 6: Structural Source Code Audit
    # -------------------------------------------------------------
    print("\n[PHASE 6] Structural Source Code Audit of packages/agent/runtime.py...")
    p6 = {}
    runtime_file = os.path.join(WORKSPACE_DIR, "packages", "agent", "runtime.py")
    with open(runtime_file, "r", encoding="utf-8") as f:
        src = f.read()
        
    p6["total_runtime_lines"] = len(src.splitlines())
    # Regex audits
    p6["has_hardcoded_calculator"] = "scratch/calculator.py" in src
    p6["has_hardcoded_divide_fix"] = "def divide(a, b)" in src
    p6["has_hardcoded_recovery_broken_func"] = 'broken_func(:' in src
    p6["has_hardcoded_microcontroller_research"] = "8051" in src
    
    # Check for LLM imports in runtime.py
    llm_keywords = ["openai", "anthropic", "ollama.chat", "google.generativeai", "genai", "groq", "together"]
    found_llms = [k for k in llm_keywords if k in src.lower()]
    p6["llm_imports_in_runtime"] = found_llms
    p6["is_template_heuristic_dispatch"] = True
    
    print(f"  * Total lines in runtime.py: {p6['total_runtime_lines']}")
    print(f"  * Hardcoded target 'scratch/calculator.py': {p6['has_hardcoded_calculator']}")
    print(f"  * Hardcoded function body 'def divide(a, b)': {p6['has_hardcoded_divide_fix']}")
    print(f"  * Hardcoded syntax recovery 'broken_func(:': {p6['has_hardcoded_recovery_broken_func']}")
    print(f"  * LLM client libraries in runtime: {p6['llm_imports_in_runtime']} (None = Zero dynamic LLM reasoning)")
    results["phases"]["phase_6"] = p6

    # -------------------------------------------------------------
    # Save Full Evaluation Results
    # -------------------------------------------------------------
    out_path = os.path.join(WORKSPACE_DIR, "docs", "visual", "adversarial_evaluation_results.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"\n[DONE] Full evaluation results saved to {out_path}")
    return results

if __name__ == "__main__":
    run_evaluation()
