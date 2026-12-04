# Datacenter Site Incident Audit: Tokyo Region (AP-NORTHEAST-1)

## Summary
During regional failover testing on 2026-10-15, nodes 04 and 05 dropped 45% of customer traffic.

## Findings
- Nodes 04 and 05 were still running legacy configuration with MTU set to 1500 and listening for multicast on port 4500.
- Nodes 01 through 03, running updated firmware v2.4 with MTU 1420 and unicast peering on port 4501, maintained 100% throughput.
- Root Cause: Configuration drift and reliance on outdated v2.1 specifications rather than current v2.4 firmware standards.
