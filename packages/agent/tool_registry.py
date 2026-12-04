"""AIVA Unified Tool Registry.

Provides industrial-grade tool management with typed schemas, parameter validation,
permission boundaries, timeout enforcement, output verification, cancellation tokens,
and execution logging.
"""

from __future__ import annotations

import inspect
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Type

from packages.agent.browser_controller import UnifiedBrowserController
from packages.agent.desktop_controller import DesktopComputerController
from packages.agent.security import RiskTier, SecurityApprovalPolicy
from packages.agent.workspace import WorkspaceManager
from packages.tools.browser_tool import BrowserTool
from packages.tools.code_engine import CodeEngine
from packages.tools.desktop_tool import DesktopTool
from packages.tools.document_engine import DocumentEngine
from packages.tools.research_engine import ResearchEngine

logger = logging.getLogger("UnifiedToolRegistry")


@dataclass
class ToolParameter:
    name: str
    type: str  # "string", "number", "boolean", "array", "object"
    description: str
    required: bool = True
    default: Any = None


@dataclass
class ToolResult:
    tool_id: str
    success: bool
    output: Any
    error: Optional[str] = None
    duration_ms: float = 0.0
    artifacts: List[str] = field(default_factory=list)
    stdout: Optional[str] = None
    stderr: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ToolDefinition:
    id: str
    name: str
    description: str
    parameters: List[ToolParameter]
    handler: Callable[..., Any]
    requires_permission: bool = False
    timeout_sec: int = 30
    validator: Optional[Callable[[Any], bool]] = None

    def get_schema(self) -> Dict[str, Any]:
        properties = {}
        required = []
        for p in self.parameters:
            properties[p.name] = {
                "type": p.type,
                "description": p.description,
            }
            if p.default is not None:
                properties[p.name]["default"] = p.default
            if p.required:
                required.append(p.name)

        return {
            "name": self.id,
            "description": self.description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
            "requires_permission": self.requires_permission,
        }


class CancellationToken:
    """Thread-safe cancellation token for interrupting long-running tools."""

    def __init__(self):
        self._cancelled = False
        self._lock = threading.Lock()

    def cancel(self):
        with self._lock:
            self._cancelled = True

    @property
    def is_cancelled(self) -> bool:
        with self._lock:
            return self._cancelled


class UnifiedToolRegistry:
    """Master tool registry providing typed tool registration, validation, and safe execution."""

    def __init__(self, workspace_root: Optional[str] = None):
        self.workspace_root = Path(workspace_root or r"C:\Users\bhara\AIVA").resolve()
        self._tools: Dict[str, ToolDefinition] = {}
        self._execution_logs: List[Dict[str, Any]] = []
        self._lock = threading.Lock()

        # Instantiate underlying engines
        self.code_engine = CodeEngine(workspace_root=str(self.workspace_root))
        self.desktop_tool = DesktopTool(workspace_root=str(self.workspace_root))
        self.doc_engine = DocumentEngine(workspace_root=str(self.workspace_root))
        self.research_engine = ResearchEngine()
        self.browser_tool = BrowserTool()

        # Computer use and workspace controllers
        self.security_policy = SecurityApprovalPolicy()
        self.workspace_mgr = WorkspaceManager()
        self.browser_ctrl = UnifiedBrowserController(security_policy=self.security_policy)
        self.desktop_ctrl = DesktopComputerController(security_policy=self.security_policy)

        # Register standard real tools
        self._register_default_tools()

    def register_tool(self, tool_def: ToolDefinition) -> None:
        """Registers a tool with validation."""
        with self._lock:
            self._tools[tool_def.id] = tool_def
        logger.debug(f"Registered tool: {tool_def.id}")

    def get_tool(self, tool_id: str) -> Optional[ToolDefinition]:
        with self._lock:
            return self._tools.get(tool_id)

    def list_tools(self) -> List[Dict[str, Any]]:
        """Returns schemas of all registered tools for LLM prompting."""
        with self._lock:
            return [t.get_schema() for t in self._tools.values()]

    def execute(
        self,
        tool_id: str,
        args: Dict[str, Any],
        token: Optional[CancellationToken] = None,
        approval_granted: bool = False,
        task_id: str = "",
        approval_token: Optional[str] = None,
    ) -> ToolResult:
        """Safely executes a registered tool with argument validation, timeout, and verification."""
        start_t = time.time()

        if token and token.is_cancelled:
            return ToolResult(
                tool_id=tool_id,
                success=False,
                output=None,
                error="Execution cancelled before starting",
                duration_ms=0.0,
            )

        # Tool alias normalization for LLMs
        alias_map = {
            "execute_code": "execute_command",
            "run_code": "execute_command",
            "run_script": "execute_command",
            "run_python": "execute_command",
            "run_test": "run_tests",
            "test": "run_tests",
            "write_file": "edit_file",
            "modify_file": "edit_file",
            "read": "read_file",
            "view_file": "read_file",
            "search": "search_code",
            "grep": "search_code",
            "browser_navigate": "browser_open",
            "navigate": "browser_open",
            "open_url": "browser_open",
            "search_web": "browser_search",
            "web_search": "browser_search",
            "click_element": "browser_click",
            "fill_form": "browser_type",
            "screenshot": "desktop_inspect_screen",
            "list_windows": "desktop_list_windows",
        }
        if tool_id in alias_map:
            mapped_id = alias_map[tool_id]
            if mapped_id == "execute_command" and "file_path" in args and "command" not in args:
                args = {"command": f"{sys.executable} {args['file_path']}"}
            tool_id = mapped_id

        # Intelligent Test Runner Detection & Fallback:
        # If pytest is requested but not installed in the Python environment, automatically map to python -m unittest
        if tool_id == "execute_command":
            cmd = args.get("command", "")
            if "pytest" in cmd:
                if not shutil.which("pytest"):
                    py_match = re.search(r"(?:python\s+-m\s+)?pytest\s+([^\s]+)", cmd)
                    if py_match:
                        target_test = py_match.group(1).replace("\\", "/")
                        args["command"] = f"{sys.executable} -m unittest {target_test}"
                        logger.info(f"[TOOL REGISTRY] Pytest not installed; mapped command to: {args['command']}")
        elif tool_id == "run_tests":
            tcmd = args.get("test_command", "")
            if "pytest" in tcmd:
                if not shutil.which("pytest"):
                    py_match = re.search(r"(?:python\s+-m\s+)?pytest\s+([^\s]+)", tcmd)
                    if py_match:
                        target_test = py_match.group(1).replace("\\", "/")
                        args["test_command"] = f"{sys.executable} -m unittest {target_test}"
                        logger.info(f"[TOOL REGISTRY] Pytest not installed; mapped run_tests to: {args['test_command']}")

        tool = self.get_tool(tool_id)
        if not tool:
            return ToolResult(
                tool_id=tool_id,
                success=False,
                output=None,
                error=f"Tool '{tool_id}' is not registered in the runtime registry",
                duration_ms=0.0,
            )

        # -------------------------------------------------------------
        # P0: CENTRALIZED EXECUTION SECURITY GATE
        # Intercepts every tool execution before side effects can occur
        # -------------------------------------------------------------
        allowed, tier, gate_reason, pending_req = self.security_policy.enforce_gate(
            tool_id=tool_id,
            args=args,
            task_id=task_id,
            approval_token=approval_token,
        )

        if not allowed:
            # If explicit interactive approval was pre-granted by a trusted user callback without a token
            if approval_granted and tier == RiskTier.T2_CONSEQUENTIAL:
                logger.info(f"[SECURITY GATE - INTERACTIVE] Action '{tool_id}' approved via trusted interactive callback")
            else:
                req_id = pending_req.request_id if pending_req else "NONE"
                logger.warning(f"[SECURITY GATE - BLOCKED] Tool '{tool_id}' blocked ({tier.value}): {gate_reason} [Req: {req_id}]")
                return ToolResult(
                    tool_id=tool_id,
                    success=False,
                    output={"security_request": pending_req.to_dict() if pending_req else None, "risk_tier": tier.value},
                    error=f"SECURITY_GATE_BLOCKED ({tier.value}): {gate_reason}",
                    duration_ms=round((time.time() - start_t) * 1000, 2),
                )

        # Validate required arguments
        for param in tool.parameters:
            if param.required and param.name not in args and param.default is None:
                return ToolResult(
                    tool_id=tool_id,
                    success=False,
                    output=None,
                    error=f"Missing required parameter '{param.name}' for tool '{tool_id}'",
                    duration_ms=0.0,
                )
            if param.name not in args and param.default is not None:
                args[param.name] = param.default

        # Execute handler with timeout monitoring
        exec_thread_res: Dict[str, Any] = {}

        def _target():
            try:
                import inspect
                call_args = dict(args)
                try:
                    sig = inspect.signature(tool.handler)
                    if "task_id" in sig.parameters and "task_id" not in call_args:
                        call_args["task_id"] = task_id
                except Exception:
                    pass
                raw = tool.handler(**call_args)
                exec_thread_res["raw"] = raw
                exec_thread_res["exception"] = None
            except Exception as e:
                exec_thread_res["raw"] = None
                exec_thread_res["exception"] = e

        t = threading.Thread(target=_target, daemon=True)
        t.start()
        t.join(timeout=tool.timeout_sec)

        dur_ms = round((time.time() - start_t) * 1000, 2)

        if t.is_alive():
            return ToolResult(
                tool_id=tool_id,
                success=False,
                output=None,
                error=f"Tool execution timed out after {tool.timeout_sec}s",
                duration_ms=dur_ms,
            )

        if token and token.is_cancelled:
            return ToolResult(
                tool_id=tool_id,
                success=False,
                output=None,
                error="Execution cancelled by user",
                duration_ms=dur_ms,
            )

        exc = exec_thread_res.get("exception")
        if exc:
            return ToolResult(
                tool_id=tool_id,
                success=False,
                output=None,
                error=str(exc),
                duration_ms=dur_ms,
            )

        raw_output = exec_thread_res.get("raw")

        # Extract stdout, stderr, and artifacts if present in dict
        stdout = None
        stderr = None
        artifacts = []
        is_success = True

        if isinstance(raw_output, dict):
            if "success" in raw_output:
                is_success = bool(raw_output["success"])
            stdout = raw_output.get("stdout")
            stderr = raw_output.get("stderr") or raw_output.get("error")
            if "path" in raw_output and os.path.exists(str(raw_output["path"])):
                artifacts.append(str(raw_output["path"]))
            elif "file" in raw_output:
                cand = (self.workspace_root / raw_output["file"]).resolve()
                if cand.exists():
                    artifacts.append(str(cand))

        # Output validation
        if tool.validator:
            try:
                valid = tool.validator(raw_output)
                if not valid:
                    is_success = False
                    stderr = (stderr or "") + " [Validation failed: output did not meet acceptance criteria]"
            except Exception as ve:
                is_success = False
                stderr = f"Validator exception: {ve}"

        res = ToolResult(
            tool_id=tool_id,
            success=is_success,
            output=raw_output,
            error=stderr if not is_success else None,
            duration_ms=dur_ms,
            artifacts=artifacts,
            stdout=stdout,
            stderr=stderr,
        )

        # Log execution
        with self._lock:
            self._execution_logs.append({
                "timestamp": time.time(),
                "tool_id": tool_id,
                "args": args,
                "success": is_success,
                "duration_ms": dur_ms,
                "artifacts": artifacts,
            })

        return res

    def get_execution_logs(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._execution_logs)

    # -------------------------------------------------------------------------
    # Default Real Tool Implementations
    # -------------------------------------------------------------------------
    def _register_default_tools(self) -> None:
        """Registers real, working tools."""

        # 1. Research Topic Tool (Wikipedia & Web Knowledge)
        self.register_tool(
            ToolDefinition(
                id="research_topic",
                name="Research Technical Topic",
                description="Researches a technical or factual subject using Wikipedia REST API and verified sources, returning cited content.",
                parameters=[
                    ToolParameter("topic", "string", "The topic or query to research"),
                ],
                handler=lambda topic: self.research_engine.research_topic(topic),
                timeout_sec=15,
                validator=lambda res: isinstance(res, dict) and bool(res.get("synthesized_findings")),
            )
        )

        # 2. Browse URL Tool
        self.register_tool(
            ToolDefinition(
                id="browse_url",
                name="Browse Web URL",
                description="Navigates to a web URL, fetches HTML document, extracts clean text and hyperlinks.",
                parameters=[
                    ToolParameter("url", "string", "Full HTTP/HTTPS URL to navigate"),
                ],
                handler=lambda url: self.browser_tool.navigate(url),
                timeout_sec=15,
                validator=lambda res: isinstance(res, dict) and res.get("status_code", -1) == 200,
            )
        )

        # 3. Read File Tool
        self.register_tool(
            ToolDefinition(
                id="read_file",
                name="Read Workspace File",
                description="Reads content of a file within the workspace with line-range support.",
                parameters=[
                    ToolParameter("file_path", "string", "Relative path to the workspace file"),
                    ToolParameter("start_line", "number", "Line number to start reading from (1-indexed)", required=False, default=1),
                    ToolParameter("end_line", "number", "Line number to stop reading (inclusive)", required=False, default=None),
                ],
                handler=lambda file_path, start_line=1, end_line=None: self.code_engine.read_file(file_path, int(start_line), end_line if end_line is None else int(end_line)),
                timeout_sec=10,
                validator=lambda res: isinstance(res, dict) and res.get("success", False),
            )
        )

        # 4. Search Code Tool
        self.register_tool(
            ToolDefinition(
                id="search_code",
                name="Search Codebase",
                description="Searches workspace files for a specific text string or symbol pattern.",
                parameters=[
                    ToolParameter("pattern", "string", "Text or symbol to search for"),
                    ToolParameter("file_ext", "string", "File extension to filter (e.g. .py, .ts)", required=False, default=".py"),
                    ToolParameter("max_results", "number", "Maximum number of matches to return", required=False, default=20),
                ],
                handler=lambda pattern, file_ext=".py", max_results=20: self.code_engine.search_code(pattern, file_ext, int(max_results)),
                timeout_sec=15,
            )
        )

        # 5. Edit File Tool (Atomic with AST syntax check and pre-modification snapshot)
        self.register_tool(
            ToolDefinition(
                id="edit_file",
                name="Edit Workspace File",
                description="Atomically creates or edits a file in the workspace, validating Python AST syntax first, creating pre-modification snapshot backup, and generating diff.",
                parameters=[
                    ToolParameter("file_path", "string", "Relative path of file to create or edit"),
                    ToolParameter("content", "string", "New file content to write"),
                ],
                handler=lambda file_path, content, task_id="": self.code_engine.apply_edit(file_path, content, validate_first=True, task_id=task_id),
                requires_permission=False,
                timeout_sec=10,
                validator=lambda res: isinstance(res, dict) and res.get("success", False),
            )
        )

        # 5b. Rollback Task Modifications Tool (SEC-09)
        self.register_tool(
            ToolDefinition(
                id="rollback_task",
                name="Rollback Task Modifications",
                description="Restores all workspace files modified during a task to their exact pre-task snapshot backups.",
                parameters=[
                    ToolParameter("target_task_id", "string", "Task ID whose modifications should be rolled back", required=False, default=""),
                ],
                handler=lambda target_task_id="", task_id="": self.code_engine.rollback_task(target_task_id or task_id),
                requires_permission=False,
                timeout_sec=10,
                validator=lambda res: isinstance(res, dict) and res.get("success", False),
            )
        )

        # 6. Execute Shell Command Tool
        self.register_tool(
            ToolDefinition(
                id="execute_command",
                name="Execute Shell Command",
                description="Executes a safe PowerShell command inside the workspace directory, capturing stdout, stderr, and exit code.",
                parameters=[
                    ToolParameter("command", "string", "The command to run in the workspace"),
                    ToolParameter("timeout_sec", "number", "Command timeout in seconds", required=False, default=30),
                ],
                handler=lambda command, timeout_sec=30: self.desktop_tool.execute_command(command, timeout=int(timeout_sec)),
                requires_permission=False,
                timeout_sec=40,
            )
        )

        # 7. Run Tests Tool
        self.register_tool(
            ToolDefinition(
                id="run_tests",
                name="Run Test Suite",
                description="Executes an automated test command (e.g. pytest, unittest) and inspects test output and return code.",
                parameters=[
                    ToolParameter("test_command", "string", "Test runner command (e.g. 'python -m unittest tests/test_math.py')"),
                ],
                handler=lambda test_command: self.code_engine.run_tests(test_command),
                timeout_sec=60,
            )
        )

        # 8. Create Document Tool
        self.register_tool(
            ToolDefinition(
                id="create_document",
                name="Create Markdown Document",
                description="Generates a structured markdown document or report and verifies the file exists on disk.",
                parameters=[
                    ToolParameter("file_path", "string", "Relative path for the document (e.g. docs/summary.md)"),
                    ToolParameter("title", "string", "Document title", required=False, default="Report"),
                    ToolParameter("sections", "object", "Dictionary of section headers and body markdown text, or list/text", required=False, default=None),
                    ToolParameter("content", "string", "Raw Markdown content text if sections are not used", required=False, default=""),
                ],
                handler=lambda file_path, title="Report", sections=None, content="": self.doc_engine.generate_markdown_report(
                    file_path=file_path, title=title, sections=sections, content=content
                ),
                timeout_sec=10,
                validator=lambda res: isinstance(res, dict) and res.get("success", False) and os.path.exists(res.get("path", "")),
            )
        )

        # 9. Get System Information Tool
        self.register_tool(
            ToolDefinition(
                id="get_system_info",
                name="Get System Information",
                description="Returns real OS version, hostname, CPU architecture, working directory, and active listening ports.",
                parameters=[],
                handler=lambda *a, **kw: {
                    "hostname": platform.node(),
                    "os": platform.platform(),
                    "system": platform.system(),
                    "release": platform.release(),
                    "processor": platform.processor(),
                    "workspace": str(self.workspace_root),
                    "timestamp": time.time(),
                },
                timeout_sec=5,
            )
        )

        # 10. Autonomous Browser Navigation
        self.register_tool(
            ToolDefinition(
                id="browser_open",
                name="Autonomous Browser Open & Navigate",
                description="Navigates to a web page, parses accessibility elements (forms, links, buttons), and extracts clean text.",
                parameters=[
                    ToolParameter("url", "string", "Target URL to open"),
                ],
                handler=lambda url: self.browser_ctrl.navigate(url),
                timeout_sec=20,
            )
        )

        # 11. Autonomous Browser Click
        self.register_tool(
            ToolDefinition(
                id="browser_click",
                name="Autonomous Browser Click",
                description="Clicks an interactive element, link, or button on the active browser page.",
                parameters=[
                    ToolParameter("selector_or_name", "string", "CSS selector, element ID, or visible text of element"),
                ],
                handler=lambda selector_or_name: self.browser_ctrl.click(selector_or_name),
                timeout_sec=15,
            )
        )

        # 12. Autonomous Browser Type
        self.register_tool(
            ToolDefinition(
                id="browser_type",
                name="Autonomous Browser Type",
                description="Enters text into an input or textarea element on the active web page.",
                parameters=[
                    ToolParameter("selector_or_name", "string", "CSS selector, element ID, or name of input"),
                    ToolParameter("text", "string", "Text string to enter"),
                ],
                handler=lambda selector_or_name, text: self.browser_ctrl.type_text(selector_or_name, text),
                timeout_sec=10,
            )
        )

        # 13. Autonomous Browser Download
        self.register_tool(
            ToolDefinition(
                id="browser_download",
                name="Autonomous Browser File Download",
                description="Downloads a file from a URL safely into the task workspace downloads directory.",
                parameters=[
                    ToolParameter("url", "string", "URL of file to download"),
                    ToolParameter("filename", "string", "Optional target filename", required=False),
                ],
                handler=lambda url, filename=None: self.browser_ctrl.download_file(url, filename),
                timeout_sec=30,
            )
        )

        # 14. Desktop Screen Inspection
        self.register_tool(
            ToolDefinition(
                id="desktop_inspect_screen",
                name="Desktop Screen Inspection",
                description="Takes a real screenshot of the physical desktop display for visual inspection.",
                parameters=[
                    ToolParameter("output_filename", "string", "Filename for screenshot", required=False),
                ],
                handler=lambda output_filename=None: self.desktop_ctrl.capture_screen(output_filename),
                timeout_sec=10,
            )
        )

        # 15. Desktop List Windows
        self.register_tool(
            ToolDefinition(
                id="desktop_list_windows",
                name="Desktop List Visible Windows",
                description="Lists all visible running desktop applications with titles, bounds, and active focus status.",
                parameters=[],
                handler=lambda: {"windows": self.desktop_ctrl.list_visible_windows()},
                timeout_sec=10,
            )
        )

        # 16. Desktop Inspect Project Structure
        self.register_tool(
            ToolDefinition(
                id="desktop_inspect_project",
                name="Inspect Project Structure",
                description="Recursively scans a development project directory, returning tree structure, file count, and key manifests.",
                parameters=[
                    ToolParameter("project_path", "string", "Path to project directory"),
                    ToolParameter("max_depth", "number", "Maximum recursion depth", required=False, default=3),
                ],
                handler=lambda project_path, max_depth=3: self.desktop_ctrl.inspect_project_structure(project_path, int(max_depth)),
                timeout_sec=15,
            )
        )

        # 17. Desktop Modify and Run Tests
        self.register_tool(
            ToolDefinition(
                id="desktop_modify_and_test",
                name="Modify File and Execute Tests",
                description="Applies verified code edits to a file and executes unit tests to observe outcomes.",
                parameters=[
                    ToolParameter("file_path", "string", "File to modify"),
                    ToolParameter("content", "string", "New file content"),
                    ToolParameter("test_command", "string", "Test command to execute"),
                    ToolParameter("cwd", "string", "Working directory for test", required=False),
                ],
                handler=lambda file_path, content, test_command, cwd=None: self.desktop_ctrl.modify_and_run_tests(file_path, content, test_command, cwd),
                timeout_sec=40,
            )
        )

        # =====================================================================
        # PHASE 2: ADVANCED BROWSER AUTOMATION TOOLS
        # =====================================================================

        # 18. Browser Page Info & Security State
        self.register_tool(
            ToolDefinition(
                id="browser_get_page_info",
                name="Get Web Page Info & Security State",
                description="Returns URL, page title, status code, interactive elements count, forms count, and untrusted content provenance.",
                parameters=[
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda tab_id=None: self.browser_ctrl.get_page_info(tab_id),
                timeout_sec=10,
            )
        )

        # 19. Browser Semantic Content & Table Extraction
        self.register_tool(
            ToolDefinition(
                id="browser_extract_content",
                name="Extract Web Content in Markdown",
                description="Extracts structured semantic content: headings, paragraphs, tables (in Markdown), and links with prompt-injection defense tags.",
                parameters=[
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda tab_id=None: self.browser_ctrl.extract_content(tab_id),
                timeout_sec=15,
            )
        )

        # 20. Browser Inspect Interactive Elements
        self.register_tool(
            ToolDefinition(
                id="browser_inspect_elements",
                name="Inspect Web Elements",
                description="Filters and inspects interactive buttons, inputs, links, and forms matching role, tag, or text query.",
                parameters=[
                    ToolParameter("role", "string", "Optional accessibility role (e.g. button, link, input)", required=False),
                    ToolParameter("tag", "string", "Optional HTML tag (e.g. button, a, input, select)", required=False),
                    ToolParameter("query", "string", "Optional text search query to match element name or selector", required=False),
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda role=None, tag=None, query=None, tab_id=None: self.browser_ctrl.inspect_elements(role, tag, query, tab_id),
                timeout_sec=10,
            )
        )

        # 21. Browser Summarize Page
        self.register_tool(
            ToolDefinition(
                id="browser_summarize_page",
                name="Summarize Active Webpage",
                description="Provides an executive structured summary of the active webpage, main interactive options, and key links.",
                parameters=[
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda tab_id=None: self.browser_ctrl.summarize_page(tab_id),
                timeout_sec=10,
            )
        )

        # 22. Browser Select Dropdown Option
        self.register_tool(
            ToolDefinition(
                id="browser_select",
                name="Select Dropdown Option",
                description="Selects an option from a <select> dropdown element on the active page.",
                parameters=[
                    ToolParameter("selector_or_name", "string", "CSS selector, ID, or name of the select dropdown"),
                    ToolParameter("value", "string", "Option value or text to select"),
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda selector_or_name, value, tab_id=None: self.browser_ctrl.select_option(selector_or_name, value, tab_id),
                timeout_sec=10,
            )
        )

        # 23. Browser Toggle Checkbox or Radio
        self.register_tool(
            ToolDefinition(
                id="browser_toggle",
                name="Toggle Checkbox or Radio Button",
                description="Toggles the checked state of a checkbox or radio button element.",
                parameters=[
                    ToolParameter("selector_or_name", "string", "CSS selector, ID, or name of the checkbox/radio"),
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda selector_or_name, tab_id=None: self.browser_ctrl.toggle(selector_or_name, tab_id),
                timeout_sec=10,
            )
        )

        # 24. Browser Scroll
        self.register_tool(
            ToolDefinition(
                id="browser_scroll",
                name="Scroll Web Page",
                description="Scrolls up or down on the active webpage by a specified pixel amount.",
                parameters=[
                    ToolParameter("direction", "string", "Scroll direction: 'up' or 'down'", required=False, default="down"),
                    ToolParameter("amount", "number", "Pixel amount to scroll (default 500)", required=False, default=500),
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda direction="down", amount=500, tab_id=None: self.browser_ctrl.scroll(direction, int(amount), tab_id),
                timeout_sec=10,
            )
        )

        # 25. Browser Submit Form
        self.register_tool(
            ToolDefinition(
                id="browser_submit_form",
                name="Submit Web Form",
                description="Submits form data to the target action URL. Evaluated by security policy for consequential actions.",
                parameters=[
                    ToolParameter("form_id_or_action", "string", "Form ID or action URL"),
                    ToolParameter("data", "object", "Dictionary of form input field key-value pairs"),
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda form_id_or_action, data, tab_id=None: self.browser_ctrl.submit_form(form_id_or_action, data, tab_id=tab_id),
                timeout_sec=20,
            )
        )

        # 26. Browser New Tab
        self.register_tool(
            ToolDefinition(
                id="browser_new_tab",
                name="Create Browser Tab",
                description="Opens a new browser tab with optional initial URL and makes it active.",
                parameters=[
                    ToolParameter("url", "string", "Initial URL for new tab (default 'about:blank')", required=False, default="about:blank"),
                ],
                handler=lambda url="about:blank": {"success": True, "tab_id": self.browser_ctrl.create_tab(url)},
                timeout_sec=15,
            )
        )

        # 27. Browser Switch Tab
        self.register_tool(
            ToolDefinition(
                id="browser_switch_tab",
                name="Switch Browser Tab",
                description="Switches the active browser tab pointer to the specified tab ID.",
                parameters=[
                    ToolParameter("tab_id", "string", "Target tab ID to activate"),
                ],
                handler=lambda tab_id: {"success": self.browser_ctrl.switch_tab(tab_id), "active_tab": tab_id},
                timeout_sec=5,
            )
        )

        # 28. Browser Close Tab
        self.register_tool(
            ToolDefinition(
                id="browser_close_tab",
                name="Close Browser Tab",
                description="Closes the specified or currently active browser tab.",
                parameters=[
                    ToolParameter("tab_id", "string", "Optional target tab ID (defaults to active tab)", required=False),
                ],
                handler=lambda tab_id=None: {"success": self.browser_ctrl.close_tab(tab_id)},
                timeout_sec=5,
            )
        )

        # 29. Browser List Tabs
        self.register_tool(
            ToolDefinition(
                id="browser_list_tabs",
                name="List Open Browser Tabs",
                description="Lists metadata for all currently open browser tabs.",
                parameters=[],
                handler=lambda: {"tabs": self.browser_ctrl.list_tabs()},
                timeout_sec=5,
            )
        )

        # 30. Browser File Upload
        self.register_tool(
            ToolDefinition(
                id="browser_upload",
                name="Upload Local Workspace File",
                description="Stages and validates an authorized local workspace file for upload via an input element.",
                parameters=[
                    ToolParameter("selector_or_name", "string", "CSS selector or element name for file input"),
                    ToolParameter("file_path", "string", "Path to file inside workspace to upload"),
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda selector_or_name, file_path, tab_id=None: self.browser_ctrl.upload_file(selector_or_name, file_path, tab_id),
                timeout_sec=15,
            )
        )

        # 31. Browser Multi-Source Web Search
        self.register_tool(
            ToolDefinition(
                id="browser_search",
                name="Multi-Source Web Search",
                description="Performs multi-source web search with real attribution links, titles, and extracted article snippets.",
                parameters=[
                    ToolParameter("query", "string", "Search query keywords"),
                    ToolParameter("num_results", "number", "Maximum results to retrieve (default 5)", required=False, default=5),
                ],
                handler=lambda query, num_results=5: self.browser_ctrl.search(query, int(num_results)),
                timeout_sec=15,
            )
        )

        # 32. Browser History Navigation (Back / Forward / Refresh)
        self.register_tool(
            ToolDefinition(
                id="browser_back",
                name="Browser History Back",
                description="Navigates back to the preceding URL in the active tab history.",
                parameters=[
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda tab_id=None: self.browser_ctrl.back(tab_id),
                timeout_sec=15,
            )
        )

        self.register_tool(
            ToolDefinition(
                id="browser_forward",
                name="Browser History Forward",
                description="Navigates forward in the active tab history.",
                parameters=[
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda tab_id=None: self.browser_ctrl.forward(tab_id),
                timeout_sec=15,
            )
        )

        self.register_tool(
            ToolDefinition(
                id="browser_refresh",
                name="Browser Refresh",
                description="Reloads the active webpage in the specified tab.",
                parameters=[
                    ToolParameter("tab_id", "string", "Optional target tab ID", required=False),
                ],
                handler=lambda tab_id=None: self.browser_ctrl.refresh(tab_id),
                timeout_sec=15,
            )
        )

        # =====================================================================
        # PHASE 2: ADVANCED DESKTOP COMPUTER-USE TOOLS
        # =====================================================================

        # 33. Desktop Focus Window
        self.register_tool(
            ToolDefinition(
                id="desktop_focus_window",
                name="Focus Desktop Window",
                description="Brings the window matching the title or keyword to foreground and activates it.",
                parameters=[
                    ToolParameter("title_or_keyword", "string", "Application window title or search keyword"),
                ],
                handler=lambda title_or_keyword: self.desktop_ctrl.focus_window(title_or_keyword),
                timeout_sec=10,
            )
        )

        # 34. Desktop Mouse Click
        self.register_tool(
            ToolDefinition(
                id="desktop_mouse_click",
                name="Desktop Mouse Click",
                description="Simulates a physical mouse click at specific (x, y) desktop screen coordinates with optional target window verification.",
                parameters=[
                    ToolParameter("x", "number", "X coordinate on the desktop"),
                    ToolParameter("y", "number", "Y coordinate on the desktop"),
                    ToolParameter("button", "string", "Mouse button: 'left', 'right', or 'middle'", required=False, default="left"),
                    ToolParameter("clicks", "number", "Number of clicks (1 for single, 2 for double)", required=False, default=1),
                    ToolParameter("expected_window_title", "string", "Optional expected target window title to verify before clicking", required=False, default=None),
                ],
                handler=lambda x, y, button="left", clicks=1, expected_window_title=None: self.desktop_ctrl.click_coordinate(int(x), int(y), int(clicks), expected_window_title=expected_window_title),
                timeout_sec=10,
            )
        )

        # 35. Desktop Mouse Move
        self.register_tool(
            ToolDefinition(
                id="desktop_mouse_move",
                name="Desktop Mouse Move",
                description="Moves the mouse cursor to specific (x, y) desktop screen coordinates.",
                parameters=[
                    ToolParameter("x", "number", "Target X coordinate"),
                    ToolParameter("y", "number", "Target Y coordinate"),
                ],
                handler=lambda x, y: self.desktop_ctrl.mouse_move(int(x), int(y)),
                timeout_sec=10,
            )
        )

        # 36. Desktop Type Text
        self.register_tool(
            ToolDefinition(
                id="desktop_type_text",
                name="Desktop Keyboard Type Text",
                description="Types text keystrokes into the currently focused window with target context verification and structured credential masking.",
                parameters=[
                    ToolParameter("text", "string", "Text string to type"),
                    ToolParameter("interval", "number", "Keystroke interval in seconds", required=False, default=0.01),
                    ToolParameter("expected_window_title", "string", "Optional expected target window title to verify before typing", required=False, default=None),
                ],
                handler=lambda text, interval=0.01, expected_window_title=None: self.desktop_ctrl.type_keys(text, float(interval), expected_window_title=expected_window_title),
                timeout_sec=15,
            )
        )

        # 37. Desktop Press Key / Hotkey
        self.register_tool(
            ToolDefinition(
                id="desktop_press_key",
                name="Desktop Press Key or Hotkey",
                description="Presses a keyboard key or hotkey combination (e.g. 'enter', 'tab', 'esc', 'ctrl+s').",
                parameters=[
                    ToolParameter("key", "string", "Key name or hotkey combination (e.g. 'enter', 'tab', 'ctrl+c')"),
                ],
                handler=lambda key: self.desktop_ctrl.press_key(key),
                timeout_sec=10,
            )
        )

        # 38. Desktop Mouse Scroll
        self.register_tool(
            ToolDefinition(
                id="desktop_scroll",
                name="Desktop Mouse Scroll",
                description="Simulates vertical mouse wheel scrolling on the active desktop window.",
                parameters=[
                    ToolParameter("clicks", "number", "Number of scroll clicks (default 3)", required=False, default=3),
                    ToolParameter("direction", "string", "Direction: 'up' or 'down'", required=False, default="down"),
                ],
                handler=lambda clicks=3, direction="down": self.desktop_ctrl.scroll(int(clicks), direction),
                timeout_sec=10,
            )
        )

        # 39. Desktop Inspect UI State
        self.register_tool(
            ToolDefinition(
                id="desktop_inspect_ui_state",
                name="Inspect Desktop UI State",
                description="Returns screen resolution, currently active window title, visible windows count, and top window titles.",
                parameters=[],
                handler=lambda *a, **kw: self.desktop_ctrl.inspect_ui_state(),
                timeout_sec=10,
            )
        )

        # 40. Desktop Launch Application
        self.register_tool(
            ToolDefinition(
                id="desktop_launch_app",
                name="Launch Desktop Application",
                description="Launches a desktop executable or application by path or command.",
                parameters=[
                    ToolParameter("app_name", "string", "Application path, command, or executable name"),
                    ToolParameter("args", "array", "Optional command-line arguments list", required=False, default=None),
                ],
                handler=lambda app_name, args=None: self.desktop_ctrl.open_application(app_name, args),
                timeout_sec=15,
            )
        )

        # 41. Desktop Close Application
        self.register_tool(
            ToolDefinition(
                id="desktop_close_app",
                name="Close Desktop Application",
                description="Gracefully closes or terminates an application process by process name.",
                parameters=[
                    ToolParameter("process_name", "string", "Name of the process to terminate"),
                ],
                handler=lambda process_name: self.desktop_ctrl.close_application(process_name),
                timeout_sec=10,
            )
        )
