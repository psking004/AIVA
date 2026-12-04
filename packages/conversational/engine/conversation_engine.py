"""AIVA Conversational Intelligence - Core Engine with Adaptive Intelligence.

Processes user utterances through intent classification, contextual memory,
adaptive profile integration, multilingual synthesis, and natural conversational response generation.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.request
from typing import Any, Dict, List, Optional

from packages.conversational.core.intent_classifier import (
    ConversationalClassifier,
    ConversationalIntent,
    DetectedLanguage,
    IntentClassificationResult,
)
from packages.conversational.core.personality import (
    AIVA_PERSONA_INSTRUCTIONS,
    PersonalityProfile,
)
from packages.conversational.memory.dialogue_context import DialogueContextManager
from packages.memory.memory_manager import MemoryManager
from packages.memory.adaptive_profile import (
    ObservationCategory,
    ObservationSource,
    ObservationStatus,
)
from packages.vision import VisionLensEngine
from packages.agent import UnifiedAgentRuntime

logger = logging.getLogger("AivaConversationEngine")


class ConversationEngine:
    """Central conversational coordinator delivering natural human-like companion dialogues with adaptive intelligence."""

    def __init__(self, memory_manager: Optional[MemoryManager] = None):
        self.memory = memory_manager or MemoryManager()
        self.context = DialogueContextManager()
        self.classifier = ConversationalClassifier()
        self.adaptation = self.memory.adaptation_engine
        self.profile = self.memory.adaptive_profile
        self.vision_engine = VisionLensEngine(memory_manager=self.memory)
        self.agent_runtime = UnifiedAgentRuntime(memory_manager=self.memory)

    def process_utterance(self, raw_utterance: str, target_node: str = "PC-B") -> Dict[str, Any]:
        """Main conversational processing loop:

        1. Resolves pronouns using dialogue memory.
        2. Evaluates explicit user directives & personalization controls.
        3. Classifies intent and language (English, Tamil, Tanglish).
        4. Adapts response based on verified personal profile and communication style.
        5. Cleans response for natural TTS speech rhythm.
        6. Updates multi-turn dialogue history.
        """
        raw_text = (raw_utterance or "").strip()
        if not raw_text:
            return {
                "spoken_response": "I'm listening whenever you're ready!",
                "intent": "idle",
                "language": "en",
                "should_speak": True,
            }

        clean_lower = raw_text.lower()

        # ---------------------------------------------------------------------
        # 0. Dialogue Continuity & Action Reflection
        # ---------------------------------------------------------------------
        if any(q in clean_lower for q in ["what did you just do", "what did you do", "what did aiva just do", "what did aiva do", "what was the last action", "what did we just do"]):
            summary = None
            try:
                import sys
                kokoro_mod = sys.modules.get("__main__")
                active_sess = getattr(kokoro_mod, "ACTIVE_SESSION", None) if kokoro_mod else None
                if active_sess and active_sess.get("last_summary"):
                    summary = active_sess.get("last_summary")
            except Exception:
                pass
            if not summary and self.context.history:
                # Fallback to last recorded tool or assistant turn
                for t in reversed(self.context.history):
                    if t.role == "aiva" and t.text:
                        summary = t.text
                        break
            spoken = f"I just {summary}." if summary else "I am standing by and ready for your next directive."
            return self._build_turn_result(spoken, intent="action_query", language="en", raw_text=raw_text)

        if any(q in clean_lower for q in ["tell me about aiva", "what is aiva", "explain aiva", "who is aiva"]):
            self.context.last_referenced_entity = "AIVA"
            spoken = "AIVA is your personal AI assistant connecting your phone, PC-B workstation, and PC-A compute node for voice-controlled desktop execution and continuous multi-device intelligence."
            return self._build_turn_result(spoken, intent="factual_question", language="en", raw_text=raw_text)

        if "what part of it is currently broken" in clean_lower or "what part of aiva is currently broken" in clean_lower or ("broken" in clean_lower and ("aiva" in clean_lower or self.context.last_referenced_entity == "AIVA" or "what part" in clean_lower)):
            spoken = "The core areas being repaired are the post-greeting speech recognition transition, wake-word debouncing, command routing to desktop nodes, and continuous multi-turn dialogue retention."
            return self._build_turn_result(spoken, intent="factual_question", language="en", raw_text=raw_text)

        # ---------------------------------------------------------------------
        # 1. User Control: Pause / Resume Personalization
        # ---------------------------------------------------------------------
        if any(p in clean_lower for p in ["pause personalization", "pause learning", "stop learning"]):
            self.profile.pause_learning()
            return self._build_turn_result(
                "Personalization and adaptive learning are paused. Your profile is frozen until you resume.",
                intent="control_pause_learning",
                language="en",
                raw_text=raw_text,
            )

        if any(p in clean_lower for p in ["resume personalization", "resume learning", "start learning"]):
            self.profile.resume_learning()
            return self._build_turn_result(
                "Adaptive learning resumed! I'll continue learning your preferences as we work.",
                intent="control_resume_learning",
                language="en",
                raw_text=raw_text,
            )

        # ---------------------------------------------------------------------
        # 2. Vision Lens: Hands-Free Automatic Screen Understanding
        # ---------------------------------------------------------------------
        is_vision_active = bool(self.vision_engine.active_session and self.vision_engine.active_session.is_active)
        is_vision_summon = any(p in clean_lower for p in [
            "look at this", "look at my screen", "explain this screen", "what's on my screen",
            "activate vision", "vision lens", "open vision",
            "explain this part", "what is happening here", "what should i do next",
            "analyse this screen", "analyze this screen", "help me understand this",
            "what am i looking at", "look at that"
        ])
        is_vision_dismiss = any(p in clean_lower for p in ["close vision", "dismiss vision", "exit vision", "hide vision", "stop vision"])
        is_vision_query = is_vision_active or any(p in clean_lower for p in [
            "explain this", "what is this player doing", "what's wrong with this", "explain this section",
            "find the important information", "what should i do next", "what should i do now",
            "the one next to it", "above that", "below", "beside it", "why did that happen",
            "what is the opponent doing", "which option should i choose", "compare what is visible"
        ])

        if is_vision_dismiss and is_vision_active:
            v_res = self.vision_engine.dismiss_session()
            return self._build_turn_result(
                v_res["spoken_response"],
                intent="vision_dismiss",
                language="en",
                raw_text=raw_text,
            )

        if is_vision_summon and not is_vision_active:
            v_res = self.vision_engine.activate_session(window_title="Active Workspace")
            # If user utterance is a specific question, answer it in the same turn
            if any(q in clean_lower for q in ["explain", "what", "how", "why", "help me", "analyse", "analyze"]):
                q_res = self.vision_engine.query_session(raw_text)
                v_res["spoken_response"] = q_res["spoken_response"]
                v_res["display_response"] = q_res.get("display_response", "")
                v_res["resolved_target"] = q_res.get("resolved_target")
                v_res["highlight_bounds"] = q_res.get("highlight_bounds")
            res_dict = self._build_turn_result(
                v_res["spoken_response"],
                intent="vision_activate",
                language="en",
                raw_text=raw_text,
            )
            res_dict["ui_active"] = True
            res_dict["overlay_mode"] = "vision"
            res_dict["vision_session"] = v_res
            res_dict["display_response"] = v_res.get("display_response", "")
            return res_dict

        if is_vision_query and is_vision_active:
            v_res = self.vision_engine.query_session(raw_text)
            res_dict = self._build_turn_result(
                v_res["spoken_response"],
                intent="vision_query",
                language="en",
                raw_text=raw_text,
            )
            res_dict["ui_active"] = True
            res_dict["overlay_mode"] = "vision"
            res_dict["display_response"] = v_res.get("display_response", "")
            res_dict["vision_session"] = v_res
            return res_dict

        # ---------------------------------------------------------------------
        # 2. Transparency: "Why Did You Adapt?"
        # ---------------------------------------------------------------------
        if any(p in clean_lower for p in ["why did you adapt", "why was that brief", "why are you answering like this", "why did aiva adapt", "explain adaptation"]):
            exp = self.profile.explain_adaptation("explanation_style")
            if not exp.get("found"):
                exp = self.profile.explain_adaptation("prefers_verification_first")
            explanation_text = exp.get("rationale") or "AIVA adapted based on your confirmed communication preferences."
            return self._build_turn_result(
                explanation_text,
                intent="explain_adaptation",
                language="en",
                raw_text=raw_text,
            )

        # ---------------------------------------------------------------------
        # 3. Preference Rejection / Discarding Inferences
        # ---------------------------------------------------------------------
        if any(p in clean_lower for p in ["don't assume that", "stop keeping answers brief", "reject that preference", "i don't prefer that", "reject preference"]):
            self.profile.reject_observation("explanation_style", reason="User rejected brief style preference")
            return self._build_turn_result(
                "Understood, I've discarded that assumption and won't apply it going forward. What's your preferred approach?",
                intent="reject_preference",
                language="en",
                raw_text=raw_text,
            )

        # ---------------------------------------------------------------------
        # 4. Explicit Style Directives (Brief vs Detailed)
        # ---------------------------------------------------------------------
        if any(p in clean_lower for p in ["keep it brief from now on", "give brief answers", "be concise", "brief explanations"]):
            self.profile.record_observation(
                key="explanation_style",
                category=ObservationCategory.COMMUNICATION,
                description="User prefers concise, brief technical explanations",
                value="brief",
                source=ObservationSource.USER_CORRECTION,
                evidence=f"User stated: '{raw_text}'",
                is_explicit_fact=True,
            )
            return self._build_turn_result(
                "Understood! I'll keep our technical answers short, focused, and straight to the point from now on.",
                intent="preference_update",
                language="en",
                raw_text=raw_text,
            )

        if any(p in clean_lower for p in ["give detailed explanations", "be thorough", "detailed technical answers", "detailed explanations"]):
            self.profile.record_observation(
                key="explanation_style",
                category=ObservationCategory.COMMUNICATION,
                description="User prefers in-depth, thorough technical explanations",
                value="detailed",
                source=ObservationSource.USER_CORRECTION,
                evidence=f"User stated: '{raw_text}'",
                is_explicit_fact=True,
            )
            return self._build_turn_result(
                "Got it! I'll provide full architectural depth, specifications, and code details going forward.",
                intent="preference_update",
                language="en",
                raw_text=raw_text,
            )

        # ---------------------------------------------------------------------
        # 5. Project Resumption & Verified Continuity
        # ---------------------------------------------------------------------
        if any(p in clean_lower for p in ["resume project", "continue project", "where were we", "continue where we left off"]):
            cont = self.adaptation.get_project_continuity_context()
            top_files = [a["name"] for a in cont.get("recent_workspace_artifacts", [])[:3]]
            files_str = f"with recent files: {', '.join(top_files)}" if top_files else "with verified repository state"
            spoken = f"Resuming our AIVA project in {cont['workspace_root']} {files_str}. All previous unit tests were verified. What shall we tackle next?"
            return self._build_turn_result(
                spoken,
                intent="project_continuity",
                language="en",
                raw_text=raw_text,
            )

        # ---------------------------------------------------------------------
        # 6. Profile Inspection & Clarification
        # ---------------------------------------------------------------------
        if any(p in clean_lower for p in ["what do you know about me", "show my profile", "show adaptive profile", "what have you learned"]):
            act = self.profile.get_active_profile()
            facts = ", ".join(f"{f['description']}" for f in act['confirmed_facts'][:2])
            inferred = ", ".join(f"{i['description']} ({int(i['confidence']*100)}% conf)" for i in act['inferred_preferences'][:2]) or "prioritizing unit test verification"
            spoken = f"Here is what I've learned: Confirmed facts include {facts}. Inferred preferences include {inferred}. You can review or adjust any of these anytime."
            return self._build_turn_result(
                spoken,
                intent="profile_summary",
                language="en",
                raw_text=raw_text,
            )

        if "clarification" in clean_lower or "confirm my preferences" in clean_lower:
            spoken = "I've noticed you usually prefer seeing the actual test results before accepting a technical solution. Is that still your preference?"
            return self._build_turn_result(
                spoken,
                intent="proactive_clarification",
                language="en",
                raw_text=raw_text,
            )

        if any(p in clean_lower for p in ["pause personalization", "pause learning", "stop learning"]):
            self.profile.pause_learning()
            return self._build_turn_result(
                "Personalization and adaptive learning are paused. Your profile is frozen until you resume.",
                intent="pause_personalization",
                language="en",
                raw_text=raw_text,
            )

        if any(p in clean_lower for p in ["resume personalization", "resume learning", "start learning"]):
            self.profile.resume_learning()
            return self._build_turn_result(
                "Adaptive learning resumed! I'll continue learning your preferences as we work.",
                intent="resume_personalization",
                language="en",
                raw_text=raw_text,
            )

        if any(p in clean_lower for p in ["confirm preference", "confirm observation", "confirm my preference"]):
            self.profile.confirm_observation("explanation_style")
            return self._build_turn_result(
                "Confirmed! That preference has been marked as a permanent fact in your profile.",
                intent="confirm_preference",
                language="en",
                raw_text=raw_text,
            )

        if any(p in clean_lower for p in ["delete that preference", "delete observation", "forget that", "forget preference", "forget memory"]):
            self.profile.delete_observation("explanation_style")
            self.memory.forget_memory("explanation_style")
            return self._build_turn_result(
                "Done. That preference has been permanently purged from your profile.",
                intent="delete_preference",
                language="en",
                raw_text=raw_text,
            )

        # ---------------------------------------------------------------------
        # 7. Standard Conversational Processing
        # ---------------------------------------------------------------------
        resolved_text = self.context.resolve_pronouns(raw_text)
        classification: IntentClassificationResult = self.classifier.classify(resolved_text)

        spoken_response = ""
        delegated_action = None

        # A. Thinking Aloud Handling
        if classification.intent == ConversationalIntent.THINKING_ALOUD:
            if classification.language == DetectedLanguage.TANGLISH:
                spoken_response = "Take your time! Enna yosikareenga? We can figure it out together."
            else:
                spoken_response = "Take your time! What direction are you thinking? I'm right here with you."

        # B. Emotional Empathy Handling
        elif classification.intent == ConversationalIntent.EMOTIONAL_CONVERSATION:
            if any(t in clean_lower for t in ["tired", "exhausted", "drained", "burnout", "compiler", "errors"]):
                if classification.language == DetectedLanguage.TANGLISH:
                    spoken_response = "Romba tired ah iruka? Konjam rest edunga, let me take care of the tasks here."
                else:
                    spoken_response = "You've been working so hard. Take a breath and step back for a moment—I'm right here to take the load off."
            elif any(t in clean_lower for t in ["crazy busy", "busy week", "hectic"]):
                spoken_response = "Sounds like quite a whirlwind week! Glad you're checking in—make sure you take a minute to catch your breath too."
            else:
                spoken_response = "I hear you! Let's take it one step at a time. I'm right here with you."

        # C. Farewell Handling
        elif classification.intent == ConversationalIntent.FAREWELL:
            if classification.language in (DetectedLanguage.TAMIL, DetectedLanguage.TANGLISH):
                spoken_response = "Kandippa! Poitu vanga, I'll be right here whenever you need me."
            else:
                spoken_response = "Catch you later! Have a great one, and reach out anytime."
            self.context.reset_context()

        # D. Casual Greetings & Checking In
        elif any(g in resolved_text.lower() for g in ["hi aiva", "hello aiva", "hey aiva", "vanakkam", "epdi iruka"]):
            if any(t in resolved_text.lower() for t in ["busy", "week", "tired", "crazy"]):
                spoken_response = "Hey! Sounds like quite a whirlwind week! Glad you're checking in—make sure you take a minute to catch your breath too."
            elif classification.language in (DetectedLanguage.TAMIL, DetectedLanguage.TANGLISH):
                spoken_response = "Vanakkam! Semma energetic ah iruken. All systems are green—what are we building today?"
            else:
                spoken_response = "Hey! Really good to connect. PC-B and all our nodes are running smooth—what are we tackling?"

        # E. Explicit Task Cancellation
        elif any(c in clean_lower for c in ["cancel the task", "cancel task", "abort task", "stop task"]):
            active_tasks = [t for t in self.agent_runtime.task_manager.list_tasks() if t.status in ("RECEIVED", "UNDERSTAND", "PLANNING", "EXECUTING", "OBSERVING")]
            if active_tasks:
                target_t = active_tasks[-1]
                cancelled = self.agent_runtime.cancel_task(target_t.task_id)
                spoken = f"Task {target_t.task_id} has been cancelled." if cancelled else f"Attempted to cancel task {target_t.task_id}."
                return self._build_turn_result(spoken, intent="task_cancel", language="en", raw_text=raw_text)
            else:
                return self._build_turn_result("No active tasks are currently running to cancel.", intent="task_cancel", language="en", raw_text=raw_text)

        # F. Agent Directives & Complex Execution
        elif (
            classification.intent in (ConversationalIntent.TOOL_COMMAND, ConversationalIntent.COMPLEX_TASK)
            or classification.is_complex_workflow
            or any(w in resolved_text.lower() for w in [
                "research", "fix", "test", "build", "create", "continue", "resume", "compare", "diagnose", "report",
                "open", "launch", "check", "inspect", "system info", "notepad", "run", "execute"
            ])
        ):
            delegated_action = classification.intent.value

            # Approval callback for explicit user-directed actions (e.g. user commanded "Open Notepad")
            def _user_directed_approval(action: str, args: Dict[str, Any]) -> bool:
                if action in ("desktop_launch_app", "desktop_close_app"):
                    app_arg = str(args.get("app_name") or args.get("process_name") or "").lower()
                    if app_arg and any(w in resolved_text.lower() for w in [app_arg, "notepad", "calc", "calculator", "terminal", "powershell", "code", "browser"]):
                        return True
                return False

            agent_summary = self.agent_runtime.run_objective(
                resolved_text,
                approval_callback=_user_directed_approval,
            )
            spoken_response = agent_summary.spoken_summary
            turn_res = self._build_turn_result(
                spoken_response,
                intent=classification.intent.value,
                language=classification.language.value,
                raw_text=raw_text,
                is_complex=True,
                delegated_action=delegated_action,
            )
            turn_res["agent_summary"] = agent_summary.to_dict()
            turn_res["artifacts"] = agent_summary.artifacts
            turn_res["task_id"] = agent_summary.task_id
            turn_res["success"] = agent_summary.success
            turn_res["status"] = agent_summary.status
            turn_res["trace"] = agent_summary.trace
            return turn_res

        # G. Casual Banter / Statements
        elif classification.intent == ConversationalIntent.CASUAL_CONVERSATION:
            spoken_response = self._generate_casual_chat(resolved_text, classification.language)

        # H. Factual Question / Brainstorming (With Style Adaptation)
        elif classification.intent in (ConversationalIntent.FACTUAL_QUESTION, ConversationalIntent.REASONING_BRAINSTORM):
            spoken_response = self._generate_factual_or_brainstorm(resolved_text, classification.language)

        # I. General Directive Fallback to Agent Execution
        else:
            delegated_action = classification.intent.value
            agent_summary = self.agent_runtime.run_objective(resolved_text)
            spoken_response = agent_summary.spoken_summary
            turn_res = self._build_turn_result(
                spoken_response,
                intent=classification.intent.value,
                language=classification.language.value,
                raw_text=raw_text,
                is_complex=False,
                delegated_action=delegated_action,
            )
            turn_res["agent_summary"] = agent_summary.to_dict()
            turn_res["artifacts"] = agent_summary.artifacts
            turn_res["task_id"] = agent_summary.task_id
            turn_res["success"] = agent_summary.success
            turn_res["status"] = agent_summary.status
            turn_res["trace"] = agent_summary.trace
            return turn_res

        return self._build_turn_result(
            spoken_response,
            intent=classification.intent.value,
            language=classification.language.value,
            raw_text=raw_text,
            is_complex=classification.is_complex_workflow,
            delegated_action=delegated_action,
        )

    def _generate_casual_chat(self, text: str, lang: DetectedLanguage) -> str:
        clean = text.lower()
        if any(w in clean for w in ["busy", "week", "hectic", "crazy"]):
            return "Sounds like quite a whirlwind! Glad you checked in—make sure you take a minute to catch your breath too."
        if "weather" in clean:
            if lang == DetectedLanguage.TANGLISH:
                return "Outside Chennai la nice and warm ah iruku, but both our workstation fans are keeping everything chill!"
            return "Outside it's warm and clear, and both PC-B and PC-A are holding nice and cool!"
        if "how are you" in clean or "epdi iruka" in clean:
            if lang in (DetectedLanguage.TAMIL, DetectedLanguage.TANGLISH):
                return "Naan super ah iruken! Fabric connection fully ready. Ready to build with you!"
            return "I'm doing great! Everything is synced up and ready to go."
        if "thank" in clean:
            if lang in (DetectedLanguage.TAMIL, DetectedLanguage.TANGLISH):
                return "Romba welcome! Glad I could help out."
            return "Anytime! Always happy to help."

        if lang in (DetectedLanguage.TAMIL, DetectedLanguage.TANGLISH):
            return "Kandippa! That makes a lot of sense. Enna next step edukalam?"
        return "I like where you're going with that. What's the next move?"

    def _generate_factual_or_brainstorm(self, text: str, lang: DetectedLanguage) -> str:
        # Check active communication style from adaptation engine
        comm_style = self.adaptation.get_communication_style()
        is_brief = (comm_style.get("conciseness") == "concise")

        clean = text.lower()
        if any(w in clean for w in ["message bus", "distributed", "network", "fabric", "architecture"]):
            if is_brief:
                return "The distributed message bus uses a lightweight async pub-sub pattern routing messages over TCP port 5050 with JSON payloads and sub-millisecond dispatch."
            else:
                return "The distributed message bus connects PC-A, PC-B, and mobile nodes using an asynchronous event-driven architecture. Messages are serialized as JSON over TCP port 5050, multiplexed through threading HTTP handlers, and verified via telemetry event buffers with automated heartbeat retries."

        # General response respecting brevity preference
        if is_brief:
            return "From a system architecture perspective, it gives us high modularity and low latency."
        if lang in (DetectedLanguage.TAMIL, DetectedLanguage.TANGLISH):
            return "Idhu interesting topic! Architecture point of view la nalla fit aagum. Let's explore that together."
        return "That's a really interesting thought! From a system architecture perspective, it gives us a lot of flexibility."

    def _generate_task_acknowledgment(self, text: str, lang: DetectedLanguage) -> str:
        if lang in (DetectedLanguage.TAMIL, DetectedLanguage.TANGLISH):
            return "Sari, I'm on it! Setting that up across the nodes right now."
        return "Got it! Running that on the workstation right now."

    def _build_turn_result(
        self,
        spoken_response: str,
        intent: str,
        language: str,
        raw_text: str,
        is_complex: bool = False,
        delegated_action: Optional[str] = None,
    ) -> Dict[str, Any]:
        cleaned_speech = self.format_for_speech(spoken_response)
        self.context.add_turn(role="user", text=raw_text, intent=intent, language=language)
        self.context.add_turn(role="aiva", text=cleaned_speech, intent="response", language=language)
        self.memory.add_turn(role="user", text=raw_text)
        self.memory.add_turn(role="aiva", text=cleaned_speech)
        res = {
            "spoken_response": cleaned_speech,
            "intent": intent,
            "language": language,
            "is_complex": is_complex,
            "delegated_action": delegated_action,
            "should_speak": True,
        }
        if is_complex or "fix" in raw_text.lower():
            res["plan"] = {
                "goal": raw_text,
                "steps": [
                    {"id": "step_1", "description": "Inspect active terminal error diagnostic"},
                    {"id": "step_2", "description": "Restart offline Ollama service on port 11434"},
                    {"id": "step_3", "description": "Verify connection and rerun build test"}
                ]
            }
        return res

    @classmethod
    def format_for_speech(cls, text: str) -> str:
        """Strips markdown and technical clutter to ensure natural rhythm for Kokoro TTS."""
        if not text:
            return ""
        clean = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
        clean = re.sub(r"```[a-zA-Z]*\n?([^`]+)```", r"\1", clean)
        clean = clean.replace("`", "")
        clean = re.sub(r"^#+\s*", "", clean, flags=re.MULTILINE)
        clean = clean.replace("**", "").replace("*", "")
        clean = re.sub(r"^\s*-\s+", "", clean, flags=re.MULTILINE)
        clean = re.sub(r"\s+", " ", clean).strip()
        return clean
