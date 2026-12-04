# PC-A Compute Node Reality Audit: Forensic Status & Transport Failure

**Audit Date:** November 20, 2026  
**Target Node:** PC-A (`10.16.177.194` / `psking004`)  
**Operating System:** Windows  
**Verdict:** **BROKEN (TOTAL TRANSPORT & AUTHENTICATION FAILURE)**

---

## 1. Executive Summary

Previous reports asserted that PC-A functions as an active heavy-compute node handling LLM inference, background batch tasks, and remote desktop execution.

A physical network and transport audit reveals that:
1. **PC-A is physically powered on and connected to the local Wi-Fi subnet** (`10.16.177.194`, ping RTT ~6 ms).
2. **WinRM (port 5985) is listening, but execution completely fails** due to unconfigured Windows Remote Management trust (`ServerNotTrusted` / Kerberos failure in a non-domain workgroup).
3. **The SMB shared workspace (`\\10.16.177.194\AIVA_Workspace`) does not exist** (`Test-Path` returned `False`).
4. **Ollama is NOT running on PC-A** (TCP port 11434 is closed).
5. **No AIVA worker service is running on PC-A** (TCP port 5050 is closed).
6. **All commands dispatched to PC-A fail silently**: `kokoro-service.py` invokes `subprocess.Popen` with zero exit code or stderr checking, returning an audio confirmation ("Dispatched task to PC-A") while the underlying command crashes instantly.

---

## 2. Physical Network & Transport Audit

### A. ICMP Ping Test
```powershell
PS C:\Users\bhara\AIVA> Test-Connection -ComputerName 10.16.177.194 -Count 2
```
**Result:**
- Packet 1: RTT = 6 ms, Status = Success
- Packet 2: RTT = 7 ms, Status = Success
- **Finding:** Physical layer and IP routing between PC-B and PC-A are healthy.

---

### B. TCP Port Probing

| Port | Service | Probed Address | TCP Handshake Result | Operational Status |
| :--- | :--- | :--- | :--- | :--- |
| **5985** | WinRM (HTTP) | `10.16.177.194:5985` | **TcpTestSucceeded: True** | Listener Active; Authentication Failing |
| **445** | SMB / RPC | `10.16.177.194:445` | **TcpTestSucceeded: True** | Listener Active; Share Missing |
| **11434** | Ollama LLM | `10.16.177.194:11434` | **TcpTestSucceeded: False** | **SERVICE DOWN / NOT RUNNING** |
| **5050** | AIVA Remote Daemon | `10.16.177.194:5050` | **TcpTestSucceeded: False** | **SERVICE NOT INSTALLED / NOT RUNNING** |

---

### C. WinRM Execution Test (Direct Remote Shell)
```powershell
PS C:\Users\bhara\AIVA> powershell -Command "Invoke-Command -ComputerName 10.16.177.194 -ScriptBlock { hostname }"
```
**Execution Output:**
```
[10.16.177.194] Connecting to remote server 10.16.177.194 failed with the following error message : 
The WinRM client cannot process the request. If the authentication scheme is different from Kerberos, 
or if the client computer is not joined to a domain, then HTTPS transport must be used or the 
destination machine must be added to the TrustedHosts configuration setting. Use winrm.cmd to configure 
TrustedHosts. Note that computers in the TrustedHosts list might not be authenticated. The user name or 
password was not found in the credentials cache or was rejected by the server. 
For more information, see the about_Remote_Troubleshooting Help topic.
    + CategoryInfo          : OpenError: (10.16.177.194:String) [], PSRemotingTransportException
    + FullyQualifiedErrorId : ServerNotTrusted,PSSessionStateBroken
```
**Forensic Root Cause:**
PC-A and PC-B are in a standard Windows Workgroup (non-Active Directory domain). WinRM HTTP defaults to Kerberos authentication, which fails in workgroups unless:
1. `TrustedHosts` is explicitly configured on both machines (`Set-Item WSMan:\localhost\Client\TrustedHosts -Value '10.16.177.194'`), AND
2. Explicit credentials (`PSCredential`) are provided to `Invoke-Command`.
Neither of these requirements is configured in AIVA's current setup.

---

### D. Shared Workspace Test (SMB)
```powershell
PS C:\Users\bhara\AIVA> Test-Path "\\10.16.177.194\AIVA_Workspace"
```
**Result:** `False`
**Finding:** The shared folder `\\10.16.177.194\AIVA_Workspace` referenced in documentation does not exist or permissions are denied to the calling user.

---

## 3. Silent Failure Swallowing in `kokoro-service.py`

In `kokoro-service.py`, lines handling PC-A execution state:

```python
# Location: kokoro-service.py
elif target == "pc-a":
    winrm_cmd = f'powershell -Command "Invoke-Command -ComputerName {PCA_IP} -ScriptBlock {{ {cmd} }}"'
    logger.info(f"Executing on PC-A via WinRM: {winrm_cmd}")
    # Blind fire-and-forget subprocess
    subprocess.Popen(winrm_cmd, shell=True)
    return {
        "status": "SUCCESS",
        "node": "PC-A",
        "spokenResponse": f"Dispatched task to PC-A: {cmd}"
    }
```

### Forensic Flaw:
- `subprocess.Popen(..., shell=True)` spawns a background shell without awaiting output.
- It never inspects `returncode`, `stdout`, or `stderr`.
- The API immediately returns HTTP 200 with `"status": "SUCCESS"`.
- The Kokoro TTS engine speaks `"Dispatched task to PC-A..."` to the user.
- Meanwhile, PowerShell exits with code 1 and logs `ServerNotTrusted`.
- **Net Result:** The user believes PC-A is executing the task, while in physical reality zero compute or execution takes place.

---

## 4. Reality Classification

- **Network Reachability:** **FULLY OPERATIONAL (ICMP 6 ms)**
- **WinRM Transport:** **BROKEN (`ServerNotTrusted` / Auth Block)**
- **SMB Workspace:** **BROKEN (Non-existent share)**
- **Remote Ollama:** **BROKEN (Service offline)**
- **Remote AIVA Daemon:** **BROKEN (Service offline)**
- **Overall PC-A Node Status:** **BROKEN (0% Execution Capability)**
