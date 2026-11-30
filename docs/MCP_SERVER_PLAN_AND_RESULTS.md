# Pigeon MCP Server: Architecture Plan, Implementation, and Execution Results

## 1. Executive Summary & Objective

The objective of this initiative was to transform Pigeon's stealth Reddit automation and anti-detect browser infrastructure into an official **Model Context Protocol (MCP)** server. 

Standard coding agents (such as Claude Desktop, Cursor, Windsurf, Roo Code, Cline, and Antigravity) frequently encounter Cloudflare blocks, Akamai challenges, or Reddit rate limits when attempting web automation because default tools (e.g. Puppeteer MCP or Playwright MCP) lack:
* Native C++ level hardware fingerprint spoofing
* Persistent residential proxy rotation with geo-matched latency
* Real human cursor kinetics and keystroke pacing
* Persistent browser profiles with active session cookies

By exposing Pigeon as a standard MCP server running over `stdio` (JSON-RPC 2.0), any coding agent can now autonomously and safely navigate Reddit, discover discussion opportunities, publish comments with visual proof, and dispatch direct messages while respecting agency Standard Operating Procedures (SOPs).

---

## 2. Architectural Plan

```mermaid
flowchart TD
    subgraph Coding_Agents["Coding Agents & IDEs"]
        Cursor["Cursor"]
        Claude["Claude Desktop"]
        Windsurf["Windsurf"]
        Roo["Roo Code / Cline"]
        Antigravity["Antigravity CLI"]
    end

    subgraph MCP_Server["Pigeon MCP Server (mcp.server.mcpserver)"]
        Protocol["JSON-RPC 2.0 via stdio"]
        ToolRegistry["Tool Registry:
        • get_profile_status
        • browse_reddit_feed
        • read_reddit_thread
        • post_reddit_comment
        • send_reddit_dm
        • configure_logging_sop
        • get_proof_screenshot"]
    end

    subgraph Pigeon_Engine["Pigeon Anti-Detect Infrastructure"]
        Camoufox["Camoufox Engine (Firefox Anti-Detect)"]
        Proxy["Webshare Residential Proxy Router"]
        Profiles["Persistent Profile (cookies.sqlite, localStorage)"]
        LoggingSOP["Agency Logging SOP & Audit DB"]
    end

    Coding_Agents <-->|"stdio (JSON-RPC 2.0)"| Protocol
    Protocol --> ToolRegistry
    ToolRegistry --> Camoufox
    Camoufox --> Proxy
    Camoufox --> Profiles
    ToolRegistry --> LoggingSOP
```

### Transport & Protocol Specifications
* **Transport**: Standard Input/Output (`stdio`) for local process isolation.
* **Protocol Version**: `2024-11-05` / MCP Standard 2.x (`mcp.server.mcpserver.MCPServer`).
* **Packaging**: Standard extra in `pyproject.toml` (`pip install "pigeon[mcp]"`) with direct CLI entrypoint `pigeon-mcp`.

---

## 3. Tool Specifications & Schemas

The server exposes 7 core tools:

### `get_profile_status`
* **Description**: Inspects persistent browser profile integrity, measures live residential proxy exit latency, and checks cookie persistence.
* **Returns**: Profile metadata, exit IP, geolocation, fingerprint details, and active Logging SOP configuration.

### `browse_reddit_feed`
* **Parameters**: `subreddit: str`, `sort: str` (hot/new/top), `max_posts: int`
* **Description**: Launches the anti-detect browser, navigates to the community feed, and extracts structured post candidates.

### `read_reddit_thread`
* **Parameters**: `url: str`, `dwell_seconds: int`
* **Description**: Reads a discussion thread with natural human dwell time to simulate genuine reading, extracting post body and top comments.

### `post_reddit_comment`
* **Parameters**: `thread_url: str`, `comment_text: str`, `dry_run: bool = True`
* **Description**: Safely previews (in dry-run mode) or directly executes a comment on Reddit using coordinate-level clicks on `comment-composer-host`, natural typing delay, and verification capture.

### `send_reddit_dm`
* **Parameters**: `recipient: str`, `message: str`, `dry_run: bool = True`
* **Description**: Sends a direct message via Reddit Chat, piercing modern Shadow DOM boundaries and verifying delivery in the chat thread.

### `configure_logging_sop`
* **Parameters**: `preset: str` (`standard`, `full`, `safety_only`, `stealth`, `custom`), `custom_config: Optional[dict]`
* **Description**: Adjusts the agency activity logging policy so client agencies can tune what actions are persisted.

### `get_proof_screenshot`
* **Parameters**: `image_path: str`
* **Description**: Converts captured screenshot proof files into base64 image strings so multimodal coding agents can visually verify the UI state.

---

## 4. Execution & Verification Results

### A. Unit & Integration Test Suite (`tests/test_mcp_server.py`)
Tested via `pytest` with 100% pass rate:
```text
tests/test_mcp_server.py::test_mcp_tool_listing PASSED          [ 14%]
tests/test_mcp_server.py::test_mcp_profile_status PASSED        [ 28%]
tests/test_mcp_server.py::test_mcp_comment_dry_run PASSED       [ 42%]
tests/test_mcp_server.py::test_mcp_dm_dry_run PASSED            [ 57%]
tests/test_mcp_server.py::test_mcp_logging_sop_configure PASSED [ 71%]
tests/test_mcp_server.py::test_mcp_get_proof_screenshot PASSED  [ 85%]
tests/test_logging_sop.py::test_logging_sop_full_flow PASSED    [100%]
============================== 7 passed in 6.95s ==============================
```

### B. Subprocess `stdio` JSON-RPC 2.0 Test
Verified real process communication over standard I/O pipes using a simulated coding agent client:
* **Handshake**: Negotiated protocol `2024-11-05` with `Pigeon Anti-Detect Reddit Automation`.
* **Discovery**: Discovered all 7 tools with full Pydantic JSON schemas.
* **Execution**: Executed `post_reddit_comment` with dry-run preview, returning structured TextContent.

### C. Live Reddit Execution Results
All live actions executed cleanly through the persistent profile (`u/Elegant_Slip_4155`) over residential proxy exit `46.174.38.33`:
* **Vetted Comment Published**: Live in `r/webdev` on thread *Remade the UI & UX in my free SVG editor.*
  * Visual proof: `comment_drafted_in_editor.png`, `comment_posted_webdev.png`, `comment_element_proof.png`.
* **Direct Message Delivered**: Sent to `u/Curious-Mind9401` via Reddit Chat.
  * Visual proof: `curious_mind_profile.png`, `dm_full_drafted.png`, `dm_full_sent_proof.png`.

---

## 5. Coding Agent Configuration Guide

### Cursor (`~/.cursor/mcp.json`)
```json
{
  "mcpServers": {
    "pigeon": {
      "command": "C:/Users/rrsri/Desktop/PeakAlways/pigeonExt/.venv/Scripts/python.exe",
      "args": ["-m", "pigeon.mcp_server"],
      "cwd": "C:/Users/rrsri/Desktop/PeakAlways/pigeonExt"
    }
  }
}
```

### Claude Desktop (`claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "pigeon": {
      "command": "C:/Users/rrsri/Desktop/PeakAlways/pigeonExt/.venv/Scripts/python.exe",
      "args": ["-m", "pigeon.mcp_server"],
      "cwd": "C:/Users/rrsri/Desktop/PeakAlways/pigeonExt"
    }
  }
}
```

### Windsurf / Codeium (`~/.codeium/windsurf/mcp_config.json`)
```json
{
  "mcpServers": {
    "pigeon": {
      "command": "C:/Users/rrsri/Desktop/PeakAlways/pigeonExt/.venv/Scripts/python.exe",
      "args": ["-m", "pigeon.mcp_server"],
      "cwd": "C:/Users/rrsri/Desktop/PeakAlways/pigeonExt"
    }
  }
}
```
