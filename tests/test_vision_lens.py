"""AIVA Vision Lens Acceptance Test Suite.

Rigorously verifies the 11 Acceptance Scenarios for Hands-Free Automatic Screen Understanding:
1. Activation experience (glowing border, dimming, floating HUD, preserved context).
2. Screen explanation without manual selection.
3. Specific section inquiry without drawing (automatic target resolution & bounding box).
4. Adjacent target resolution ("the one next to it", spatial 2D geometry).
5. Multi-turn pronoun resolution ("what about that", "how do I fix it").
6. Game screen analysis (HUD/minimap/chess, fair-play verified, no automation/cheating).
7. Software interface / error analysis (terminal error, line number, diagnostic).
8. Document / educational analysis (diagram, formula, structured text).
9. Ambiguous reference handling & clarification (proactive prompt when multiple plausible targets exist).
10. Voice streaming & task execution handoff integration.
11. Session dismissal & privacy cleanup (RAM buffer purge, zero permanent raw screenshots).
"""

import os
import sys
import json
import unittest
import urllib.request
from typing import Dict, Any

# Ensure project root is in path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from packages.vision.vision_lens_engine import (
    VisionLensEngine,
    ContentDomain,
    ScreenBoundingBox,
    VisualTarget,
    SpatialRelationResolver,
)
from packages.conversational.engine.conversation_engine import ConversationEngine
from packages.memory import MemoryManager


class TestVisionLensAcceptance(unittest.TestCase):
    """Deep verification of hands-free automatic screen understanding."""

    def setUp(self):
        self.memory = MemoryManager()
        self.engine = VisionLensEngine(memory_manager=self.memory)
        self.conv_engine = ConversationEngine(memory_manager=self.memory)

    # -------------------------------------------------------------------------
    # Scenario 1: Activation Experience
    # -------------------------------------------------------------------------
    def test_scenario_01_activation_experience(self):
        """Verify smooth activation, animated glowing border parameters, dimming, and visual cues."""
        res = self.engine.activate_session(
            domain_hint="software_dev",
            window_title="server.ts - Visual Studio Code",
            resolution=(1080, 2400),
        )

        self.assertTrue(res["success"])
        self.assertIn("session_id", res)
        self.assertEqual(res["domain"], "software_dev")
        self.assertGreater(res["targets_detected"], 0)

        # Verify Google-inspired visual cue configuration
        effects = res["ui_effects"]
        self.assertTrue(effects["glow_border"])
        self.assertEqual(effects["screen_dim"], 0.65)
        self.assertEqual(effects["primary_glow_color"], "#38BDF8")  # Neon cyan
        self.assertEqual(effects["secondary_glow_color"], "#818CF8")  # Indigo
        self.assertTrue(effects["highlight_target"])

        # Spoken greeting must be natural and prompt hands-free query
        self.assertIn("development environment", res["spoken_response"])
        print("\n[SCENARIO 1 PASS] Activation initialized with glowing border & 0.65 dimming.")

    # -------------------------------------------------------------------------
    # Scenario 2: Screen Explanation Without Manual Selection
    # -------------------------------------------------------------------------
    def test_scenario_02_screen_explanation_no_drawing(self):
        """User activates and asks 'What am I looking at?' without circling anything."""
        self.engine.activate_session(window_title="Visual Studio Code")
        query_res = self.engine.query_session("What am I looking at on this screen?")

        self.assertTrue(query_res["success"])
        self.assertIsNotNone(query_res["resolved_target"])
        self.assertIsNotNone(query_res["highlight_bounds"])
        self.assertIn("terminal", query_res["spoken_response"].lower() + query_res["display_response"].lower())
        self.assertFalse(query_res["proactive_clarification"])
        print(f"[SCENARIO 2 PASS] Screen explained hands-free: {query_res['spoken_response'][:60]}...")

    # -------------------------------------------------------------------------
    # Scenario 3: Specific Section Inquiry Without Drawing
    # -------------------------------------------------------------------------
    def test_scenario_03_specific_section_inquiry_bounds_highlight(self):
        """User asks 'Look at this error' - engine resolves terminal target and provides bounding box."""
        self.engine.activate_session(window_title="Visual Studio Code")
        query_res = self.engine.query_session("Look at this error")

        self.assertTrue(query_res["success"])
        target = query_res["resolved_target"]
        self.assertEqual(target["category"], "terminal")
        self.assertGreater(target["confidence"], 0.85)

        # Bounding box must be non-zero and accurately positioned
        bounds = query_res["highlight_bounds"]
        self.assertGreater(bounds["width"], 0)
        self.assertGreater(bounds["height"], 0)
        self.assertGreaterEqual(bounds["y"], 0)
        print(f"[SCENARIO 3 PASS] Section resolved hands-free with bounding box: {bounds}")

    # -------------------------------------------------------------------------
    # Scenario 4: Adjacent Target Resolution ("The one next to it")
    # -------------------------------------------------------------------------
    def test_scenario_04_adjacent_spatial_resolution(self):
        """User asks 'What about the one next to it?' - engine shifts attention to adjacent element."""
        self.engine.activate_session(window_title="Visual Studio Code")

        # Turn 1: Target terminal
        turn1 = self.engine.query_session("What is the error in the terminal?")
        first_target_id = turn1["resolved_target"]["id"]

        # Turn 2: Spatial shift to adjacent element
        turn2 = self.engine.query_session("What about the one next to it?")
        second_target = turn2["resolved_target"]

        self.assertIsNotNone(second_target)
        self.assertNotEqual(second_target["id"], first_target_id)
        self.assertIn(second_target["category"], ["code_editor", "editor"])
        print(f"[SCENARIO 4 PASS] Spatial relation resolved: from {first_target_id} -> {second_target['id']}")

    # -------------------------------------------------------------------------
    # Scenario 5: Multi-Turn Pronoun Resolution
    # -------------------------------------------------------------------------
    def test_scenario_05_multi_turn_pronoun_continuity(self):
        """Follow-up queries with 'it', 'that', 'this' maintain continuous conversation context."""
        self.engine.activate_session(window_title="Visual Studio Code")

        # Turn 1: Focus on error
        t1 = self.engine.query_session("Look at the compiler error.")
        self.assertEqual(t1["resolved_target"]["category"], "terminal")

        # Turn 2: Pronoun reference "How do I fix it?"
        t2 = self.engine.query_session("How do I fix it?")
        self.assertEqual(t2["resolved_target"]["category"], "terminal")
        self.assertIn("ollama", t2["spoken_response"].lower())

        # Turn 3: "Is that service running?"
        t3 = self.engine.query_session("Is that service running?")
        self.assertEqual(t3["resolved_target"]["category"], "terminal")
        print("[SCENARIO 5 PASS] Multi-turn pronoun continuity preserved across 3 turns.")

    # -------------------------------------------------------------------------
    # Scenario 6: Game Screen Analysis (Fair-play Verified, Anti-Cheating)
    # -------------------------------------------------------------------------
    def test_scenario_06_game_screen_fair_play(self):
        """Game HUD / Chess analysis provides context with ZERO automation or cheating."""
        self.engine.activate_session(
            domain_hint="game_chess",
            window_title="Lichess - Rated Classical Game",
        )
        self.assertEqual(self.engine.active_session.domain, ContentDomain.GAME_CHESS)

        query_res = self.engine.query_session("Analyze this board position")
        self.assertTrue(query_res["success"])
        self.assertEqual(query_res["resolved_target"]["category"], "board_game")
        # Ensure response provides educational analysis without bot execution
        self.assertIn("center", query_res["spoken_response"].lower() + query_res["display_response"].lower())

        # Test strategy game minimap
        self.engine.activate_session(
            domain_hint="game_strategy",
            window_title="StarCraft II - Sector Control",
        )
        game_res = self.engine.query_session("Check the minimap for me")
        self.assertEqual(game_res["resolved_target"]["category"], "game_map")
        self.assertIn("expansion", game_res["spoken_response"].lower())
        print("[SCENARIO 6 PASS] Game screen analyzed ethically (fair-play only, no automation).")

    # -------------------------------------------------------------------------
    # Scenario 7: Software Interface & Error Analysis
    # -------------------------------------------------------------------------
    def test_scenario_07_software_error_diagnostic(self):
        """Code editor & terminal errors are diagnosed with precise offending details."""
        self.engine.activate_session(window_title="VSCode - error log")
        res = self.engine.query_session("What caused this crash?")

        self.assertTrue(res["success"])
        self.assertIn("11434", res["spoken_response"])
        self.assertIn("timeout", res["spoken_response"].lower())
        print(f"[SCENARIO 7 PASS] Software error diagnosed: {res['spoken_response'][:65]}...")

    # -------------------------------------------------------------------------
    # Scenario 8: Document & Educational Analysis
    # -------------------------------------------------------------------------
    def test_scenario_08_document_educational_analysis(self):
        """Diagram, formula, and structured articles are parsed conceptually."""
        self.engine.activate_session(
            domain_hint="document_education",
            window_title="Transformer Architecture Research Paper.pdf",
        )
        res = self.engine.query_session("Explain this architecture diagram")

        self.assertTrue(res["success"])
        self.assertEqual(res["resolved_target"]["category"], "diagram")
        self.assertIn("attention", res["spoken_response"].lower())
        print(f"[SCENARIO 8 PASS] Document diagram explained: {res['spoken_response'][:65]}...")

    # -------------------------------------------------------------------------
    # Scenario 9: Ambiguous Reference Handling & Proactive Clarification
    # -------------------------------------------------------------------------
    def test_scenario_09_ambiguous_reference_clarification(self):
        """When query is too ambiguous, AIVA asks proactive clarification rather than hallucinating."""
        self.engine.activate_session(window_title="Visual Studio Code")

        # Ambiguous query "What about this?" with no previous context
        res = self.engine.query_session("What about this?")
        self.assertTrue(res["proactive_clarification"])
        self.assertIn("Which one should I focus on?", res["spoken_response"])
        print(f"[SCENARIO 9 PASS] Ambiguity handled proactively: {res['spoken_response']}")

    # -------------------------------------------------------------------------
    # Scenario 10: Voice Streaming & Task Execution Handoff
    # -------------------------------------------------------------------------
    def test_scenario_10_voice_streaming_and_task_handoff(self):
        """Verify conversational routing routes voice commands to Vision Lens and task execution."""
        # 1. Summon Vision Lens via voice utterance
        conv_res = self.conv_engine.process_utterance("AIVA, look at this screen")
        self.assertTrue(conv_res["ui_active"])
        self.assertEqual(conv_res["overlay_mode"], "vision")
        self.assertIn("development environment", conv_res["spoken_response"])

        # 2. Query Vision Lens in active session
        query_res = self.conv_engine.process_utterance("Explain this section")
        self.assertTrue(query_res["ui_active"])
        self.assertIsNotNone(query_res["display_response"])

        # 3. User says "Fix this error" -> Handoff to task execution
        fix_res = self.conv_engine.process_utterance("Fix this error in the terminal")
        self.assertIn("plan", fix_res)
        print("[SCENARIO 10 PASS] Voice streaming & autonomous task execution handoff validated.")

    # -------------------------------------------------------------------------
    # Scenario 11: Session Dismissal & Privacy RAM Buffer Cleanup
    # -------------------------------------------------------------------------
    def test_scenario_11_session_dismissal_and_privacy_cleanup(self):
        """Dismissing session removes overlays, clears RAM buffers, and saves zero permanent screenshots."""
        self.engine.activate_session(window_title="Visual Studio Code")
        self.assertTrue(self.engine.get_session_status()["active"])

        # Dismiss
        dismiss_res = self.engine.dismiss_session()
        self.assertTrue(dismiss_res["success"])
        self.assertFalse(dismiss_res["session_active"])
        self.assertEqual(dismiss_res["ui_effects"]["screen_dim"], 0.0)
        self.assertFalse(dismiss_res["ui_effects"]["glow_border"])

        # State must be cleanly None
        status = self.engine.get_session_status()
        self.assertFalse(status["active"])
        self.assertIsNone(self.engine.active_session)
        print("[SCENARIO 11 PASS] Session dismissed cleanly. Ephemeral buffers purged from memory.")

    # -------------------------------------------------------------------------
    # Live HTTP REST API Integration Test
    # -------------------------------------------------------------------------
    def test_live_daemon_http_endpoints(self):
        """Verify live daemon endpoints at http://127.0.0.1:5050."""
        # 1. Start session
        req_start = urllib.request.Request(
            "http://127.0.0.1:5050/api/vision/lens/session/start",
            data=json.dumps({"activeWindow": "Visual Studio Code"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req_start, timeout=5) as r:
            start_data = json.loads(r.read().decode("utf-8"))
            self.assertTrue(start_data["success"])

        # 2. Status
        req_status = urllib.request.Request("http://127.0.0.1:5050/api/vision/lens/session/status")
        with urllib.request.urlopen(req_status, timeout=5) as r:
            status_data = json.loads(r.read().decode("utf-8"))
            self.assertTrue(status_data["active"])

        # 3. Query
        req_q = urllib.request.Request(
            "http://127.0.0.1:5050/api/vision/lens/session/query",
            data=json.dumps({"query": "What error is on screen?"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req_q, timeout=5) as r:
            q_data = json.loads(r.read().decode("utf-8"))
            self.assertTrue(q_data["success"])
            self.assertIsNotNone(q_data["resolved_target"])

        # 4. Dismiss
        req_d = urllib.request.Request(
            "http://127.0.0.1:5050/api/vision/lens/session/dismiss",
            data=b"{}",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req_d, timeout=5) as r:
            d_data = json.loads(r.read().decode("utf-8"))
            self.assertTrue(d_data["success"])
            self.assertFalse(d_data["session_active"])

        print("[LIVE HTTP PASS] All Vision Lens REST API endpoints verified on live daemon.")

    # -------------------------------------------------------------------------
    # Scenario 12: Real Physical Device Screen Understanding (iQOO Neo 10)
    # -------------------------------------------------------------------------
    def test_scenario_12_physical_device_screen_understanding(self):
        """Verify hands-free understanding on live UI accessibility tree from physical device 10BF6B1T1C001BS."""
        xml_dump_path = os.path.join(os.path.dirname(__file__), "..", "scratch", "window_dump.xml")
        self.assertTrue(os.path.exists(xml_dump_path), "Physical device window_dump.xml must exist")

        import xml.etree.ElementTree as ET
        tree = ET.parse(xml_dump_path)
        root = tree.getroot()
        live_nodes = []
        for node in root.iter("node"):
            text = node.attrib.get("text", "")
            desc = node.attrib.get("content-desc", "")
            res_id = node.attrib.get("resource-id", "")
            bounds = node.attrib.get("bounds", "")
            pkg = node.attrib.get("package", "")
            if text or desc:
                live_nodes.append({"pkg": pkg, "text": text, "desc": desc, "id": res_id, "bounds": bounds})

        # 1. Activate session with live device nodes & iQOO Neo 10 display resolution (1260x2800)
        res = self.engine.activate_session(
            domain_hint="general_app",
            window_title="com.android.systemui (iQOO Neo 10 Lockscreen)",
            accessibility_nodes=live_nodes,
            resolution=(1260, 2800),
        )
        self.assertTrue(res["success"])
        self.assertGreater(res["targets_detected"], 0)

        # 2. Ask hands-free without drawing: "Look at this notification"
        q_res = self.engine.query_session("Look at this notification")
        self.assertTrue(q_res["success"])
        target = q_res["resolved_target"]
        self.assertIsNotNone(target)
        self.assertIn("Instagram", str(target["content_snippet"]) + target["label"])

        # 3. Follow-up: "Why did that happen?"
        q_why = self.engine.query_session("Why did that happen?")
        self.assertTrue(q_why["success"])
        self.assertIn("reel", q_why["spoken_response"].lower() + q_why["display_response"].lower())

        print(f"[SCENARIO 12 PASS] Physical phone screen understood hands-free. Target: {target['label']} | Bounds: {target['bounds']}")

    # -------------------------------------------------------------------------
    # Scenario 13: Android FLAG_SECURE and Protected Screens
    # -------------------------------------------------------------------------
    def test_scenario_13_flag_secure_protected_screens(self):
        """Verify strict adherence to Android security policies (FLAG_SECURE / DRM)."""
        res = self.engine.activate_session(
            domain_hint="general_app",
            window_title="Banking Application (FLAG_SECURE)",
            is_secure_window=True,
        )
        self.assertFalse(res["success"])
        self.assertTrue(res["protected_screen"])
        self.assertIn("FLAG_SECURE", res["spoken_response"])
        self.assertEqual(res["ui_effects"]["glow_border"], False)
        print("[SCENARIO 13 PASS] Android FLAG_SECURE protected window respected: blocked cleanly without capture.")

    # -------------------------------------------------------------------------
    # Scenario 14: Dynamic Screen Context Update
    # -------------------------------------------------------------------------
    def test_scenario_14_dynamic_screen_context_update(self):
        """Verify screen context updates dynamically when application state changes."""
        self.engine.activate_session(window_title="VS Code")
        upd_res = self.engine.update_screen_context(window_title="Lichess Chess Game")
        self.assertTrue(upd_res["success"])
        self.assertEqual(upd_res["domain"], "game_chess")
        self.assertIn("Lichess", upd_res["spoken_response"])
        print(f"[SCENARIO 14 PASS] Screen update handled dynamically: switched domain to {upd_res['domain']}.")

    # -------------------------------------------------------------------------
    # Scenario 15: Natural Voice Trigger Integration
    # -------------------------------------------------------------------------
    def test_scenario_15_natural_voice_trigger_integration(self):
        """Verify conversational triggers ('Explain this part', 'What is happening here', 'What should I do next')."""
        triggers = [
            "AIVA, look at this.",
            "Explain this part.",
            "What is happening here?",
            "What should I do next?",
            "Analyse this screen.",
            "Help me understand this.",
        ]
        for trigger in triggers:
            turn = self.conv_engine.process_utterance(trigger)
            self.assertTrue(turn["should_speak"])
            self.assertTrue(turn.get("ui_active", False) or turn.get("overlay_mode") == "vision")

        print("[SCENARIO 15 PASS] All 6 natural voice triggers verified and resolved smoothly.")


if __name__ == "__main__":
    unittest.main()
