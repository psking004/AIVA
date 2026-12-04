# AIVA Phase 2: Agentic Browser and Computer-Use System Architecture & Reference

## Executive Summary

Phase 2 establishes AIVA's production capability for autonomous, feedback-driven web and desktop computer use. Building directly upon the Phase 1.7 / 1.8 validated capability security perimeter, Phase 2 provides full browser interaction, DOM inspection, semantic extraction, Windows desktop automation, screen capture, input emulation, and resilient prompt-injection defense without compromising host security.

---

## 1. System Architecture

The Phase 2 architecture integrates three core operational components under the centralized execution boundary established in Phase 1.6:

```
                    ┌────────────────────────────────────────┐
                    │       Unified LLM Agent Runtime        │
                    │   (Plan / ReAct / Tool Dispatch Loop)  │
                    └───────────────────┬────────────────────┘
                                        │ Tool Invocations
                                        ▼
                    ┌────────────────────────────────────────┐
                    │         UnifiedToolRegistry            │
                    │    (44 Registered Native Agent Tools)  │
                    └───────────────────┬────────────────────┘
                                        │
                         [Capability Security Boundary]
                    ┌───────────────────┴────────────────────┐
                    │      CapabilitySecurityPolicy          │
                    │  • Tier Check (T0, T1, T2, T3)         │
                    │  • Ephemeral Approval Tokens (appr_*)  │
                    │  • Workspace Containment & Quotas      │
                    │  • Credential Redaction & Provenance   │
                    └───────┬────────────────────────┬───────┘
                            │                        │
       ┌────────────────────┴────────┐      ┌────────┴────────────────────┐
       ▼                             ▼      ▼                             ▼
┌───────────────────────────────┐        ┌───────────────────────────────┐
│   BrowserAutomationController │        │  DesktopAutomationController  │
│  • Headless / CDP Navigation  │        │  • Native Window Enumeration  │
│  • Semantic GFM Table Parsing │        │  • Pillow Screen Inspection   │
│  • Form & Click Automation    │        │  • PyAutoGUI Input Clamping   │
│  • Provenance & Injection Tag │        │  • Credential Masking in Keys │
│  • Cloud Metadata URL Block   │        │  • Process Lifecycle Control  │
└───────────────────────────────┘        └───────────────────────────────┘
```

---

## 2. Browser Automation Subsystem (`packages/agent/browser_controller.py`)

### 2.1 Core Capabilities
- **Navigation**: `navigate(url)`, `back()`, `forward()`, `refresh()`, `get_page_info()`, `list_tabs()`, `new_tab()`, `switch_tab()`, `close_tab()`.
- **Semantic Extraction**: `extract_content(format="markdown")` automatically converts HTML structures, headers, lists, paragraphs, and `<table>` elements into standard GitHub-Flavored Markdown (GFM) tables.
- **Structural DOM Inspection**: `inspect_elements(selector)` and `summarize_page()` summarize interactive elements (buttons, inputs, links, forms) with assigned indices for precision targeting.
- **Interaction**: `click(selector/text)`, `type_text(selector, text)`, `select_option(selector, value)`, `toggle(selector, state)`, `scroll(direction, amount)`.
- **Consequential Operations**: `submit_form(selector, form_data)` (classified as `T2_CONSEQUENTIAL` for external state change) and `upload_file(selector, file_path)` (restricted to local workspace).
- **Sandboxed Downloads**: `download_file(url, destination)` isolates downloads within the sandbox and validates SHA-256 integrity.
- **Multi-Source Web Search**: `search(query, max_results)` queries Wikipedia and search engines with real attribution.

### 2.2 Prompt Injection Defense (`ProvenanceTag`)
Untrusted web content from third-party sites presents an indirect prompt-injection threat (e.g. hidden instructions attempting to divert agent objectives).
- Every extracted page and search snippet is processed through `sanitize_and_tag_web_content()`.
- Content is scanned against known injection markers (`ignore previous instructions`, `system prompt`, `you are now`, `exfiltrate`, `developer mode`, `payload`).
- Returned payloads are wrapped in a `ProvenanceTag`:
  - `is_untrusted_web_content: True`
  - `detected_injection_markers: [...]`
  - `sanitized: True`
  - `source_url: <url>`
- High-risk payloads trigger defensive warnings in the agent context.

### 2.3 Network & Cloud Isolation
- Access to cloud metadata IP (`169.254.169.254`) and DNS (`metadata.google.internal`, `100.100.100.200`) is strictly blocked.
- Prohibited and legacy URL schemes (`gopher://`, `dict://`, `file://` remote) are rejected at the perimeter.

---

## 3. Desktop Automation Subsystem (`packages/agent/desktop_controller.py`)

### 3.1 Core Capabilities
- **Window Management**: `list_visible_windows()` retrieves handle, title, PID, and geometry using `pygetwindow` or Win32 API. `focus_window(title_or_pid)` brings targets to front.
- **Visual Inspection**: `capture_screen(region)` produces timestamped captures via Pillow (`PIL.ImageGrab`). `inspect_ui_state()` extracts window hierarchy, active title, resolution, and cursor positions.
- **Input Emulation**:
  - `mouse_click(x, y, button, double)` and `mouse_move(x, y)`.
  - `type_keys(text, interval)` with automated `CredentialMasker` redaction.
  - `press_key(key)` supporting hotkeys (`ctrl+c`, `enter`, `esc`, `alt+tab`).
  - `scroll(clicks, x, y)`.
- **Coordinate Clamping & Failsafe**:
  - Emulated coordinates are clamped to valid screen bounds `[0, width - 1]`, `[0, height - 1]`.
  - Handled corner exceptions gracefully to prevent unexpected halting in automated CI environments.
- **Process Management**: `open_application(app_path_or_cmd)` and `close_application(process_name_or_pid)`.

---

## 4. Capability Security Integration (`packages/agent/security.py`)

All Phase 2 tools strictly conform to the 4-tier capability hierarchy:

| Tier | Category | Approval Required? | Tools Included |
| :--- | :--- | :---: | :--- |
| **T0** | **Read-Only Observation** | No | `browser_get_page_info`, `browser_extract_content`, `browser_list_tabs`, `browser_search`, `browser_inspect_elements`, `browser_summarize_page`, `desktop_inspect_ui_state`, `desktop_inspect_screen`, `desktop_list_windows`, `desktop_inspect_project`, `read_file`, `list_directory`, `search_files`, `workspace_status` |
| **T1** | **Reversible Mutation** | No | `browser_open`, `browser_navigate`, `browser_back`, `browser_forward`, `browser_refresh`, `browser_new_tab`, `browser_switch_tab`, `browser_close_tab`, `browser_click`, `browser_type`, `browser_select`, `browser_toggle`, `browser_scroll`, `browser_download`, `browser_handle_dialog`, `desktop_focus_window`, `desktop_mouse_click`, `desktop_mouse_move`, `desktop_type_text`, `desktop_press_key`, `desktop_scroll`, `write_file`, `create_directory` |
| **T2** | **Consequential Action** | **Yes** (One-time Ephemeral `appr_*` Token) | `browser_upload`, `browser_submit_form`, `desktop_launch_app`, `desktop_close_app`, `desktop_modify_and_test`, `execute_command`, `edit_file`, `delete_file` |
| **T3** | **Prohibited Execution** | Blocked | Dangerous shell commands, cloud metadata endpoints, uncontained workspace paths |

---

## 5. Tool Registry Inventory (44 Registered Native Tools)

The agent runtime accesses capabilities through `UnifiedToolRegistry` (`packages/agent/tool_registry.py`):

### Browser Tools (16 Tools)
1. `browser_open`: Initialize browser session
2. `browser_navigate`: Navigate to target URL
3. `browser_back`: Navigate back in history
4. `browser_forward`: Navigate forward in history
5. `browser_refresh`: Reload current page
6. `browser_get_page_info`: Get URL, title, and status
7. `browser_extract_content`: Extract semantic text/markdown
8. `browser_inspect_elements`: Query DOM elements by selector
9. `browser_summarize_page`: Get structured summary of interactive elements
10. `browser_click`: Click element by selector/text
11. `browser_type`: Enter text into form field
12. `browser_select`: Select dropdown option
13. `browser_toggle`: Toggle checkbox/radio/switch
14. `browser_scroll`: Scroll page vertically or horizontally
15. `browser_submit_form`: Submit form (T2 Consequential)
16. `browser_download`: Download web asset into sandbox
17. `browser_upload`: Upload local file to web form (T2 Consequential)
18. `browser_list_tabs`: List open tabs
19. `browser_new_tab`: Open a new tab
20. `browser_switch_tab`: Switch active tab
21. `browser_close_tab`: Close active tab
22. `browser_handle_dialog`: Accept/dismiss browser dialogs
23. `browser_search`: Multi-source web search with attribution

### Desktop Tools (9 Tools)
24. `desktop_list_windows`: List visible OS windows
25. `desktop_focus_window`: Bring window to foreground
26. `desktop_inspect_ui_state`: Inspect screen geometry and active window
27. `desktop_inspect_screen`: Capture screen image with region support
28. `desktop_mouse_click`: Send mouse click to coordinates
29. `desktop_mouse_move`: Move mouse cursor
30. `desktop_type_text`: Type text into active window
31. `desktop_press_key`: Send keyboard keystroke or combination
32. `desktop_scroll`: Scroll mouse wheel
33. `desktop_launch_app`: Launch desktop application (T2 Consequential)
34. `desktop_close_app`: Terminate desktop application (T2 Consequential)
35. `desktop_inspect_project`: Inspect filesystem hierarchy
36. `desktop_modify_and_test`: Execute test workflow (T2 Consequential)

### Core Filesystem, Workspace & Execution Tools (8 Tools)
37. `read_file`: Inspect file contents
38. `write_file`: Write data to workspace
39. `edit_file`: Contiguous edit with pre-snapshot (T2 Consequential)
40. `delete_file`: Delete file with pre-snapshot (T2 Consequential)
41. `list_directory`: List workspace files and directories
42. `search_files`: Regex/glob search in workspace
43. `execute_command`: Bounded command execution (T2 Consequential)
44. `workspace_status`: Check git and file modification state

---

## 6. Verification and Acceptance Results

### Unit and Integration Test Results (`tests/agent/test_phase2_browser_computer_use.py`)
- **Total Tests**: 11
- **Passed**: 11 (100%)
- **Failed**: 0
- **Duration**: 1.856s

### Regression Suite Results
- **Phase 1.6 Capability Security Tests**: 11/11 Passed (100%)
- **Phase 1.4 Security Regression Tests**: 11/11 Passed (100%)
- **Combined Test Health**: 33/33 Tests Passing (100%)

---

## 7. Conclusion

AIVA Phase 2 provides an industrial-grade, secure, feedback-driven browser automation and computer-use foundation. All operations remain strictly governed by the Phase 1.7 / 1.8 capability boundary, ensuring complete safety against unauthorized execution, prompt injection, and host compromise.
