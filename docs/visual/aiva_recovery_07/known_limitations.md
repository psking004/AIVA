# AIVA Recovery 07: Known Limitations & Residual Gaps

**Milestone:** Recovery 07 — Distributed Execution Core  
**Date:** November 20, 2026  
**Status:** Transparent Audit of Unfinished Architecture

---

## 1. Physical Node Limitations

### A. PC-A Manual Host Startup Prerequisite
- **Observed Reality:** While the standalone agent (`standalone_pc_a_agent.py`) is fully implemented, verified, and packaged, it requires a human user or administrator on PC-A (`psking004`) to run the Python script once (or install the scheduled task).
- **Reason:** Remote push via WinRM failed due to Windows Workgroup `ServerNotTrusted` security policies. The system does not attempt to bypass or weaken Windows security policies remotely.
- **Impact:** Until the agent is launched on PC-A, explicit requests targeting PC-A truthfully fail with `ROUTING_FAILED: Explicit target node 'pc-a' is not registered.`

---

## 2. Transport & Security Limitations

### A. Cleartext LAN HTTP Transport
- **Current State:** Communication between Gateway (port 5051) and Node Agents (port 5052) uses plain HTTP with `X-AIVA-Node-Token` authentication headers.
- **Residual Risk:** An attacker on the local Wi-Fi subnet with packet capture capabilities could observe task payloads and auth tokens.
- **Remediation Plan:** Transition to HTTPS with local pinned self-signed certificates or Mutual TLS (mTLS) during Stage 6 (System Hardening).

### B. Single-User Process Context
- **Current State:** Launched applications (`notepad.exe`, `calc.exe`) run within the active interactive desktop session of the user who starts the node agent.
- **Limitation:** If the node agent is run as a headless Windows Service (`NT AUTHORITY\SYSTEM`), launched GUI windows will not be visible on the user's desktop monitor (Session 0 isolation).

---

## 3. Client & Mobile Disconnects

### A. Android Client Point-to-Point Hardcoding
- **Current State:** `apps/mobile/app/index.tsx` still contains a hardcoded IP target pointing to `http://10.16.177.59:5050`.
- **Planned Work:** In Stage 2 (Unified Routing Gateway), the mobile app will be updated to point to the central Task Gateway (`5051`) with dynamic mDNS device discovery.

### B. Browser Automation Engine
- **Current State:** Browser automation remains the `urllib.request` + regex scraper identified during the reality audit. Recovery 07 focused strictly on the distributed node execution core.
- **Planned Work:** Upgrading to headless Playwright is scheduled for Stage 3 of the recovery roadmap.

---

## 4. Summary Status by Component

| Component | Implemented in R07 | Installed | Connected | Physically Verified |
| :--- | :--- | :--- | :--- | :--- |
| **Node Protocol & Task Contract** | YES | YES | YES | YES |
| **Task Gateway (Port 5051)** | YES | YES | YES | YES |
| **SSE Event Stream** | YES | YES | YES | YES |
| **PC-B Node Agent (Port 5052)** | YES | YES | YES | YES |
| **PC-B App Launch & Process Verifier** | YES | YES | YES | YES (PID 35804) |
| **PC-B Workspace File Verifier** | YES | YES | YES | YES |
| **PC-A Standalone Agent** | YES | Package Ready | Pending Startup | Pending Host Start |
| **Observability CLI (`cli.py`)** | YES | YES | YES | YES |
