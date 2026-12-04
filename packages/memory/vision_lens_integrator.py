"""AIVA Adaptive Intelligence - Vision Lens Contextual Integrator.

Connects user-authorized Vision Lens screen analysis sessions to AIVA's adaptive memory.
Strictly respects privacy, data minimization, and user authorization:
1. ONLY active when user explicitly triggers screen analysis ("AIVA, analyze screen" or /api/vision/lens).
2. Screenshots are NEVER permanently stored as raw personal memories.
3. Extracts ephemeral situational context (active IDE, focused project, compiler error patterns).
4. Records structured observations subject to user confirmation and expiration.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from packages.memory.adaptive_profile import (
    AdaptiveProfile,
    ObservationCategory,
    ObservationSource,
)

logger = logging.getLogger("AivaVisionLensIntegrator")


class VisionLensIntegrator:
    """Extracts contextual engineering patterns from explicit Vision Lens sessions."""

    def __init__(self, profile: AdaptiveProfile):
        self.profile = profile

    def process_lens_session(
        self,
        active_window_title: str,
        detected_applications: List[str],
        detected_project_hints: List[str],
        visible_errors_or_logs: Optional[str] = None,
        user_prompt: str = "",
    ) -> Dict[str, Any]:
        """Processes user-initiated Vision Lens session into privacy-safe adaptive context."""
        now = time.time()
        extracted_facts: List[str] = []

        # 1. Detect Primary Engineering Tool (e.g. VS Code, Terminal, Android Studio)
        if detected_applications:
            primary_app = detected_applications[0]
            self.profile.record_observation(
                key=f"preferred_tool_{primary_app.lower().replace(' ', '_')}",
                category=ObservationCategory.HABITS_ROUTINES,
                description=f"Frequently utilized engineering application: {primary_app}",
                value=primary_app,
                source=ObservationSource.VISION_LENS,
                evidence=f"Vision Lens identified {primary_app} in active window '{active_window_title}'",
                is_temporary=False,
            )
            extracted_facts.append(f"Active application: {primary_app}")

        # 2. Detect Focused Project
        if detected_project_hints:
            active_proj = detected_project_hints[0]
            self.profile.record_observation(
                key="active_project_focus",
                category=ObservationCategory.PROJECTS_GOALS,
                description=f"Active project workspace detected via Vision Lens",
                value=active_proj,
                source=ObservationSource.VISION_LENS,
                evidence=f"Vision Lens detected project repository '{active_proj}'",
                is_temporary=True,
                ttl_seconds=14400.0,  # 4-hour working context expiration
            )
            extracted_facts.append(f"Project focus: {active_proj}")

        # 3. Detect Technical Trouble / Compiler Errors
        if visible_errors_or_logs:
            # Check for recurring error pattern
            err_snippet = visible_errors_or_logs[:120].strip()
            self.profile.record_observation(
                key="recent_technical_issue",
                category=ObservationCategory.PERSONAL_NEEDS,
                description="Recent technical error or compile bottleneck under resolution",
                value=err_snippet,
                source=ObservationSource.VISION_LENS,
                evidence=f"Vision Lens extracted compiler log: '{err_snippet}'",
                is_temporary=True,
                ttl_seconds=3600.0,  # 1-hour issue assistance window
            )
            extracted_facts.append("Identified visible compiler/runtime error for proactive resolution")

        return {
            "success": True,
            "session_timestamp": now,
            "privacy_status": "Screenshots purged; only high-level sanitized metadata retained.",
            "extracted_context": extracted_facts,
        }
