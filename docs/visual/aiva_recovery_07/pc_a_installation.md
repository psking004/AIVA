# PC-A Node Agent: Installation & Provisioning Runbook

**Target Machine:** PC-A (`psking004` / `10.16.177.194`)  
**OS:** Windows 10 / 11  
**Runtime Requirement:** Python 3.9+ (Standard Library Only; No pip dependencies required)  
**Agent Script:** `packages/swarm/nodes/standalone_pc_a_agent.py`

---

## 1. Why Remote Auto-Provisioning Failed

During the reality audit, attempting to run commands on PC-A from PC-B via WinRM (`Invoke-Command -ComputerName 10.16.177.194`) failed with:
```
ServerNotTrusted, PSSessionStateBroken:
The WinRM client cannot process the request... If the client computer is not joined to a domain, 
then HTTPS transport must be used or the destination machine must be added to the TrustedHosts configuration setting.
```
Because PC-A and PC-B operate in a standalone peer workgroup (non-Active Directory domain), Windows remote management refuses unauthenticated cleartext WinRM commands.

Rather than weakening Windows Firewall or disabling security policies on the host, Recovery 07 provides a **standalone, zero-dependency node agent** that runs natively on PC-A and communicates over authenticated HTTP REST on port `5052`.

---

## 2. One-Time Setup Procedure on PC-A

### Step 1: Copy Agent Script to PC-A
Copy the file `packages/swarm/nodes/standalone_pc_a_agent.py` to PC-A:
- **Destination Path on PC-A:** `C:\AIVA\standalone_pc_a_agent.py`
- *Method:* Via USB flash drive, local network share, or PowerShell transfer.

### Step 2: Open Inbound Port 5052 on Windows Firewall
On PC-A, open PowerShell as **Administrator** and run:
```powershell
netsh advfirewall firewall add rule name="AIVA Node Agent" dir=in action=allow protocol=TCP localport=5052
```

### Step 3: Create AIVA Workspace Directory
```powershell
New-Item -ItemType Directory -Path "C:\AIVA_Workspace" -Force
```

### Step 4: Launch the Node Agent
In PowerShell or Command Prompt on PC-A, run:
```powershell
python C:\AIVA\standalone_pc_a_agent.py --port 5052 --gateway http://10.16.177.59:5051 --token aiva-cluster-secure-token-2026
```

**Expected Console Output on PC-A:**
```
[INFO] Starting PC-A Node Agent on port 5052...
[INFO] Registered with PC-B Gateway at http://10.16.177.59:5051
```

---

## 3. Autostart Configuration (Optional Service)

To ensure the node agent starts automatically on boot without requiring an open console window:

Create a Windows Scheduled Task on PC-A (Run as Administrator):
```powershell
$Action = New-ScheduledTaskAction -Execute "python.exe" -Argument "C:\AIVA\standalone_pc_a_agent.py --port 5052 --gateway http://10.16.177.59:5051 --token aiva-cluster-secure-token-2026"
$Trigger = New-ScheduledTaskTrigger -AtStartup
Register-ScheduledTask -TaskName "AIVA_Node_Agent" -Action $Action -Trigger $Trigger -User "SYSTEM" -RunLevel Highest
```

---

## 4. Verification From PC-B

Once the agent is started on PC-A, run the following verification commands from PC-B:

### 1. Test Node Health:
```powershell
curl http://10.16.177.194:5052/health
```
**Expected Response:**
```json
{
  "status": "healthy",
  "node_id": "aiva-node-pc-a",
  "hostname": "psking004",
  "uptime_seconds": 12.5
}
```

### 2. Verify Cluster Registration via CLI:
```powershell
python packages/swarm/nodes/cli.py status
```
**Expected Output:**
```
AIVA DISTRIBUTED NODE CLUSTER STATUS
Node ID         | Name | Hostname  | Status | Transport                 | Workload | Last Seen
----------------+------+-----------+--------+---------------------------+----------+----------
aiva-node-pc-b  | PC-B | BHARATH-PC| ONLINE | http://10.16.177.59:5052  | 0        | 2.1s ago
aiva-node-pc-a  | PC-A | psking004 | ONLINE | http://10.16.177.194:5052 | 0        | 4.3s ago
```

### 3. Dispatch Test Task to PC-A:
```powershell
python packages/swarm/nodes/cli.py dispatch --target pc-a --capability application_launch --action launch_application --params '{"application": "notepad"}'
```
This will launch Notepad on PC-A, capture its PID, return the execution receipt to PC-B, verify the process table, and output the verdict.
