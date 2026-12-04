# Firmware Release Notes: Versions 2.2 through 2.4

## Version 2.4 (Current Production)
- **Overlay MTU Clamping**: Enforced kernel-level MTU clamp to `1420 bytes` on all virtual network adapters to prevent fragmentation across VXLAN.
- **Failover Timer**: Adjusted default keepalive frequency from 30s down to `10 seconds`. Dead-node timeout lowered to 30s.
- **Cipher Suite**: Upgraded mandatory transport cipher from AES-128-GCM to `AES-256-GCM`.

## Version 2.3 (Deprecated)
- **Multicast Deprecation**: Permanently disabled multicast group `239.255.0.1:4500` due to systematic packet loss across ISP interconnects. Replaced with direct `Unicast Peering` listening on port `4501`.

## Version 2.2
- Initial support for dynamic route metrics.
