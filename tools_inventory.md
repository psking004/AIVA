# Inventory of Workspace Tools

# Inventory of Workspace Tools

This document provides a comprehensive inventory of all tools available to AIVA in the development workspace.

## Available Tools

1. `research_topic`: Researches a technical or factual subject using Wikipedia REST API and verified sources.
2. `browse_url`: Navigates to a web URL, fetches HTML document, extracts clean text and hyperlinks.
3. `read_file`: Reads content of a file within the workspace with line-range support.
4. `search_code`: Searches workspace files for a specific text string or symbol pattern.
5. `edit_file`: Atomically creates or edits a file in the workspace, validating Python AST syntax first and generating diff.
6. `execute_command`: Executes a safe PowerShell command inside the workspace directory, capturing stdout, stderr, and exit code.
7. `run_tests`: Executes an automated test command and inspects test output and return code.
8. `create_document`: Generates a structured markdown document or report and verifies the file exists on disk.
9. `get_system_info`: Returns real OS version, hostname, CPU architecture, working directory, and active listening ports.
10. `browser_open`: Navigates to a web page, parses accessibility elements, and extracts clean text.
11. `browser_click`: Clicks an interactive element, link, or button on the active browser page.
12. `browser_type`: Enters text into an input or textarea element on the active web page.
13. `browser_download`: Downloads a file from a URL safely into the task workspace downloads directory.
14. `desktop_inspect_screen`: Takes a real screenshot of the physical desktop display for visual inspection.
15. `desktop_list_windows`: Lists all visible running desktop applications with titles, bounds, and active focus status.
16. `desktop_inspect_project`: Recursively scans a development project directory, returning tree structure, file count, and key manifests.
17. `desktop_modify_and_test`: Applies verified code edits to a file and executes unit tests to observe outcomes.
