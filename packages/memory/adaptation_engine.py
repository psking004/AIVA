"""AIVA Adaptive Intelligence - Behavioral Personal Adaptation Engine.

Translates verified user habits, communication preferences, and project context
into real-time operational adaptations across conversation, task planning, and execution.

Adapts:
- Response style (conciseness, technical depth, formality, language)
- Explanation depth (practical implementation vs theoretical conceptualization)
- Conversational pacing & voice delivery
- Task planning (prioritizing automated testing and verification when preferred)
- Project continuity (retrieving verified workspace context on project resumption)
- Anticipatory assistance (non-intrusive proactive suggestions)
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from packages.memory.adaptive_profile import (
    AdaptiveProfile,
    ObservationCategory,
    ObservationStatus,
)

logger = logging.getLogger("AivaAdaptationEngine")


class PersonalAdaptationEngine:
    """Core engine adapting AIVA's behavioral decisions based on accumulated user context."""

    def __init__(self, profile: AdaptiveProfile):
        self.profile = profile

    def get_communication_style(self) -> Dict[str, Any]:
        """Derives current communication parameters from active profile."""
        active = self.profile.get_active_profile()
        style = {
            "user_name": "Bharath",
            "conciseness": "adaptive",
            "technical_depth": "high",  # User prefers rigorous technical verification
            "formality": "warm_direct",
            "practical_over_theoretical": True,
            "verification_first": True,
            "languages": ["English", "Tanglish", "Tamil"],
            "speech_speed_multiplier": 1.05,
        }

        # Check for confirmed or inferred communication adjustments
        for obs in active["confirmed_facts"] + active["inferred_preferences"]:
            k = obs.get("key")
            v = obs.get("value")
            if k == "user_name" and isinstance(v, str):
                style["user_name"] = v
            elif k == "explanation_style" and isinstance(v, str):
                if v == "brief" or v == "concise":
                    style["conciseness"] = "concise"
                    style["technical_depth"] = "direct_summary"
                elif v == "detailed" or v == "thorough":
                    style["conciseness"] = "detailed"
                    style["technical_depth"] = "high"
            elif k == "technical_depth" and isinstance(v, str):
                style["technical_depth"] = v
            elif k == "formality" and isinstance(v, str):
                style["formality"] = v
            elif k == "primary_languages" and isinstance(v, list):
                style["languages"] = v
            elif k == "speech_speed" and isinstance(v, (int, float)):
                style["speech_speed_multiplier"] = float(v)

        return style

    def should_prioritize_verification(self) -> bool:
        """Determines whether task planning should mandate empirical test execution."""
        active = self.profile.get_active_profile()
        for obs in active["confirmed_facts"] + active["inferred_preferences"]:
            if obs.get("key") == "prefers_verification_first":
                return bool(obs.get("value", True))
        # Default: AIVA engineering standards always mandate verification
        return True

    def get_project_continuity_context(self, project_name: Optional[str] = None) -> Dict[str, Any]:
        """Retrieves verified context for resuming ongoing projects without user re-explanation."""
        ws_root = r"C:\Users\bhara\AIVA"
        workspace_dir = Path(r"C:\AIVA_Workspace")
        recent_artifacts: List[Dict[str, Any]] = []

        if workspace_dir.exists():
            for p in sorted(workspace_dir.rglob("*"), key=lambda f: f.stat().st_mtime, reverse=True):
                if p.is_file() and p.suffix in (".py", ".md", ".json", ".ts", ".tsx"):
                    recent_artifacts.append({
                        "path": str(p),
                        "name": p.name,
                        "size_bytes": p.stat().st_size,
                        "modified_at": p.stat().st_mtime,
                    })
                if len(recent_artifacts) >= 5:
                    break

        return {
            "workspace_root": ws_root,
            "target_project": project_name or "AIVA Operating System",
            "recent_workspace_artifacts": recent_artifacts,
            "continuity_ready": True,
            "resumption_prompt": (
                f"Resuming project in {ws_root}. "
                + (f"Recent verified files: {', '.join(a['name'] for a in recent_artifacts[:3])}." if recent_artifacts else "Workspace verified.")
            ),
        }

    def evaluate_anticipatory_opportunity(self, current_intent: str) -> Optional[Dict[str, Any]]:
        """Identifies proactive, non-intrusive assistance opportunities."""
        if current_intent in ("task_completed", "code_generated"):
            if self.should_prioritize_verification():
                return {
                    "suggestion_type": "automated_verification",
                    "spoken_offer": "Code is generated. Shall I run the unit tests now to verify the implementation?",
                    "action_required": "run_tests",
                }
        elif current_intent in ("project_resume", "greeting_work"):
            cont = self.get_project_continuity_context()
            if cont.get("recent_workspace_artifacts"):
                top_art = cont["recent_workspace_artifacts"][0]["name"]
                return {
                    "suggestion_type": "project_continuity",
                    "spoken_offer": f"Welcome back! We last worked on {top_art}. Shall we continue from there?",
                    "action_required": "resume_file",
                }
        return None

    def compose_system_prompt_adaptation(self) -> str:
        """Generates concise, high-signal persona instructions adapted to the user."""
        style = self.get_communication_style()
        rules = [
            f"- Address the user as {style['user_name']}.",
            f"- Preferred explanation depth: {style['technical_depth']} with practical, runnable implementations.",
            f"- Conciseness preference: {style['conciseness']}.",
            "- Verification requirement: Prioritize concrete test results, hardware facts, and empirical evidence.",
            "- Pacing: Natural conversational tone with minimal markdown clutter in spoken responses.",
        ]
        if "Tanglish" in style["languages"]:
            rules.append("- Fluently support natural Tanglish expressions and casual cultural warmth.")
        return "\n".join(rules)
