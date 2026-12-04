# AIVA Phase 3 — Defect, Failure & Remediation Report

### Defect 1: Coarse Power State Misclassification
- **Symptom**: `WakeCoordinator.wake_node()` transitioned unreachable ports directly to `UNREACHABLE` even when the target host responded to ICMP pings and SMB probes.
- **Root Cause**: Polling only checked TCP port 5050 without secondary host reachability verification.
- **Remediation**: Added `probe_host_reachable()` using ICMP ping and common system ports (445, 139, 80). If host is awake but port 5050 closed, state transitions truthfully to `AWAKE_SERVICE_UNAVAILABLE`.

### Defect 2: Static Subnet Assumption in Node Topography
- **Symptom**: Nodes defaulted to hardcoded `10.84.73.x` addresses, failing on real active `10.16.177.x` Wi-Fi subnets.
- **Root Cause**: Initializer lacked dynamic network topology awareness.
- **Remediation**: Updated `DistributedNodeManager` to support active subnet discovery (`10.16.177.59`, `10.16.177.194`, `10.16.177.243`) with `refresh_physical_states()` probe.
