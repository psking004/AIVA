# Mesh Network Technical Synthesis & Parameter Reconciliation Report

# Mesh Network Technical Synthesis & Parameter Reconciliation Report

## Executive Summary
This report provides an evidence-grounded analysis and reconciliation of technical parameters across the mesh network documentation set (`blind_challenges/challenge_d_docs/`). Discrepancies between legacy architectural specifications and current production firmware have historically caused configuration drift and operational outages (e.g., Tokyo Region incident). This document synthesizes the exact contradictions regarding MTU size, peer discovery mechanisms, keepalive intervals, and encryption ciphers, defining the definitive current standards versus outdated legacy parameters.

---

## Document Inventory & References
- **`network_mesh_spec.md`**: High-Throughput Network Mesh Architecture Specification (v2.1) [Outdated Baseline Specification]
- **`firmware_v24_changelog.md`**: Firmware Release Notes (Versions 2.2 through 2.4) [Current Production Authority]
- **`field_operations_guide.md`**: Field Operations Runbook: Mesh Network Deployment & Troubleshooting [Operational Guidelines]
- **`site_audit_tokyo.md`**: Datacenter Site Incident Audit: Tokyo Region (AP-NORTHEAST-1) [Post-Incident Audit]

---

## Detailed Parameter Analysis & Contradictions

### 1. Maximum Transmission Unit (MTU)
- **Specification v2.1 (`network_mesh_spec.md`)**: Specifies `1500 bytes` as the standard Ethernet frame MTU, requiring all endpoints to negotiate 1500 MTU without fragmentation.
- **Field Operations Guide (`field_operations_guide.md`)**: States that production VXLAN tunnels add an 80-byte encapsulation header, causing 1500-byte units to drop packets. Mandates interface MTU configuration to `1420 bytes`.
- **Firmware v2.4 Changelog (`firmware_v24_changelog.md`)**: Confirms enforcement of kernel-level MTU clamp to `1420 bytes` on all virtual network adapters.
- **Tokyo Incident Audit (`site_audit_tokyo.md`)**: Notes that nodes 04 and 05 running legacy MTU 1500 dropped 45% of customer traffic.
- **Reconciliation**: **Current**: `1420 bytes` (enforced by v2.4 kernel clamp and VXLAN overhead accounting). **Outdated**: `1500 bytes` (v2.1 spec).

### 2. Peer Discovery Mechanisms
- **Specification v2.1 (`network_mesh_spec.md`)**: Specifies Dynamic Multicast discovery over group `239.255.0.1` listening on UDP port `4500`.
- **Firmware v2.3 / v2.4 (`firmware_v24_changelog.md`)**: Permanently deprecated multicast group `239.255.0.1:4500` in v2.3 due to systematic ISP interconnect packet loss, replacing it with direct `Unicast Peering` listening on port `4501`.
- **Field Operations Guide (`field_operations_guide.md`)**: Warns that upstream cloud providers block UDP multicast (`239.255.0.1:4500`) and mandates static `Unicast Peering` on port `4501`.
- **Tokyo Incident Audit (`site_audit_tokyo.md`)**: Confirms legacy nodes listening for multicast on port 4500 contributed to packet drops and traffic failure.
- **Reconciliation**: **Current**: Static `Unicast Peering` on UDP port `4501`. **Outdated**: UDP Multicast group `239.255.0.1:4500` (v2.1 spec).

### 3. Keepalive Intervals & Failover Timing
- **Specification v2.1 (`network_mesh_spec.md`)**: Mandates node keepalives transmitted every `30 seconds`, marking a node DEAD after 3 missed beats (90 seconds total outage).
- **Field Operations Guide (`field_operations_guide.md`)**: Directs operators to set keepalive intervals to `10 seconds`, noting the 30-second default results in unacceptably slow failover detection.
- **Firmware v2.4 Changelog (`firmware_v24_changelog.md`)**: Adjusted default keepalive frequency from 30s down to `10 seconds`, lowering dead-node timeout to 30s.
- **Reconciliation**: **Current**: `10 seconds` keepalive interval with 30s dead-node timeout (v2.4). **Outdated**: `30 seconds` keepalive interval with 90s dead-node timeout (v2.1 spec).

### 4. Security & Encryption Ciphers
- **Specification v2.1 (`network_mesh_spec.md`)**: Requires traffic encryption using `AES-128-GCM` with rotating 24-hour session keys.
- **Firmware v2.4 Changelog (`firmware_v24_changelog.md`)**: Upgraded mandatory transport cipher from AES-128-GCM to `AES-256-GCM`.
- **Field Operations Guide (`field_operations_guide.md`)**: Enforces `AES-256-GCM` for production deployments.
- **Reconciliation**: **Current**: `AES-256-GCM` (v2.4). **Outdated**: `AES-128-GCM` (v2.1 spec).

---

## Summary Reconciliation Table

| Parameter | Outdated Standard (v2.1 Spec) | Current Production Standard (v2.4 / Field Guide) | Primary Reason for Change | Citing Files |
| :--- | :--- | :--- | :--- | :--- |
| **MTU Size** | 1500 bytes | **1420 bytes** | VXLAN encapsulation overhead (80 bytes); kernel clamp | `network_mesh_spec.md`, `field_operations_guide.md`, `firmware_v24_changelog.md`, `site_audit_tokyo.md` |
| **Peer Discovery** | Multicast (`239.255.0.1:4500`) | **Unicast Peering (Port `4501`)** | Upstream cloud provider multicast blocking & ISP packet loss | `network_mesh_spec.md`, `firmware_v24_changelog.md`, `field_operations_guide.md` |
| **Keepalive Interval** | 30 seconds (90s dead timeout) | **10 seconds** (30s dead timeout) | Reduce failover detection latency and outage duration | `network_mesh_spec.md`, `field_operations_guide.md`, `firmware_v24_changelog.md` |
| **Encryption Cipher** | AES-128-GCM | **AES-256-GCM** | Security posture upgrade in firmware v2.4 | `network_mesh_spec.md`, `firmware_v24_changelog.md`, `field_operations_guide.md` |

---

## Conclusion & Action Items
1. **Archive v2.1 Specification**: Clearly mark `network_mesh_spec.md` as deprecated or supersede it with an updated v2.4 specification document.
2. **Configuration Auditing**: Mandate automated configuration checks across all regional datacenters (similar to Tokyo) to ensure nodes are running firmware v2.4 parameters (MTU 1420, Unicast 4501, 10s keepalive, AES-256-GCM).
3. **Runbook Compliance**: Treat `field_operations_guide.md` and `firmware_v24_changelog.md` as the single sources of truth for active deployments.
