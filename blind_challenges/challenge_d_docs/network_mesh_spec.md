# High-Throughput Network Mesh Architecture Specification (v2.1)

## Overview
This specification defines the baseline architecture for multi-region node-to-node mesh communication across private links.

## Core Parameters
- **Maximum Transmission Unit (MTU)**: 1500 bytes (standard Ethernet frame). All endpoints must negotiate 1500 MTU without fragmentation.
- **Discovery Mechanism**: Dynamic Multicast discovery over group `239.255.0.1` listening on UDP port `4500`.
- **Heartbeat & Keepalive**: Node keepalives must be transmitted every `30 seconds`. A node is marked DEAD after 3 missed beats (90s).
- **Security & Encryption**: Traffic must be encrypted using `AES-128-GCM` with rotating 24-hour session keys.
- **Max Hop Count**: 5 internal hops before packet drop.
