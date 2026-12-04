# PC-A Node Activation & Provisioning Architecture

**Milestone:** Recovery 07.1 — PC-A Node Activation & Dual-Node Validation  
**Date:** November 20, 2026  
**Auditor:** Antigravity System Forensics  
**Target Node:** PC-A (`psking004` / `10.16.177.194`)

---

## 1. Network Reachability & Forensic Transport Audit

Prior to provisioning, the physical transport layer to PC-A was audited:

```
Probed Host: 10.16.177.194 (psking004)
ICMP Ping:   7 ms - 18 ms (Active / Stable)
TCP 5985:    OPEN (WS-Management 3.0 Listener Active)
TCP 445:     OPEN (SMB / RPC Listener Active)
TCP 5052:    CLOSED (AIVA Node Agent Not Yet Running on Host)
TCP 11434:   CLOSED (Ollama Offline on PC-A)
TCP 22:      CLOSED (SSH Offline on PC-A)
```

---

## 2. Remote Provisioning Analysis

### A. WinRM Workgroup Trust Failure
Attempting remote execution via `Test-WSMan 10.16.177.194` succeeded at the WSMan protocol level (`ProductVendor: Microsoft Corporation`, `ProductVersion: OS: 0.0.0 SP: 0.0 Stack: 3.0`).

However, `Invoke-Command` fails with:
```
ServerNotTrusted, PSSessionStateBroken:
The WinRM client cannot process the request... If the client computer is not joined to a domain, 
then HTTPS transport must be used or the destination machine must be added to the TrustedHosts configuration setting.
```
In a standalone peer workgroup (non-domain Active Directory), Windows Remote Management explicitly refuses cleartext NTLM authentication unless `TrustedHosts` is elevated and configured with explicit credentials.

### B. Administrative SMB Share Access Denied
Attempting to map or access `\\10.16.177.194\c$` or query network shares via `net view \\10.16.177.194` returned:
```
System error 5 has occurred. Access is denied.
```
Windows 10/11 default LocalAccountTokenFilterPolicy disables remote administrative share access for local user accounts.

### C. Security Integrity Decision
Per the mandatory recovery guidelines:
- We **did NOT** disable Windows Firewall.
- We **did NOT** disable Windows security or authentication policies.
- We **did NOT** attempt brute-force credential injection.
- We **did NOT** attempt fragile remote hacks.

Instead, a production-grade **Ready-to-Run Standalone Node Agent Bundle** was prepared, tested, and hosted on the central cluster gateway.

---

## 3. Ready-to-Run Standalone Installation Bundle

A zero-dependency standalone agent bundle was packaged in `deploy/pc_a_agent/` and compressed to `deploy/pca-agent-bundle.zip`.

### Bundle Contents:
1. `standalone_pc_a_agent.py`: Self-contained Python script using standard library only (`http.server`, `subprocess`, `platform`, `hashlib`, `hmac`, `urllib`).
2. `start_agent.bat`: One-click double-click launcher for PC-A with workspace creation and cluster token resolution.
3. `stop_agent.bat`: Clean termination script for port 5052 processes.
4. `README_PC_A.txt`: Clear human-readable setup runbook.
5. `install_service.ps1`: Optional Windows Scheduled Task setup for boot persistence.

---

## 4. Live Gateway Distribution (One-Line Provisioning)

The central Task Gateway on PC-B (`http://10.16.177.59:5051`) is actively running and hosts direct LAN download endpoints:
- Script endpoint: `http://10.16.177.59:5051/download/standalone_pc_a_agent.py`
- Bundle endpoint: `http://10.16.177.59:5051/download/pca-agent-bundle.zip`

### The ONE Action Required on PC-A:
On the physical PC-A machine (`psking004`), open PowerShell or Command Prompt and run:

```powershell
curl.exe -O http://10.16.177.59:5051/download/standalone_pc_a_agent.py; python standalone_pc_a_agent.py
```

### What Happens Automatically Upon Running:
1. The agent binds to `0.0.0.0:5052`.
2. It auto-detects its LAN IP (`10.16.177.194`).
3. It registers its node identity and capabilities (`application_launch`, `system_info`, `file_operations`) with the PC-B Gateway (`http://10.16.177.59:5051`).
4. It starts a 15-second background heartbeat loop.
5. It begins listening for authenticated task requests.

---

## 5. Verification Commands from PC-B

Once the command is executed on PC-A:

```powershell
# 1. Verify PC-A health probe
curl http://10.16.177.194:5052/health

# 2. Check cluster status via CLI
python packages/swarm/nodes/cli.py status

# 3. Dispatch verified Notepad launch to PC-A
python packages/swarm/nodes/cli.py dispatch --target pc-a --capability application_launch --action launch_application --params '{"application": "notepad"}'
```
