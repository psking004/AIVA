# Distributed Consensus Protocol Specification v1.2

## Section 1: Quorum Requirements
The cluster requires a strict majority of (N/2) + 1 active nodes to elect a leader. 
Nodes respond to heartbeat pings every 150ms.
Leader lease duration is set to 500ms.
Network partitions with less than majority quorum MUST step down immediately to follower state.
Max replica count supported is 7 nodes.
Storage engine: RocksDB key-value backend with write-ahead logging (WAL) enabled.
Port configuration: Raft consensus RPC listens on port 9091. Client traffic uses port 8080.
