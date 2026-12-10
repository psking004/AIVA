#!/usr/bin/env python3
"""AIVA Distributed Cluster Runner (Recovery 07).

Spawns the PC-B Node Agent (Port 5052) and the Central Task Gateway (Port 5051)
in non-blocking background threads, registers PC-B with the cluster, and provides
an interactive status monitor.
"""

import logging
import os
import sys
import time

# Ensure repository root is on sys.path
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from packages.swarm.nodes import TaskGateway, NodeAgent, TaskOrchestrator, NodeSecurityManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ClusterRunner")


def main():
    workspace = r"C:\AIVA_Workspace" if os.name == "nt" else os.path.expanduser("~/AIVA_Workspace")
    token = os.environ.get("AIVA_CLUSTER_TOKEN")
    if not token:
        sys.exit("AIVA_CLUSTER_TOKEN must be set")

    logger.info("Initializing AIVA Recovery 07 Distributed Execution Core...")

    # Shared security manager
    security = NodeSecurityManager(cluster_token=token, workspace_dir=workspace)

    # 1. Start PC-B Node Agent on port 5052
    agent_b = NodeAgent(
        node_id="aiva-node-pc-b",
        name="PC-B",
        port=5052,
        host="0.0.0.0",
        cluster_token=token,
        workspace_dir=workspace,
    )
    agent_b.identity.transport_url = "http://127.0.0.1:5052"
    agent_b.start(blocking=False)
    logger.info("PC-B Node Agent running on port 5052.")

    # 2. Start Task Gateway on port 5051 with shared security
    orchestrator = TaskOrchestrator(security_manager=security)
    gateway = TaskGateway(port=5051, host="0.0.0.0", orchestrator=orchestrator)
    gateway.start(blocking=False)
    logger.info("Task Gateway & SSE Event Stream running on port 5051.")

    # 3. Register PC-B with Gateway
    gateway.orchestrator.registry.register_node(agent_b.identity)
    logger.info("PC-B Node Agent successfully registered with Task Gateway.")

    print("\n" + "=" * 60)
    print("  AIVA RECOVERY 07 DISTRIBUTED CLUSTER ACTIVE")
    print("=" * 60)
    print("  Gateway REST & SSE: http://127.0.0.1:5051")
    print("  PC-B Node Agent:    http://127.0.0.1:5052")
    print("  Permitted Workspace: " + workspace)
    print("=" * 60)
    print("  Press Ctrl+C to terminate cluster.\n")

    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        logger.info("Shutting down cluster services...")
        gateway.stop()
        agent_b.stop()
        logger.info("All cluster services stopped cleanly.")


if __name__ == "__main__":
    main()
