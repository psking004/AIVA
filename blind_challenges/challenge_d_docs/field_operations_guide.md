# Field Operations Runbook: Mesh Network Deployment & Troubleshooting

## Operational Guidelines
Field engineers must follow these deployment rules for customer edge appliances:

1. **MTU Configuration**: The baseline specification suggests 1500, but in production VXLAN tunnels add an 80-byte encapsulation header. Field units configured with 1500 will drop packets. Operators MUST configure interface MTU to `1420 bytes`.
2. **Discovery & Peering**: Upstream cloud providers block UDP multicast (`239.255.0.1:4500`). Field appliances must use static `Unicast Peering` on port `4501`. Do not enable multicast.
3. **Heartbeat Tuning**: Set keepalive intervals to `10 seconds`. The 30-second default in older specs results in unacceptably slow failover detection (up to 90s outage).
4. **Encryption Policy**: Production deployments must enforce `AES-256-GCM`.
