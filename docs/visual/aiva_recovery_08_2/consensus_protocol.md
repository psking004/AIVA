# AIVA Multi-Agent Consensus & Review Protocol

## 1. Principles of Technical Consensus

In mission-critical software engineering and distributed operating systems, **majority voting is not proof of correctness**. AIVA's consensus engine evaluates findings based on:
1. **Concrete Technical Evidence**: Every claim must reference verifiable evidence (`file_hash`, `ast_node`, `benchmark_metric`, `error_log`, `test_result`).
2. **Reviewer Independence**: An agent can NEVER review, confirm, or amend its own claim (`REVIEWER_INDEPENDENCE_VIOLATION`).
3. **Evidence-Weighted Resolution**: Claims are weighed by $\sum (\text{confidence\_weight}) \times \text{confidence}$.
4. **Documented Disagreements**: When two competent agents disagree, both viewpoints and counter-evidence are preserved in the consensus report.

```mermaid
flowchart TD
    Claim[Author Agent Formulates Claim + Evidence] --> CheckIndep{Reviewer != Author?}
    CheckIndep -- No --> Reject[Reject: REVIEWER_INDEPENDENCE_VIOLATION]
    CheckIndep -- Yes --> Review[Independent Reviewer Evaluates Evidence]
    Review --> Dispute{Disputed by Reviewer?}
    Dispute -- No --> Accept[Status: ACCEPTED_CONFIRMED]
    Dispute -- Yes --> Weight[Compare Evidence Weights:\nAuthor Weight vs Counter-Evidence Weight]
    Weight -- Author > Counter --> Contested[Status: CLAIM_SUBSTANTIATED_WITH_RESERVATIONS]
    Weight -- Counter >= Author --> DisputeUpheld[Status: DISPUTED_EVIDENCE_CONFLICT]
    Accept --> Verdict[Consensus Synthesis Report]
    Contested --> Verdict
    DisputeUpheld --> Verdict
```

## 2. Verdict Classifications

- **`UNANIMOUS`**: All registered claims confirmed with supporting evidence; zero disputes.
- **`CONSENSUS_REACHED`**: Substantial agreement achieved across independent reviewers.
- **`CONTESTED`**: Compelling technical claims substantiated by evidence, but dissenting interpretations documented.
- **`SPLIT`**: Direct contradictory evidence preventing safe convergence without human/operator intervention.
- **`EVIDENCE_INSUFFICIENT`**: Claims submitted without empirical evidence.
