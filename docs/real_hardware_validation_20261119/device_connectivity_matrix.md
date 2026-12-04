# AIVA Phase 3 — Device Connectivity & Execution Matrix

| Source Node | Destination Node | Channel / Protocol | Physical Status | Latency / Ports |
|:---|:---|:---|:---|:---|
| `PC-B` | `PC-B` (Local) | IPC / Loopback TCP | ONLINE | 0.0ms (Port 5050 OPEN) |
| `PC-B` | `PC-A` (PSKING004) | Wi-Fi 802.11ac / SMB / WoL | AWAKE_SERVICE_UNAVAILABLE | 8.5ms (Port 139/445 OPEN, 5050 CLOSED) |
| `PC-B` | `Android` | Wi-Fi / USB Cable | DEVICE_CONNECTED | 11.2ms (Port 5555 OPEN, USB Serial Present) |
| `PC-A` | `PC-B` | LAN HTTP / SSE | ROUTE_CONFIGURED | Port 5050 Ready on PC-B |
| `Android` | `PC-B` | Fabric Discovery HTTP | ROUTE_CONFIGURED | Target `http://10.16.177.59:5050` |
