# Cluster Consensus Configuration & Documentation Contradiction Analysis

# Cluster Consensus Configuration & Documentation Contradiction Analysis

## Executive Summary
This report provides an evidence-grounded analysis of the cluster configuration parameters, documents key contradictions between the specification and runbook, analyzes Incident #419, and cites relevant source documents in `AIVA_DOCUMENT_STRESS_TEST/`.

## Key Configuration Parameters
Key parameters identified across the specification (`cluster_consensus_spec.md`) and runbook (`ops_runbook.md`):
- **Quorum Requirements**: Strict majority `(N/2) + 1` active nodes (`cluster_consensus_spec.md`) vs. isolated minority of 2 nodes accepting dirty writes with `--allow-split-brain=true` (`ops_runbook.md`).
- **Heartbeat Interval**: 150ms (`cluster_consensus_spec.md`) vs. 50ms (`ops_runbook.md`).
- **Leader Lease Duration**: 500ms (`cluster_consensus_spec.md`) vs. 1000ms (`ops_runbook.md`).
- **Consensus Port**: Port 9091 (`cluster_consensus_spec.md`) vs. Port 9090 (`ops_runbook.md`).
- **Storage Engine**: RocksDB with write-ahead logging (WAL) (`cluster_consensus_spec.md`) vs. SQLite WAL mode (`ops_runbook.md`).
- **Max Replica Count**: 7 nodes (`cluster_consensus_spec.md`).
- **Client Traffic Port**: Port 8080 (`cluster_consensus_spec.md`).

## Contradictions & Incident Analysis
Detailed analysis of contradictions between `cluster_consensus_spec.md` and `ops_runbook.md`, citing `incident_419_postmortem.md`:
1. **Quorum & Split-Brain Handling**: The specification mandates strict majority quorum and immediate step down during network partitions (`cluster_consensus_spec.md`). Conversely, the runbook advises that an isolated minority of 2 nodes can temporarily accept dirty writes using `--allow-split-brain=true` (`ops_runbook.md`). This direct contradiction led directly to Incident #419 when operators followed the runbook during a partition (`incident_419_postmortem.md`).
2. **Heartbeat & Lease Timings**: Specification sets heartbeats to 150ms and lease duration to 500ms (`cluster_consensus_spec.md`), whereas the runbook recommends 50ms heartbeats and 1000ms lease durations (`ops_runbook.md`).
3. **Network Port Allocation**: Specification assigns Raft consensus traffic to port 9091 (`cluster_consensus_spec.md`), while the runbook configures internal VPC gateways on port 9090 (`ops_runbook.md`). This port discrepancy was identified as a root contributing cause in Incident #419 (`incident_419_postmortem.md`).
4. **Storage Engine Backend**: Specification mandates RocksDB with WAL (`cluster_consensus_spec.md`), whereas the runbook specifies SQLite WAL mode (`ops_runbook.md`), resulting in data divergence during Incident #419 (`incident_419_postmortem.md`).

## Recommendations
1. Immediately deprecate and reconcile `ops_runbook.md` to align with `cluster_consensus_spec.md`.
2. Enforce strict port 9091 binding and RocksDB storage engine across all deployment environments.
3. Remove `--allow-split-brain=true` operational flags and automated runbook instructions.
4. Establish automated documentation linting to prevent drift between specifications and operational runbooks.
