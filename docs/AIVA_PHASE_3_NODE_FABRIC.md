# AIVA Phase 3 — Distributed Node Fabric

## 1. Overview

The AIVA Distributed Node Fabric links heterogeneous physical and virtual compute environments:
- **PC-A**: Primary Windows 11 workstation running the central AIVA controller, desktop automation, and local reasoning models.
- **PC-B**: Secondary Windows 11 workstation dedicated to heavy compute workloads, Docker environments, and background coding agents.
- **Android Phone**: Mobile companion node running the AIVA mobile client, sensor telemetry, notifications, and edge models.
- **Cloud**: Optional remote compute burst capability.

## 2. Node Manager Architecture

`DistributedNodeManager` (`packages/swarm/nodes/node_manager.py`) maintains an in-memory, thread-safe registry of all active and registered cluster nodes.

### 2.1 Identity and Authentication
- Node identity does not rely solely on volatile IP addresses.
- Each node registers with a unique `node_id`, authenticated via Bearer / HMAC tokens.
- Re-registration with invalid or mismatched tokens is rejected with `PermissionError`.
- Heartbeat pings require token validation; forged or unauthenticated pings are dropped.

### 2.2 Evidence-Based Power States
Node states are strictly evidence-driven:
- `ONLINE`: Active TCP connection and responsive agent service port.
- `IDLE`: Online with zero running tasks.
- `BUSY`: Online with active task allocations.
- `SLEEPING`: System reported low-power sleep state.
- `HIBERNATING`: System hibernated to disk.
- `WAKING`: WoL magic packet transmitted; awaiting network handshake.
- `AWAKE_SERVICE_UNAVAILABLE`: Host responds to ping, but AIVA agent daemon is unreachable.
- `UNREACHABLE`: Host failed to respond within bounded polling timeout.
- `POWERED_OFF_UNCONFIRMED`: Unreachable without physical power sensor confirmation.
- `OFFLINE`: Administratively disabled.
- `UNKNOWN`: Insufficient evidence to determine state.

### 2.3 Stale Node Detection
A background heartbeat monitor (`check_stale_nodes()`) periodically scans registered nodes. If a node fails to report within the 30-second threshold, its connectivity state is marked `DISCONNECTED` and its power state is set to `UNREACHABLE`.

### 2.4 Intelligent Dynamic Routing
`route_task()` dynamically scores available online nodes based on:
1. Tool support match
2. Model availability
3. Available task capacity
4. Resource utilization penalties (CPU / RAM load)
5. User-specified node affinity
