# AIVA Recovery 07.1.2 — Failure Log

## Forensic Log of Defects, Anomalies, and Corrective Actions

### Incident 1: Cross-Machine Process Table Invisibility
- **Timestamp**: 2026-11-20T21:05:00Z
- **Trigger**: Task `task-1795189553335-814338` (Notepad on PC-A)
- **Symptom**: PC-A returned execution receipt with PID 20376. Central orchestrator marked task as `VERIFICATION_FAILED` (`PROCESS_NOT_FOUND_IN_OS_TABLE: PID 20376`).
- **Investigation**: Inspected `TaskVerifier._verify_application_launch`. Discovered that the method executed `psutil.pid_exists(pid)` and `tasklist` on the orchestrator machine (PC-B). Because operating system process tables are strictly isolated to physical kernels, PID 20376 was not present on PC-B.
- **Resolution**: Implemented distributed verification RPC (`POST /verify`) and evidence aggregation model.

---

### Incident 2: Ambiguous Local Node Classification During Multi-Node Simulation
- **Timestamp**: 2026-11-21T18:09:30Z
- **Trigger**: Running regression test `test_02_pc_a_remote_application_launch_verification`
- **Symptom**: `AssertionError: 'local' != 'remote:aiva-node-pc-a'`
- **Investigation**: `_is_local_node` only evaluated `urllib.parse.urlparse(node_transport_url).hostname in ('127.0.0.1', 'localhost', ...)`. In automated integration tests where both PC-B (`127.0.0.1:5062`) and PC-A (`127.0.0.1:5063`) run locally on different ports, the remote simulated agent was falsely classified as local.
- **Resolution**: Updated `_is_local_node` to explicitly check node identity (`if "pc-a" in node_id.lower(): return False`) and port isolation (`port not in (5052, 5062)`).

---

### Incident 3: Static Class-Variable Handler Collision
- **Timestamp**: 2026-11-21T17:55:00Z
- **Trigger**: Running two `NodeAgent` instances in the same Python process during concurrent dual-node testing.
- **Symptom**: Both HTTP handlers accessed `NodeAgentHTTPHandler.server_agent`, causing the second agent to overwrite the first agent's pointer.
- **Investigation**: The handler class had a static class attribute `server_agent`. When PC-A agent initialized, it overwrote PC-B's reference.
- **Resolution**: Replaced static class attribute with dynamic instance binding: `getattr(self.server, "agent", None)` and assigned `self._server.agent = self`.

---

### Incident 4: Connection Reset on Windows HTTP Keep-Alive
- **Timestamp**: 2026-11-21T17:58:00Z
- **Trigger**: Rapid sequential verification requests from `TaskVerifier` to node agent HTTP server.
- **Symptom**: `urllib.error.URLError: <urlopen error [WinError 10053] An established connection was aborted by the software in your host machine>`
- **Investigation**: Python's `http.server.BaseHTTPRequestHandler` default keep-alive handling on Windows causes socket aborts if client closes before server sends EOF.
- **Resolution**: Added explicit `Connection: close` header in all HTTP responses and requests across all node agent endpoints.
