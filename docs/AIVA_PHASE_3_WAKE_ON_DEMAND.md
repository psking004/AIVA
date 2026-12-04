# AIVA Phase 3 — Wake-on-Demand Coordinator

## 1. Overview

The Wake-on-Demand system enables AIVA to programmatically wake sleeping nodes (such as PC-A or PC-B) across the local network prior to dispatching scheduled or autonomous compute workloads.

## 2. Magic Packet Generation

`WakeCoordinator` (`packages/swarm/nodes/wake_coordinator.py`) implements the RFC-standard Wake-on-LAN protocol:
- Structure: Synchronization stream of 6 bytes `0xFF`, followed by 16 repetitions of the target node's 48-bit MAC address (total 102 bytes).
- Transmission: UDP datagram sent to port 9 and port 7 across subnet broadcast (`255.255.255.255` or local subnet).

## 3. Evidence-Based Wake Workflow

1. **Identification**: Identify the target node required for the pending task.
2. **Authorization**: Verify the task is authorized and capability tokens permit waking remote hardware.
3. **Dispatch**: Transmit the UDP magic packet and record `NODE_WAKE_REQUESTED`.
4. **Transition to WAKING**: The node state transitions to `WAKING`.
5. **Bounded Polling**:
   - The coordinator probes the node's agent service port (e.g. TCP 5050) at 0.5s intervals.
   - Timeout is strictly bounded (e.g. 10.0 seconds).
6. **State Resolution**:
   - If TCP connection succeeds: transition to `ONLINE`.
   - If ping responds but TCP port is closed: transition to `AWAKE_SERVICE_UNAVAILABLE`.
   - If timeout expires: transition to `UNREACHABLE`.
7. **Failover Routing**: If a waking node fails to respond, tasks are automatically failed over to an alternative online node capable of running the subtask.

## 4. Truthfulness & Hardware Validation

When testing in environments where physical hardware is absent or not attached to the local switch, AIVA honestly reports the physical wake outcome as `UNVERIFIED_PHYSICAL` rather than fabricating synthetic network responses.
