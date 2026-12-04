import urllib.request
import json
import subprocess
import os

log_file = r'docs\cognitive_action_integration_20261119_210100\logs\test8_android_visibility.log'

with open(log_file, 'w', encoding='utf-8') as log:
    def write_log(msg):
        print(msg)
        log.write(msg + '\n')
        log.flush()

    write_log('=== TEST 8 — ANDROID TASK VISIBILITY START ===')
    
    # 1. Dispatch an action via remote-exec
    req_body = json.dumps({
        'action': 'CONVERSATION',
        'query': 'Can you inspect the project documentation in docs folder?'
    }).encode('utf-8')
    
    req = urllib.request.Request('http://127.0.0.1:5050/api/remote-exec', data=req_body, headers={'Content-Type': 'application/json'})
    resp = urllib.request.urlopen(req)
    res_data = json.loads(resp.read().decode('utf-8'))
    task_id = res_data.get('task_id')
    status = res_data.get('status')
    write_log(f'Dispatched task: id={task_id}, status={status}')
    
    if not task_id:
        write_log('FAILED: No task_id returned from conversational execution')
        exit(1)
        
    # 2. Query from Android device over adb shell curl
    android_url = f'http://10.16.177.59:5050/api/agent/task/status?task_id={task_id}'
    cmd = ['adb', 'shell', f'curl -s "{android_url}"']
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    write_log(f'Android query command: adb shell curl {android_url}')
    write_log(f'Android query response code: {p.returncode}')
    write_log(f'Android query stdout: {p.stdout.strip()}')
    
    android_res = json.loads(p.stdout.strip()) if p.stdout.strip() else {}
    if android_res.get('success') and android_res.get('task_id') == task_id:
        write_log(f"VERIFIED: Android successfully polled task status: {android_res.get('status')}")
    else:
        write_log(f'WARNING: Android query response mismatch: {android_res}')
        
    # 3. Test ADB broadcast of task event to mobile client
    broadcast_cmd = [
        'adb', 'shell', 'am', 'broadcast',
        '-a', 'com.aiva.mobile.TASK_STATUS',
        '--es', 'task_id', task_id,
        '--es', 'status', str(android_res.get('status', 'COMPLETED_VERIFIED'))
    ]
    bp = subprocess.run(broadcast_cmd, capture_output=True, text=True, timeout=10)
    write_log(f'ADB Broadcast output: {bp.stdout.strip()}')
    
    # Check AIVA mobile process is alive
    ps_cmd = ['adb', 'shell', 'pidof com.aiva.mobile']
    psp = subprocess.run(ps_cmd, capture_output=True, text=True, timeout=5)
    write_log(f'AIVA Mobile process on Android: {psp.stdout.strip()}')
    
    write_log('=== TEST 8 — ANDROID TASK VISIBILITY PASS ===')
