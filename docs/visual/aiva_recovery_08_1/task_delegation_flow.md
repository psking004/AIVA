# AIVA Task Delegation & Execution Flow

## 1. End-to-End Delegation Sequence

```mermaid
sequenceDiagram
    autonumber
    actor User as Operator / Intent
    participant Coord as SwarmCoordinator
    participant Planner as SwarmTaskPlanner
    participant Sched as SwarmDAGScheduler
    participant Delegator as AgentDelegator
    participant Reg as SwarmAgentRegistry
    participant Sec as SwarmSecurityManager
    participant Router as DistributedComputeRouter
    participant Node as Physical Node (PC-A / PC-B)
    participant Verifier as TaskVerifier

    User->>Coord: execute_objective("Build and test user auth service")
    Coord->>Planner: decompose_objective(...)
    Planner-->>Coord: SwarmExecutionPlan (DAG subtasks + dependencies)
    
    alt Protected Action Detected
        Coord-->>User: Status: AWAITING_APPROVAL
        User->>Coord: approve_plan(plan_id)
    end

    Coord->>Sched: execute_plan(plan)
    
    loop Topological Dependency Waves
        Sched->>Sched: Check Dependency Satisfaction & Resource Locks
        Sched->>Delegator: delegate_subtask(subtask)
        Delegator->>Reg: find_agents_for_capability(required_cap)
        Reg-->>Delegator: Candidate Agent
        Delegator->>Reg: acquire_workload(agent_id)
        Delegator->>Sec: mint_task_token(task_id, subtask_id, agent_id)
        Sec-->>Delegator: SwarmSecurityToken (HMAC-SHA256 Signed)
        
        alt Node Affinity == PC-A or PC-B
            Delegator->>Router: dispatch_remote_task(...)
            Router->>Node: POST /tasks/execute (Authenticated)
            Node-->>Router: ExecutionReceipt (PID, SHA256, Output)
            Router->>Verifier: verify_task_execution(node_id, action, evidence)
            Verifier-->>Router: VerificationVerdict (VERIFIED / REJECTED)
            Router-->>Delegator: Remote Execution Result
        else Local Worker Execution
            Delegator->>Delegator: Execute subtask locally via thread
        end
        
        Delegator->>Reg: release_workload(agent_id, success, duration)
        Delegator-->>Sched: SubtaskExecutionOutcome
        Sched->>Sched: Update States (COMPLETED / FAILED)
    end

    Sched-->>Coord: SwarmExecutionResult (Aggregated Outputs)
    Coord-->>User: Completed Execution Result
```

## 2. Ticket & Outcome Contract Schemas

### SubtaskTicket
```python
@dataclass
class SubtaskTicket:
    ticket_id: str
    parent_plan_id: str
    subtask_id: str
    assigned_agent_id: str
    capability: str
    action: str
    parameters: Dict[str, Any]
    assigned_node_id: str = "AUTO"
    issued_at: float
    timeout_seconds: int = 30
    attempts: int = 0
    max_retries: int = 2
```

### SubtaskExecutionOutcome
```python
@dataclass
class SubtaskExecutionOutcome:
    ticket_id: str
    subtask_id: str
    agent_id: str
    node_id: str
    success: bool
    output: Any
    evidence: Dict[str, Any]
    execution_time_seconds: float
    attempts: int
    error: Optional[str]
    verified: bool
```
