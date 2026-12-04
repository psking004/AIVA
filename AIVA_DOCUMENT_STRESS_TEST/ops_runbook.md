# Cluster Ops Runbook & Emergency Procedures

## Node Maintenance & Heartbeats
During routine failovers, ensure leader lease is configured to 1000ms to avoid flapping.
Heartbeat intervals should be tuned to 50ms for low latency on local VPC subnets.
Port assignment: Consensus traffic is routed through port 9090 on all internal VPC gateways.
If a partition occurs, an isolated minority of 2 nodes can temporarily accept dirty writes if flagged with `--allow-split-brain=true`.
Database engine: SQLite WAL mode for local node caching, syncing to S3 on checkpoint.
