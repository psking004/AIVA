# AIVA LLM-Assisted Task Decomposition Specification

## 1. Provider Router Architecture

In accordance with strict operational policies, AIVA limits model inference to three authorized providers:
1. **Local Ollama**: Running on PC-B (`http://127.0.0.1:11434`), model `llama3:latest` or `qwen3:4b`.
2. **OpenRouter**: Cloud inference (`https://openrouter.ai/api/v1/chat/completions`), model `qwen/qwen-2.5-72b-instruct`.
3. **Google Gemini**: Cloud inference (`https://generativelanguage.googleapis.com/v1beta`), model `gemini-flash-lite-latest`.

*Anthropic and DashScope are strictly prohibited.*

## 2. Plan JSON Contract Schema

```json
{
  "objective": "Build secure payment microservice",
  "subtasks": [
    {
      "subtask_id": "st_arch",
      "name": "Design Payment API",
      "objective": "Design idempotent payment contracts",
      "required_capability": "architecture_design",
      "action": "design_api",
      "parameters": {"protocol": "REST"},
      "dependencies": [],
      "priority": 3,
      "timeout_seconds": 25,
      "node_affinity": "AUTO",
      "resource_requirements": {},
      "expected_outputs": ["api_spec.yaml"],
      "risk_tier": "T0_READ_ONLY",
      "requires_approval": false
    }
  ]
}
```

## 3. Strict Validation & Kahn's Cycle Check

Every generated plan undergoes structural verification in `_validate_and_build_llm_plan`:
1. Valid JSON parse from text or Markdown fence (`extract_json_from_text`).
2. Unique, non-empty `subtask_id` for every subtask.
3. Existence check: every dependency must resolve to another `subtask_id` in the plan.
4. Self-dependency check: `dep != subtask_id`.
5. **Cycle Detection (Kahn's Algorithm)**:
   - Computes in-degrees for all subtasks.
   - Iteratively removes 0 in-degree nodes.
   - If visited count $\neq$ total subtasks, flags cyclic dependency and rejects plan.
6. **Security Scanning**:
   - Matches subtask actions and parameters against `PROTECTED_PATTERNS`.
   - Automatically gates plan behind operator approval (`PlanStatus.AWAITING_APPROVAL`) if protected signatures or `requires_approval: true` are present.

## 4. Bounded Retries & Deterministic Fallback

- The planner attempts LLM generation up to **2 retries**.
- If model providers timeout, fail, or return invalid schemas, the planner automatically falls back to `SwarmTaskPlanner.plan_objective()`.
- The execution pipeline is guaranteed never to crash or stall due to model provider unavailability.
