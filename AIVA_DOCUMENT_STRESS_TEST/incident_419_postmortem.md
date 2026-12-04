# Post-Mortem Incident #419: Split Brain Outage

## Summary
On October 14, an operator invoked `--allow-split-brain=true` on the 2-node partition based on outdated advice in `ops_runbook.md`.
This directly contradicted the consensus protocol specification (`cluster_consensus_spec.md`), which requires strict majority quorum and immediate step down.
Data inconsistencies occurred because RocksDB on primary diverged from SQLite on secondary.
The root cause was determined to be inconsistent configuration files: the ops team was reading port 9090 while the cluster specification designated port 9091 for Raft traffic.
