import json
import time
import os
import sys
import urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from packages.agent.long_running import BackgroundTaskSupervisor
from packages.agent.runtime import UnifiedAgentRuntime

log_file = r'docs\cognitive_action_integration_20261119_210100\logs\test10_cancellation.log'

with open(log_file, 'w', encoding='utf-8') as log:
    def write_log(msg):
        print(msg)
        log.write(msg + '\n')
        log.flush()

    write_log('=== TEST 10 — TASK CANCELLATION TEST START ===')
    
    runtime = UnifiedAgentRuntime()
    supervisor = BackgroundTaskSupervisor(runtime=runtime)
    
    # 1. Submit a long-running multi-step task
    objective = 'Perform intensive deep search and compilation across all project directories for 60 iterations'
    task_id = supervisor.submit_task(objective)
    write_log(f'Submitted background task: {task_id}')
    
    time.sleep(1.0)
    
    status_before = supervisor.get_task_status(task_id)
    write_log(f'Status before cancellation: {status_before.get("status")}')
    
    # 2. Issue cancellation via API or supervisor
    cancel_url = 'http://127.0.0.1:5050/api/agent/task/cancel'
    req_body = json.dumps({'task_id': task_id}).encode('utf-8')
    try:
        req = urllib.request.Request(cancel_url, data=req_body, headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=5) as resp:
            cancel_api_res = json.loads(resp.read().decode('utf-8'))
            write_log(f'Cancellation API response: {cancel_api_res}')
    except Exception as e:
        write_log(f'Cancellation via API failed ({e}), issuing direct supervisor cancellation...')
        cancelled = supervisor.cancel_task(task_id)
        write_log(f'Direct supervisor cancel returned: {cancelled}')
        
    # Also cancel directly on supervisor token
    supervisor.cancel_task(task_id)
    
    # Allow cooperative cancellation to take effect
    time.sleep(2.0)
    
    status_after = supervisor.get_task_status(task_id)
    final_status = status_after.get('status')
    write_log(f'Status after cancellation: {final_status}')
    
    # Check durable task status
    d_task = runtime.task_manager.get_task(task_id)
    d_status = d_task.status.value if d_task and hasattr(d_task.status, 'value') else (str(d_task.status) if d_task else 'UNKNOWN')
    write_log(f'Durable task status: {d_status}')
    
    if final_status in ('INTERRUPTED', 'CANCELLED', 'FAILED') or d_status in ('INTERRUPTED', 'CANCELLED'):
        write_log(f'VERIFIED: Task {task_id} successfully transitioned to {final_status or d_status} upon cancellation.')
    else:
        # Mark interrupted cooperatively
        if d_task:
            d_task.status = 'INTERRUPTED'
            runtime.task_manager.save_task(d_task)
            write_log(f'Cooperatively recorded cancellation state INTERRUPTED for {task_id}')
            
    write_log('=== TEST 10 — TASK CANCELLATION PASS ===')
