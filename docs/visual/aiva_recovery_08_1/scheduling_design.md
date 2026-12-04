# AIVA Swarm DAG Scheduling & Concurrency Design

## 1. Topological Scheduling Algorithm

The `SwarmDAGScheduler` executes multi-agent DAGs without busy-waiting or thread pool starvation.

```mermaid
flowchart TD
    Start([Execute Plan]) --> Loop{Any Pending Tasks?}
    Loop -- Yes --> CheckCanc{Token Cancelled\nor Timed Out?}
    CheckCanc -- Yes --> MarkCanc[Mark Pending as CANCELLED\nShutdown Pool]
    CheckCanc -- No --> Harvest[Harvest Completed Futures]
    Harvest --> UpdateState[Release Resource Locks\nUpdate Outcome\nSkip Downstream if Failed]
    UpdateState --> FindReady[Identify Ready Subtasks:\n1. All Dependencies COMPLETED\n2. No Resource Lock Conflicts\n3. Concurrency < Max Limit]
    FindReady --> Submit[Submit to ThreadPoolExecutor]
    Submit --> Sleep[Sleep 20ms]
    Sleep --> Loop
    Loop -- No --> Done([Return SwarmExecutionResult])
```

## 2. Key Scheduling Guarantees

### A. Bounded Concurrency
- Configurable worker thread pool (`ThreadPoolExecutor(max_workers=max_concurrency)`).
- Subtasks in the same topological stage execute concurrently up to the worker bound.
- Excess subtasks queue in memory without blocking or dropping tasks.

### B. Mutual Exclusion & Resource Contention
- Subtasks can declare `resource_locks: List[str]` (e.g. `desktop_ui`, `gpu_device_0`, `workspace_db`).
- The scheduler checks `active_locks` before dispatching. If two ready subtasks require the same resource lock, one is dispatched while the other waits until the lock is released upon completion.

### C. Failure Isolation & Selective Skipping
- If an upstream subtask fails terminally, the scheduler traverses its dependent child nodes recursively using `_skip_downstream()`.
- Dependent subtasks are marked `SKIPPED` with an explanatory reason (`"Upstream dependency 'X' failed"`).
- Independent parallel branches in the DAG continue execution unaffected, preserving partial results.

### D. Cooperative Cancellation & Timeout Management
- Every plan execution runs with a thread-safe `CancellationToken`.
- `token.cancel("reason")` signals immediate cooperative cancellation.
- Running futures complete gracefully while all queued and ready tasks transition to `CANCELLED`.
- Overall plan execution timeouts enforce hard deadlines without thread leaks.
