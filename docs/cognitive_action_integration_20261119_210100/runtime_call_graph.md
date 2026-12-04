# AIVA Runtime Call Graph & Cognitive-to-Action Architecture

## 1. High-Level Cognitive-to-Action Pipeline

The diagram below illustrates the exact path an utterance takes through AIVA: from audio input, through intent routing, autonomous ReAct iteration, execution security gating, physical observation, and final speech synthesis.

```mermaid
flowchart TD
    User([User Voice or Text Directive]) --> Audio[Whisper STT / Remote-Exec API]
    Audio --> Intent[IntentClassifier: classify]
    
    Intent -->|Casual Conversation| Casual[ConversationEngine: _generate_casual_chat]
    Intent -->|Factual / Brainstorm| Brainstorm[ConversationEngine: _generate_factual_or_brainstorm]
    Intent -->|Polite Directive / Tool Command / Complex Task| ActionRouter[ConversationEngine: process_utterance]
    
    ActionRouter --> Runtime[UnifiedAgentRuntime: run_objective]
    Runtime --> Memory[ContextAssembler: Phase 4 Profile & Project Memory]
    Memory --> LLM[MultiModelRouter: local-first ReAct reasoning]
    
    LLM --> ToolDecide{Model Decision: Tool Call or Complete?}
    ToolDecide -->|Tool Call| SecGate[SecurityPolicy: classify_action & Gating]
    
    SecGate -->|T0/T1 Permitted| Registry[UnifiedToolRegistry: execute]
    SecGate -->|T2 Consequential| Approval[Approval Token Verification]
    Approval -->|Granted| Registry
    Approval -->|Denied| Interrupted[Task State: REQUIRES_APPROVAL]
    SecGate -->|T3 Restricted| Blocked[Security Restriction Blocked]
    
    Registry --> Obs[Observation Capture & DurableTaskManager Checkpoint]
    Obs --> LLM
    
    ToolDecide -->|Complete| Verifier[TruthfulnessEngine & Verification Gate]
    Verifier --> OutcomeCheck{Physical Outcome Validated?}
    OutcomeCheck -->|Yes| CompVer[Status: COMPLETED_VERIFIED]
    OutcomeCheck -->|No / False Claim| FailedState[Status: FAILED]
    
    CompVer --> Kokoro[Kokoro TTS: af_bella synthesis]
    FailedState --> Kokoro
    Casual --> Kokoro
    Brainstorm --> Kokoro
    
    Kokoro --> UserOut([User Hears Audio & Observes Physical Result])
```

---

## 2. Intent Routing & Disambiguation Logic

```mermaid
flowchart LR
    InText[Raw User Utterance] --> StripPolite[Strip Polite Prefixes: 'can you', 'please']
    StripPolite --> PatternMatch{Regex Matcher}
    PatternMatch -->|'open|launch|close'| IntentTool[TOOL_COMMAND]
    PatternMatch -->|'check|inspect|verify|show me'| IntentTool
    PatternMatch -->|'run|execute|test|build'| IntentTool
    PatternMatch -->|'create|write|make|generate'| IntentTool
    PatternMatch -->|'read|cat|view|edit'| IntentTool
    PatternMatch -->|'cancel|abort|stop task'| IntentCancel[TASK_CANCEL]
    PatternMatch -->|'what is|why|tell me about'| IntentFactual[FACTUAL_QUESTION]
    PatternMatch -->|'hello|hey|how are you'| IntentCasual[CASUAL_CONVERSATION]
    PatternMatch -->|Multi-step Workflow| IntentComplex[COMPLEX_TASK]
```

---

## 3. Distributed Cross-Node Execution Fabric

```mermaid
flowchart TD
    Android["Android Phone (10.16.177.243)"]
    PCB["PC-B Workstation Host (10.16.177.59:5050)"]
    PCA["PC-A Compute Node (WinRM 5985)"]
    
    Android -->|"Fabric Discovery (Probe /health)"| PCB
    Android -->|"Remote-Exec POST /api/remote-exec"| PCB
    Android -->|"Task Status Polling GET /api/agent/task/status"| PCB
    PCB -->|"ADB Event Broadcast com.aiva.mobile"| Android
    
    PCB -->|"Wake-on-LAN UDP Packet"| PCA
    PCB -->|"WinRM HTTPS Command Execution"| PCA
    PCB -->|"Local Desktop Automation (PyGetWindow/psutil)"| HostDesktop["PC-B Desktop / Windows 11 GUI"]
    PCB -->|"Local Filesystem Workspace Mutation"| HostFS["c:/Users/bhara/AIVA"]
```
