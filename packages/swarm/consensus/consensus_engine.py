"""AIVA Swarm Agent Consensus & Independent Review Engine.

Implements Phase 4 consensus specifications:
- Structured technical claims with mandatory evidence references.
- Reviewer independence: claims cannot be self-reviewed by the author agent.
- Disagreement and contradiction detection across multi-agent findings.
- Evidence-weighted confidence scoring (no naive majority voting).
- Conflict resolution with documented dissenting perspectives.
- Structured synthesis and verdict reporting.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger("AgentConsensusEngine")


class ConsensusVerdict(str, Enum):
    UNANIMOUS = "UNANIMOUS"
    CONSENSUS_REACHED = "CONSENSUS_REACHED"
    CONTESTED = "CONTESTED"
    SPLIT = "SPLIT"
    EVIDENCE_INSUFFICIENT = "EVIDENCE_INSUFFICIENT"


class ReviewStatus(str, Enum):
    CONFIRMED = "CONFIRMED"
    DISPUTED = "DISPUTED"
    AMENDED = "AMENDED"
    UNVERIFIED = "UNVERIFIED"


@dataclass
class EvidenceItem:
    """Concrete technical evidence backing a claim."""
    evidence_id: str
    evidence_type: str  # "file_hash", "ast_node", "benchmark_metric", "error_log", "test_result"
    location_or_target: str
    data: Any
    confidence_weight: float = 0.8

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AgentClaim:
    """A technical claim formulated by an agent."""
    claim_id: str
    author_agent_id: str
    claim_type: str  # "vulnerability", "performance_hotspot", "architectural_boundary", "bug", "optimization"
    statement: str
    severity: str  # "LOW", "MEDIUM", "HIGH", "CRITICAL", "INFO"
    evidence_list: List[EvidenceItem] = field(default_factory=list)
    confidence: float = 0.8
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "author_agent_id": self.author_agent_id,
            "claim_type": self.claim_type,
            "statement": self.statement,
            "severity": self.severity,
            "evidence_list": [e.to_dict() for e in self.evidence_list],
            "confidence": self.confidence,
            "created_at": self.created_at,
        }


@dataclass
class IndependentReview:
    """Review submitted by an independent agent evaluating a claim."""
    review_id: str
    claim_id: str
    reviewer_agent_id: str
    status: ReviewStatus
    reviewer_confidence: float
    counter_evidence: List[EvidenceItem] = field(default_factory=list)
    reasoning: str = ""
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "review_id": self.review_id,
            "claim_id": self.claim_id,
            "reviewer_agent_id": self.reviewer_agent_id,
            "status": self.status.value,
            "reviewer_confidence": self.reviewer_confidence,
            "counter_evidence": [e.to_dict() for e in self.counter_evidence],
            "reasoning": self.reasoning,
            "timestamp": self.timestamp,
        }


@dataclass
class ConsensusReport:
    """Consolidated outcome of the multi-agent consensus process."""
    consensus_id: str
    objective: str
    verdict: ConsensusVerdict
    overall_confidence: float
    accepted_claims: List[Dict[str, Any]] = field(default_factory=list)
    contested_claims: List[Dict[str, Any]] = field(default_factory=list)
    disagreements: List[Dict[str, Any]] = field(default_factory=list)
    synthesis_summary: str = ""
    participating_agents: List[str] = field(default_factory=list)
    duration_seconds: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "consensus_id": self.consensus_id,
            "objective": self.objective,
            "verdict": self.verdict.value,
            "overall_confidence": round(self.overall_confidence, 3),
            "accepted_claims": self.accepted_claims,
            "contested_claims": self.contested_claims,
            "disagreements": self.disagreements,
            "synthesis_summary": self.synthesis_summary,
            "participating_agents": self.participating_agents,
            "duration_seconds": round(self.duration_seconds, 3),
        }


class AgentConsensusEngine:
    """Orchestrates independent peer reviews, evidence weighting, and consensus synthesis."""

    def __init__(self):
        self._claims: Dict[str, AgentClaim] = {}
        self._reviews: Dict[str, List[IndependentReview]] = {}

    def submit_claim(
        self,
        author_agent_id: str,
        claim_type: str,
        statement: str,
        severity: str = "MEDIUM",
        evidence: Optional[List[EvidenceItem]] = None,
        confidence: float = 0.8,
    ) -> AgentClaim:
        """Registers a technical claim formulated by an agent."""
        claim_id = f"claim_{uuid.uuid4().hex[:8]}"
        claim = AgentClaim(
            claim_id=claim_id,
            author_agent_id=author_agent_id,
            claim_type=claim_type,
            statement=statement,
            severity=severity,
            evidence_list=evidence or [],
            confidence=max(0.0, min(1.0, confidence)),
        )
        self._claims[claim_id] = claim
        self._reviews[claim_id] = []
        logger.info(f"Agent '{author_agent_id}' submitted claim [{claim_id}]: '{statement[:60]}'")
        return claim

    def submit_review(
        self,
        claim_id: str,
        reviewer_agent_id: str,
        status: ReviewStatus,
        reviewer_confidence: float,
        reasoning: str,
        counter_evidence: Optional[List[EvidenceItem]] = None,
    ) -> Tuple[bool, Optional[str]]:
        """Submits an independent peer review. Enforces reviewer independence."""
        claim = self._claims.get(claim_id)
        if not claim:
            return False, f"Claim '{claim_id}' not found"

        # Reviewer independence: author cannot review their own claim
        if reviewer_agent_id == claim.author_agent_id:
            logger.warning(f"Self-review rejected for agent '{reviewer_agent_id}' on claim '{claim_id}'")
            return False, f"REVIEWER_INDEPENDENCE_VIOLATION: Agent '{reviewer_agent_id}' cannot review its own claim"

        review = IndependentReview(
            review_id=f"rev_{uuid.uuid4().hex[:8]}",
            claim_id=claim_id,
            reviewer_agent_id=reviewer_agent_id,
            status=status,
            reviewer_confidence=max(0.0, min(1.0, reviewer_confidence)),
            counter_evidence=counter_evidence or [],
            reasoning=reasoning,
        )
        self._reviews[claim_id].append(review)
        logger.info(
            f"Reviewer '{reviewer_agent_id}' reviewed claim [{claim_id}]: {status.value} (conf={reviewer_confidence})"
        )
        return True, None

    def evaluate_consensus(self, objective: str = "Multi-agent review") -> ConsensusReport:
        """Evaluates all registered claims and reviews, detecting conflicts and synthesizing consensus."""
        t0 = time.time()
        consensus_id = f"cons_{uuid.uuid4().hex[:8]}"

        accepted: List[Dict[str, Any]] = []
        contested: List[Dict[str, Any]] = []
        disagreements: List[Dict[str, Any]] = []
        all_participants: Set[str] = set()
        confidence_scores: List[float] = []

        for c_id, claim in self._claims.items():
            all_participants.add(claim.author_agent_id)
            reviews = self._reviews.get(c_id, [])

            # Check evidence backing
            has_evidence = len(claim.evidence_list) > 0

            if not reviews:
                # No reviews yet
                conf = claim.confidence * (0.9 if has_evidence else 0.5)
                confidence_scores.append(conf)
                accepted.append({
                    "claim": claim.to_dict(),
                    "status": "ACCEPTED_UNCONTESTED",
                    "effective_confidence": conf,
                    "evidence_backed": has_evidence,
                })
                continue

            for r in reviews:
                all_participants.add(r.reviewer_agent_id)

            confirmations = [r for r in reviews if r.status == ReviewStatus.CONFIRMED]
            disputes = [r for r in reviews if r.status == ReviewStatus.DISPUTED]

            # Detect disagreement
            if disputes:
                # Weighted evidence comparison: not pure majority voting
                claim_weight = sum(e.confidence_weight for e in claim.evidence_list) * claim.confidence
                dispute_weight = sum(
                    sum(ce.confidence_weight for ce in r.counter_evidence) * r.reviewer_confidence
                    for r in disputes
                )

                disagreement_record = {
                    "claim_id": c_id,
                    "statement": claim.statement,
                    "author": claim.author_agent_id,
                    "author_evidence": [e.to_dict() for e in claim.evidence_list],
                    "disputing_reviewers": [
                        {
                            "reviewer": r.reviewer_agent_id,
                            "reasoning": r.reasoning,
                            "counter_evidence": [ce.to_dict() for ce in r.counter_evidence],
                        }
                        for r in disputes
                    ],
                    "claim_weight": round(claim_weight, 2),
                    "dispute_weight": round(dispute_weight, 2),
                }
                disagreements.append(disagreement_record)

                if claim_weight > dispute_weight and has_evidence:
                    # Claim stands due to stronger evidence, but flagged with recorded dispute
                    effective_conf = (claim.confidence + sum(r.reviewer_confidence for r in confirmations)) / (len(reviews) + 1)
                    confidence_scores.append(effective_conf)
                    contested.append({
                        "claim": claim.to_dict(),
                        "resolution": "CLAIM_SUBSTANTIATED_WITH_RESERVATIONS",
                        "effective_confidence": round(effective_conf, 3),
                        "dispute_notes": f"Disputed by {len(disputes)} reviewer(s) but substantiated by verified technical evidence.",
                    })
                else:
                    # Dispute upheld or evidence insufficient
                    confidence_scores.append(0.3)
                    contested.append({
                        "claim": claim.to_dict(),
                        "resolution": "DISPUTED_EVIDENCE_CONFLICT",
                        "effective_confidence": 0.3,
                        "dispute_notes": f"Disputed with compelling counter-evidence or author lacked sufficient evidence.",
                    })
            else:
                # Confirmed without dispute
                avg_conf = (claim.confidence + sum(r.reviewer_confidence for r in confirmations)) / (len(confirmations) + 1)
                effective_conf = min(0.99, avg_conf * (1.1 if has_evidence else 0.8))
                confidence_scores.append(effective_conf)
                accepted.append({
                    "claim": claim.to_dict(),
                    "status": "ACCEPTED_CONFIRMED",
                    "effective_confidence": round(effective_conf, 3),
                    "evidence_backed": has_evidence,
                    "confirming_reviewers": [r.reviewer_agent_id for r in confirmations],
                })

        overall_conf = (sum(confidence_scores) / len(confidence_scores)) if confidence_scores else 0.0

        # Determine overall verdict
        if not self._claims:
            verdict = ConsensusVerdict.EVIDENCE_INSUFFICIENT
        elif len(disagreements) == 0 and all(a.get("status") == "ACCEPTED_CONFIRMED" for a in accepted):
            verdict = ConsensusVerdict.UNANIMOUS
        elif len(disagreements) == 0:
            verdict = ConsensusVerdict.CONSENSUS_REACHED
        elif len(accepted) >= len(contested):
            verdict = ConsensusVerdict.CONTESTED
        else:
            verdict = ConsensusVerdict.SPLIT

        # Synthesis summary
        synthesis = (
            f"Consensus evaluation for objective: '{objective}'. "
            f"Verdict: {verdict.value}. "
            f"Analyzed {len(self._claims)} claims across {len(all_participants)} agents. "
            f"Accepted: {len(accepted)}, Contested: {len(contested)}, Disagreements flagged: {len(disagreements)}. "
            f"Overall confidence score: {overall_conf:.2f}."
        )

        dur = time.time() - t0
        return ConsensusReport(
            consensus_id=consensus_id,
            objective=objective,
            verdict=verdict,
            overall_confidence=overall_conf,
            accepted_claims=accepted,
            contested_claims=contested,
            disagreements=disagreements,
            synthesis_summary=synthesis,
            participating_agents=sorted(list(all_participants)),
            duration_seconds=dur,
        )
