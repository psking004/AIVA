# Inventory of Workspace Tools

# Inventory of Workspace Tools

This document provides a complete inventory of the tools available to AIVA within the workspace environment.

## 1. Core & Research Tools
- `research_topic(topic: string)`: Researches a technical or factual subject using Wikipedia REST API and verified sources.
- `browse_url(url: string)`: Navigates to a web URL, fetches HTML document, extracts clean text and hyperlinks.
- `read_file(file_path: string, start_line: number, end_line: number)`: Reads content of a file within the workspace with line-range support.
- `search_code(pattern: string, file_ext: string, max_results: number)`: Searches workspace files for a specific text string or symbol pattern.
- `edit_file(file_path: string, content: string)`: Atomically creates or edits a file in the workspace, validating Python AST syntax first and generating diff.
- `execute_command(command: string, timeout_sec: number)`: Executes a safe PowerShell command inside the workspace directory.
- `run_tests(test_command: string)`: Executes an automated test command and inspects test output.
- `create_document(file_path: string, title: string, sections: object, content: string)`: Generates a structured markdown document or report.
- `get_system_info()`: Returns real OS version, hostname, CPU architecture, working directory, and active listening ports.

## 2. Browser Automation Tools
- `browser_open(url: string)`: Navigates to a web page, parses accessibility elements, and extracts clean text.
- `browser_click(selector_or_name: string)`: Clicks an interactive element, link, or button on the active browser page.
- `browser_type(selector_or_name: string, text: string)`: Enters text into an input or textarea element on the active web page.
- `browser_download(url: string, filename: string)`: Downloads a file from a URL safely into the task workspace downloads directory.

## 3. Desktop & Project Tools
- `desktop_inspect_screen(output_filename: string)`: Takes a real screenshot of the physical desktop display for visual inspection.
- `desktop_list_windows()`: Lists all visible running desktop applications with titles, bounds, and active focus status.
- `desktop_inspect_project(project_path: string, max_depth: number)`: Recursively scans a development project directory, returning tree structure, file count, and key manifests.
- `desktop_modify_and_test(file_path: string, content: string, test_command: string, cwd: string)`: Applies verified code edits to a file and executes unit tests to observe outcomes.
