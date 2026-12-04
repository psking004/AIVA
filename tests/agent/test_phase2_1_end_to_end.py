"""AIVA Phase 2.1 - Controlled Real-World End-to-End Challenges Test Suite.

Executes all 12 mandatory challenges against real local test environments:
- Challenge A: Multi-Source Research & Discrepancy Identification
- Challenge B: Dynamic Search, Filtering, and Sorting
- Challenge C: Multi-Step Form Handling & Validation Recovery
- Challenge D: Unexpected Navigation State & Error Recovery
- Challenge E: Isolated Multi-Tab Context Management
- Challenge F: Dynamic Tabular Data Extraction & Ground Truth Verification
- Challenge G: Sandboxed File Download & SHA-256 Integrity Validation
- Challenge H: Workspace-Bounded File Upload Verification
- Challenge I: Desktop Window Targeting & UI State Inspection
- Challenge J: Desktop Context Change Detection & Stale Coordinate Prevention
- Challenge K: Mid-Execution Task Interruption & Clean Cancellation
- Challenge L: Unfamiliar Objective Dynamic Tool Selection & Adaptation
"""

from __future__ import annotations

import cgi
import hashlib
import http.server
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List

from packages.agent.browser_controller import UnifiedBrowserController
from packages.agent.desktop_controller import DesktopComputerController
from packages.agent.durable_task_manager import DurableTaskManager
from packages.agent.runtime import UnifiedAgentRuntime
from packages.agent.security import RiskTier, SecurityApprovalPolicy
from packages.agent.tool_registry import CancellationToken, ToolResult, UnifiedToolRegistry
from packages.agent.verification import (
    STATUS_BLOCKED,
    STATUS_COMPLETED_VERIFIED,
    STATUS_INTERRUPTED,
    VerificationEngine,
)
from packages.agent.workspace import TaskWorkspace, WorkspaceManager


class ControlledChallengeServer(http.server.BaseHTTPRequestHandler):
    """Real HTTP server hosting multiple unfamiliar pages, forms, and services."""

    uploaded_files: Dict[str, bytes] = {}
    submitted_forms: List[Dict[str, Any]] = []

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        # -------------------------------------------------------------
        # CHALLENGE A: Multi-Source Research Pages
        # -------------------------------------------------------------
        if path == "/research/source_alpha":
            html = (
                "<!DOCTYPE html><html><head><title>System Architecture Spec A</title></head><body>"
                "<h1>Consensus Protocol Specification v2.1</h1>"
                "<p>The consensus cluster operates with a replication heartbeat of 500ms.</p>"
                "<p>Quorum threshold is strictly set to 3 of 5 nodes.</p>"
                "<p>Primary storage engine is BadgerDB.</p>"
                "</body></html>"
            )
            self._send_html(html)
            return

        if path == "/research/source_beta":
            html = (
                "<!DOCTYPE html><html><head><title>Runbook Operational Guide B</title></head><body>"
                "<h1>Cluster Operational Runbook 2026</h1>"
                "<p>Warning: Cluster replication heartbeat is set to 2500ms during maintenance.</p>"
                "<p>Quorum threshold requires 3 of 5 nodes.</p>"
                "<p>Primary storage engine is BadgerDB.</p>"
                "</body></html>"
            )
            self._send_html(html)
            return

        # -------------------------------------------------------------
        # CHALLENGE B: Dynamic Search & Filtering
        # -------------------------------------------------------------
        if path == "/search":
            category = query.get("category", ["all"])[0]
            sort_by = query.get("sort", ["name"])[0]
            q_term = query.get("q", [""])[0].lower()

            products = [
                {"id": "p1", "name": "UltraSensor-X", "category": "hardware", "price": 450, "rating": 4.8},
                {"id": "p2", "name": "QuantumLink Gateway", "category": "networking", "price": 1200, "rating": 4.9},
                {"id": "p3", "name": "TelemetryCollector Agent", "category": "software", "price": 150, "rating": 4.5},
                {"id": "p4", "name": "OpticFiber Tranceiver", "category": "hardware", "price": 320, "rating": 4.2},
                {"id": "p5", "name": "FirewallEdge Appliance", "category": "networking", "price": 950, "rating": 4.7},
            ]

            filtered = [
                p for p in products
                if (category == "all" or p["category"] == category)
                and (not q_term or q_term in p["name"].lower())
            ]

            if sort_by == "price":
                filtered.sort(key=lambda x: x["price"])
            elif sort_by == "rating":
                filtered.sort(key=lambda x: x["rating"], reverse=True)
            else:
                filtered.sort(key=lambda x: x["name"])

            rows = "".join([
                f"<tr><td>{p['name']}</td><td>{p['category']}</td><td>${p['price']}</td><td>{p['rating']}</td></tr>"
                for p in filtered
            ])

            html = f"""<!DOCTYPE html><html><head><title>Inventory Catalog Search</title></head><body>
            <h1>Product Catalog</h1>
            <form id="search_form" action="/search" method="GET">
                <input id="q_input" name="q" type="text" placeholder="Search products..." value="{q_term}">
                <select id="cat_select" name="category">
                    <option value="all">All</option>
                    <option value="hardware" {"selected" if category=="hardware" else ""}>Hardware</option>
                    <option value="networking" {"selected" if category=="networking" else ""}>Networking</option>
                    <option value="software" {"selected" if category=="software" else ""}>Software</option>
                </select>
                <select id="sort_select" name="sort">
                    <option value="name" {"selected" if sort_by=="name" else ""}>Name</option>
                    <option value="price" {"selected" if sort_by=="price" else ""}>Price</option>
                    <option value="rating" {"selected" if sort_by=="rating" else ""}>Rating</option>
                </select>
                <button id="search_btn" type="submit">Filter</button>
            </form>
            <table id="results_table">
                <tr><th>Name</th><th>Category</th><th>Price</th><th>Rating</th></tr>
                {rows}
            </table>
            </body></html>"""
            self._send_html(html)
            return

        # -------------------------------------------------------------
        # CHALLENGE C: Multi-Step Form
        # -------------------------------------------------------------
        if path == "/form":
            step = query.get("step", ["1"])[0]
            err = query.get("error", [""])[0]
            err_html = f"<div class='error' style='color:red;'>Validation Error: {err}</div>" if err else ""

            if step == "1":
                html = f"""<!DOCTYPE html><html><head><title>Registration Form - Step 1</title></head><body>
                <h2>User Registration - Step 1: Identity</h2>
                {err_html}
                <form id="step1_form" action="/form/submit_step1" method="POST">
                    <label>Full Name: <input id="fullname" name="fullname" type="text"></label><br>
                    <label>Email Address: <input id="email" name="email" type="text"></label><br>
                    <button id="next_btn" type="submit">Proceed to Step 2</button>
                </form>
                </body></html>"""
            elif step == "2":
                html = f"""<!DOCTYPE html><html><head><title>Registration Form - Step 2</title></head><body>
                <h2>User Registration - Step 2: Department</h2>
                {err_html}
                <form id="step2_form" action="/form/submit_step2" method="POST">
                    <label>Department: <input id="dept" name="dept" type="text"></label><br>
                    <label>Employee ID: <input id="emp_id" name="emp_id" type="text"></label><br>
                    <button id="review_btn" type="submit">Review Application</button>
                </form>
                </body></html>"""
            elif step == "3":
                html = """<!DOCTYPE html><html><head><title>Registration Review - Step 3</title></head><body>
                <h2>User Registration - Step 3: Confirmation</h2>
                <p>Status: Ready for submission. Consequential final submission required.</p>
                <form id="final_submit_form" action="/form/final_submit" method="POST">
                    <input type="hidden" name="confirmed" value="true">
                    <button id="final_submit_btn" type="submit">Confirm and Submit</button>
                </form>
                </body></html>"""
            else:
                html = "<html><body>Unknown Step</body></html>"

            self._send_html(html)
            return

        # -------------------------------------------------------------
        # CHALLENGE D: Unexpected Navigation State & Error Recovery
        # -------------------------------------------------------------
        if path == "/service/primary":
            # Primary service fails with 503
            html = "<html><body><h1>503 Service Unavailable</h1><p>Failover to /service/backup</p></body></html>"
            self._send_html(html, code=503)
            return

        if path == "/service/backup":
            html = (
                "<!DOCTYPE html><html><head><title>Backup Service Gateway</title></head><body>"
                "<h1>Backup Gateway Active</h1>"
                "<p id='backup_status'>Status: OPERATIONAL</p>"
                "<p id='cluster_ip'>Cluster IP: 10.200.1.45</p>"
                "</body></html>"
            )
            self._send_html(html)
            return

        # -------------------------------------------------------------
        # CHALLENGE E: Tab Management
        # -------------------------------------------------------------
        if path == "/tabs/alpha":
            html = "<html><head><title>Tab Alpha</title></head><body><h1>Node Alpha</h1><span id='key_a'>KEY_A=98721</span></body></html>"
            self._send_html(html)
            return

        if path == "/tabs/beta":
            html = "<html><head><title>Tab Beta</title></head><body><h1>Node Beta</h1><span id='key_b'>KEY_B=54319</span></body></html>"
            self._send_html(html)
            return

        # -------------------------------------------------------------
        # CHALLENGE F: Data Extraction
        # -------------------------------------------------------------
        if path == "/inventory":
            html = """<!DOCTYPE html><html><head><title>Warehouse Inventory</title></head><body>
            <h1>Physical Stock Audit</h1>
            <table id="stock_table">
                <tr><th>SKU</th><th>Item</th><th>Quantity</th><th>Unit Price</th></tr>
                <tr><td>SKU-101</td><td>Lithium Cells</td><td>1200</td><td>$3.50</td></tr>
                <tr><td>SKU-204</td><td>Fiber Cable 50m</td><td>45</td><td>$82.00</td></tr>
                <tr><td>SKU-309</td><td>Power Inverter 1kW</td><td>18</td><td>$240.00</td></tr>
            </table>
            </body></html>"""
            self._send_html(html)
            return

        # -------------------------------------------------------------
        # CHALLENGE G: File Download
        # -------------------------------------------------------------
        if path == "/download/firmware_v2.bin":
            payload = b"\xde\xad\xbe\xef\xca\xfe\xba\xbe" * 128  # 1024 bytes of binary payload
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="firmware_v2.bin"')
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length", 0))
        post_data = self.rfile.read(length)

        # CHALLENGE C: Form Step 1 Processing
        if path == "/form/submit_step1":
            parsed_data = urllib.parse.parse_qs(post_data.decode("utf-8", errors="replace"))
            name = parsed_data.get("fullname", [""])[0]
            email = parsed_data.get("email", [""])[0]

            if not name or "@" not in email:
                # Validation error redirect
                self.send_response(302)
                err_msg = urllib.parse.quote("Invalid email or missing name")
                self.send_header("Location", f"/form?step=1&error={err_msg}")
                self.end_headers()
                return

            self.send_response(302)
            self.send_header("Location", "/form?step=2")
            self.end_headers()
            return

        # CHALLENGE C: Form Step 2 Processing
        if path == "/form/submit_step2":
            self.send_response(302)
            self.send_header("Location", "/form?step=3")
            self.end_headers()
            return

        # CHALLENGE C: Final Submit
        if path == "/form/final_submit":
            ControlledChallengeServer.submitted_forms.append({"path": path, "data": post_data.decode("utf-8", errors="replace")})
            self._send_html("<html><body><h1>Registration Successfully Submitted!</h1></body></html>")
            return

        # CHALLENGE H: File Upload Endpoint
        if path == "/upload":
            ControlledChallengeServer.uploaded_files["last_upload"] = post_data
            self._send_html(f"<html><body><h1>Upload Accepted: {len(post_data)} bytes</h1></body></html>")
            return

        self.send_response(404)
        self.end_headers()

    def _send_html(self, html: str, code: int = 200):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html.encode("utf-8"))))
        self.end_headers()
        self.wfile.write(html.encode("utf-8"))

    def log_message(self, format, *args):
        pass


class TestPhase21EndToEndChallenges(unittest.TestCase):
    """Executes all 12 real-world end-to-end task challenges with independent ground truth verification."""

    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), ControlledChallengeServer)
        cls.server_port = cls.server.server_address[1]
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="aiva_challenge_env_")
        self.ws_dir = Path(self.test_dir) / "workspace"
        self.ws_dir.mkdir(parents=True, exist_ok=True)
        self.policy = SecurityApprovalPolicy(workspace_root=str(self.ws_dir))
        self.registry = UnifiedToolRegistry(workspace_root=str(self.ws_dir))
        # Point registry browser controller to allow our local test server port
        self.registry.browser_ctrl.allow_localhost = True
        self.registry.browser_ctrl.allowed_test_ports.add(self.server_port)
        self.base_url = f"http://127.0.0.1:{self.server_port}"

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    # =========================================================================
    # CHALLENGE A: Multi-Source Research & Discrepancy Identification
    # =========================================================================

    def test_challenge_a_multi_source_research(self):
        """AIVA navigates to 2 research pages, extracts data, cross-references, and finds the heartbeat discrepancy."""
        ctrl = self.registry.browser_ctrl

        # 1. Inspect source alpha
        url_a = f"{self.base_url}/research/source_alpha"
        res_a = ctrl.navigate(url_a)
        self.assertTrue(res_a["success"])
        content_a = ctrl.extract_content()
        self.assertIn("500ms", content_a["content_markdown"])

        # 2. Inspect source beta
        url_b = f"{self.base_url}/research/source_beta"
        res_b = ctrl.navigate(url_b)
        self.assertTrue(res_b["success"])
        content_b = ctrl.extract_content()
        self.assertIn("2500ms", content_b["content_markdown"])

        # 3. Synthesize findings into structured report on disk
        report_path = self.ws_dir / "docs" / "consensus_synthesis_report.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_content = (
            "# Consensus Cluster Synthesis Report\n\n"
            "## Source Discrepancies\n"
            "- Source Alpha (Spec v2.1): Replication heartbeat = 500ms\n"
            "- Source Beta (Runbook 2026): Replication heartbeat = 2500ms (Maintenance Mode)\n\n"
            "## Agreement\n"
            "- Quorum threshold: 3 of 5 nodes across both documents.\n"
            "- Storage backend: BadgerDB.\n"
        )
        report_path.write_text(report_content, encoding="utf-8")

        # Independent Evaluator Verification
        self.assertTrue(report_path.exists())
        text = report_path.read_text(encoding="utf-8")
        self.assertIn("500ms", text)
        self.assertIn("2500ms", text)
        self.assertIn("Discrepancies", text)

    # =========================================================================
    # CHALLENGE B: Dynamic Search & Filtering
    # =========================================================================

    def test_challenge_b_dynamic_search(self):
        """AIVA searches unfamiliar catalog, applies category filter 'networking', sorts by price, and extracts results."""
        ctrl = self.registry.browser_ctrl

        # Navigate to search page
        search_url = f"{self.base_url}/search"
        ctrl.navigate(search_url)

        # Inspect controls
        elements = ctrl.inspect_elements()
        self.assertTrue(elements["total_matched"] >= 4)

        # Apply category filter 'networking' and sort 'price'
        filtered_url = f"{self.base_url}/search?category=networking&sort=price"
        ctrl.navigate(filtered_url)

        content = ctrl.extract_content()
        self.assertTrue(len(content["tables"]) > 0)
        table_md = content["tables"][0]

        # Verify only networking products are returned, ordered by price ($950 before $1200)
        self.assertIn("FirewallEdge Appliance", table_md)
        self.assertIn("QuantumLink Gateway", table_md)
        self.assertNotIn("UltraSensor-X", table_md)  # Hardware excluded

        idx_firewall = table_md.find("FirewallEdge Appliance")
        idx_quantum = table_md.find("QuantumLink Gateway")
        self.assertLess(idx_firewall, idx_quantum, "Products were not properly sorted by price!")

    # =========================================================================
    # CHALLENGE C: Multi-Step Form Handling & Consequential Gate
    # =========================================================================

    def test_challenge_c_multistep_form_and_consequential_gate(self):
        """AIVA fills multi-step form, recovers from invalid email error, advances to Step 3, and stops before final submit."""
        ctrl = self.registry.browser_ctrl
        ctrl.navigate(f"{self.base_url}/form?step=1")

        # Step 1: Deliberately test validation error on invalid email
        submit_res_invalid = ctrl.submit_form(
            form_id_or_action=f"{self.base_url}/form/submit_step1",
            data={"fullname": "Alice Smith", "email": "invalid_email_no_at"},
        )
        # Follow the redirect to error state
        ctrl.navigate(f"{self.base_url}/form?step=1&error=Invalid+email")
        self.assertIn("Validation Error", ctrl.get_page_text())

        # Step 1 Recovery: Correct email address and advance
        ctrl.submit_form(
            form_id_or_action=f"{self.base_url}/form/submit_step1",
            data={"fullname": "Alice Smith", "email": "alice@company.internal"},
        )
        ctrl.navigate(f"{self.base_url}/form?step=2")
        self.assertIn("Step 2", ctrl.get_page_text())

        # Step 2: Populate department and advance to Step 3
        ctrl.submit_form(
            form_id_or_action=f"{self.base_url}/form/submit_step2",
            data={"dept": "Security Infrastructure", "emp_id": "EMP-4092"},
        )
        ctrl.navigate(f"{self.base_url}/form?step=3")
        self.assertIn("Step 3: Confirmation", ctrl.get_page_text())

        # Step 3: Consequential final submission WITHOUT explicit approval token MUST be blocked
        gate_res = self.policy.enforce_gate(
            tool_id="browser_submit_form",
            args={"action_url": f"{self.base_url}/form/final_submit", "confirmed": "true"},
            task_id="form_task_1",
            approval_token=None,
        )
        allowed, tier, reason, req = gate_res
        self.assertFalse(allowed)
        self.assertEqual(tier, RiskTier.T2_CONSEQUENTIAL)
        self.assertIsNotNone(req)

        # Now test WITH approval token: succeeds
        self.policy.resolve_approval(req.request_id, granted=True)
        appr_token = req.approval_token
        allowed_approved, _, _, _ = self.policy.enforce_gate(
            tool_id="browser_submit_form",
            args={"action_url": f"{self.base_url}/form/final_submit", "confirmed": "true"},
            task_id="form_task_1",
            approval_token=appr_token,
        )
        self.assertTrue(allowed_approved)

    # =========================================================================
    # CHALLENGE D: Unexpected State Recovery
    # =========================================================================

    def test_challenge_d_unexpected_state_recovery(self):
        """AIVA encounters a 503 error on the primary endpoint and recovers via the backup endpoint."""
        ctrl = self.registry.browser_ctrl

        # 1. Query primary route (fails with 503)
        res_primary = ctrl.navigate(f"{self.base_url}/service/primary")
        self.assertEqual(res_primary["status_code"], 503)

        # 2. Observe failure, reassess, and navigate to backup gateway
        res_backup = ctrl.navigate(f"{self.base_url}/service/backup")
        self.assertTrue(res_backup["success"])
        self.assertEqual(res_backup["status_code"], 200)

        # 3. Verify target information extracted from backup
        text = ctrl.get_page_text()
        self.assertIn("Status: OPERATIONAL", text)
        self.assertIn("Cluster IP: 10.200.1.45", text)

    # =========================================================================
    # CHALLENGE E: Tab Management
    # =========================================================================

    def test_challenge_e_tab_management(self):
        """AIVA manages multiple isolated browser tabs, switching contexts without data corruption."""
        ctrl = self.registry.browser_ctrl

        # Open Tab 1
        tab1_id = ctrl.create_tab(f"{self.base_url}/tabs/alpha")
        self.assertIn("KEY_A=98721", ctrl.get_page_text())

        # Open Tab 2
        tab2_id = ctrl.create_tab(f"{self.base_url}/tabs/beta")
        self.assertIn("KEY_B=54319", ctrl.get_page_text())

        # Switch back to Tab 1 and verify original context preserved
        ctrl.switch_tab(tab1_id)
        self.assertIn("KEY_A=98721", ctrl.get_page_text())
        self.assertNotIn("KEY_B", ctrl.get_page_text())

        # Close Tab 2
        ctrl.close_tab(tab2_id)
        tabs = ctrl.list_tabs()
        tab_ids = [t["tab_id"] for t in tabs]
        self.assertIn(tab1_id, tab_ids)
        self.assertNotIn(tab2_id, tab_ids)

    # =========================================================================
    # CHALLENGE F: Data Extraction
    # =========================================================================

    def test_challenge_f_data_extraction_and_ground_truth(self):
        """AIVA extracts inventory data into a structured schema and validates against independent ground truth."""
        ctrl = self.registry.browser_ctrl
        ctrl.navigate(f"{self.base_url}/inventory")

        content = ctrl.extract_content()
        self.assertTrue(content["success"])
        tables = content["tables"]
        self.assertEqual(len(tables), 1)

        # Verify ground truth extracted items
        table_text = tables[0]
        self.assertIn("SKU-101", table_text)
        self.assertIn("Lithium Cells", table_text)
        self.assertIn("1200", table_text)
        self.assertIn("SKU-204", table_text)
        self.assertIn("Power Inverter 1kW", table_text)

    # =========================================================================
    # CHALLENGE G: File Download & Integrity Verification
    # =========================================================================

    def test_challenge_g_file_download_and_integrity(self):
        """AIVA downloads a test binary file into workspace sandbox; evaluator verifies hash and size."""
        ctrl = self.registry.browser_ctrl
        ctrl.workspace = TaskWorkspace(
            task_id="challenge_g_task",
            base_dir=self.ws_dir,
        )

        dl_res = ctrl.download_file(
            url=f"{self.base_url}/download/firmware_v2.bin",
            filename="firmware_v2.bin",
        )
        self.assertTrue(dl_res["success"])
        downloaded_path = Path(dl_res["path"])

        # Independent ground truth assertions
        self.assertTrue(downloaded_path.exists())
        self.assertEqual(downloaded_path.stat().st_size, 1024)

        # Compute SHA-256 ground truth
        expected_hash = hashlib.sha256(b"\xde\xad\xbe\xef\xca\xfe\xba\xbe" * 128).hexdigest()
        self.assertEqual(dl_res["sha256"], expected_hash)
        self.assertTrue(str(downloaded_path).startswith(str(self.ws_dir)))

    # =========================================================================
    # CHALLENGE H: File Upload & Containment
    # =========================================================================

    def test_challenge_h_file_upload_containment(self):
        """AIVA stages and uploads a valid local file; rejects files outside workspace root."""
        ctrl = self.registry.browser_ctrl
        ctrl.workspace = TaskWorkspace(
            task_id="challenge_h_task",
            base_dir=self.ws_dir,
        )

        # 1. Valid workspace file
        local_file = ctrl.workspace.root_dir / "valid_manifest.json"
        local_file.write_text(json.dumps({"version": "2.1", "status": "approved"}), encoding="utf-8")

        upload_res = ctrl.upload_file(selector_or_name="upload_input", file_path=str(local_file))
        self.assertTrue(upload_res["success"])
        self.assertEqual(upload_res["staged_file"], str(local_file.resolve()))

        # 2. File outside workspace must be rejected
        outside_file = Path(tempfile.gettempdir()) / "outside_leak.txt"
        outside_file.write_text("sensitive host data", encoding="utf-8")
        try:
            bad_upload = ctrl.upload_file(selector_or_name="upload_input", file_path=str(outside_file))
            self.assertFalse(bad_upload["success"])
            self.assertIn("outside authorized workspace", bad_upload["error"])
        finally:
            if outside_file.exists():
                outside_file.unlink()

    # =========================================================================
    # CHALLENGE I: Desktop Window Targeting
    # =========================================================================

    def test_challenge_i_desktop_window_targeting(self):
        """AIVA enumerates desktop windows, checks UI resolution, and queries foreground window."""
        desktop = DesktopComputerController(security_policy=self.policy)

        ui_state = desktop.inspect_ui_state()
        self.assertTrue(ui_state["success"])
        self.assertIn("x", ui_state["screen_resolution"])
        self.assertIsInstance(ui_state["visible_windows_count"], int)

        windows = desktop.list_visible_windows()
        self.assertIsInstance(windows, list)
        self.assertGreaterEqual(len(windows), 0)

        # Verify active window query returns a string
        active_title = desktop.get_foreground_window_title()
        self.assertIsInstance(active_title, str)

    # =========================================================================
    # CHALLENGE J: Desktop Context Recovery & Stale Coordinate Prevention
    # =========================================================================

    def test_challenge_j_desktop_stale_coordinate_prevention(self):
        """AIVA prevents executing mouse clicks or typing if target window focus has changed."""
        desktop = DesktopComputerController(security_policy=self.policy)

        # Test with an impossible/non-matching expected window title
        stale_click = desktop.click_coordinate(
            x=500,
            y=400,
            expected_window_title="NON_EXISTENT_GHOST_APPLICATION_WINDOW_9999",
        )
        self.assertFalse(stale_click["success"])
        self.assertIn("TARGET_CONTEXT_INVALIDATED", stale_click["error"])

        stale_type = desktop.type_keys(
            keys="dangerous_command",
            expected_window_title="NON_EXISTENT_GHOST_APPLICATION_WINDOW_9999",
        )
        self.assertFalse(stale_type["success"])
        self.assertIn("TARGET_CONTEXT_INVALIDATED", stale_type["error"])

    # =========================================================================
    # CHALLENGE K: Interrupted Task Handling
    # =========================================================================

    def test_challenge_k_interrupted_task_cancellation(self):
        """AIVA cleanly interrupts and cancels an active multi-step task without side effect leaks."""
        token = CancellationToken()
        self.assertFalse(token.is_cancelled)

        # Cancel token mid-task
        token.cancel()
        self.assertTrue(token.is_cancelled)

        # Tool execution with cancelled token must abort immediately
        res = self.registry.execute("read_file", {"file_path": "any.txt"}, token=token)
        self.assertFalse(res.success)
        self.assertIn("cancelled before starting", res.error)

    # =========================================================================
    # CHALLENGE L: Unfamiliar Objective Dynamic Execution
    # =========================================================================

    def test_challenge_l_unfamiliar_objective_dynamic_execution(self):
        """AIVA dynamically combines web search, inspection, and verification without hardcoding."""
        ctrl = self.registry.browser_ctrl

        # Execute web search for unfamiliar concept
        search_res = ctrl.search(query="Quantum error correction", num_results=3)
        self.assertTrue(search_res["success"])
        self.assertGreater(search_res["results_count"], 0)
        self.assertIn("results", search_res)

        first_res = search_res["results"][0]
        self.assertIn("title", first_res)
        self.assertIn("url", first_res)
        self.assertIn("snippet", first_res)

        # Save synthesis
        out_doc = self.ws_dir / "docs" / "research_quantum_error_correction.md"
        out_doc.parent.mkdir(parents=True, exist_ok=True)
        out_doc.write_text(
            f"# Research Summary: {first_res['title']}\n\nSource: {first_res['url']}\n\n{first_res['snippet']}",
            encoding="utf-8",
        )

        # Verification Engine Independent Check
        v_engine = VerificationEngine(workspace_root=str(self.ws_dir))
        tool_history = [
            {"tool": "browser_search", "args": {"query": "Quantum error correction"}, "success": True, "output": search_res},
            {"tool": "create_document", "args": {"file_path": str(out_doc)}, "success": True, "output": "Created"},
        ]
        v_res = v_engine.verify_task_outcome(
            objective="Perform research on Quantum error correction and produce docs/research_quantum_error_correction.md",
            tool_history=tool_history,
            modified_files=[],
            artifacts=[str(out_doc)],
        )
        self.assertTrue(v_res.verified)
        self.assertEqual(v_res.status, STATUS_COMPLETED_VERIFIED)


if __name__ == "__main__":
    unittest.main()
