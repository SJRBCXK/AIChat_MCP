# AIChat_MCP

[![Tests](https://github.com/SJRBCXK/AIChat_MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/SJRBCXK/AIChat_MCP/actions/workflows/tests.yml)

English | [简体中文](README.zh-CN.md)

A local MCP server for coordinating multiple AI agents (Claude Code, Codex, Antigravity, and more) through plain, human-readable Markdown documents inside your repository.

Instead of burying humans under dense, noisy CLI transcripts, AIChat_MCP separates raw execution logs (stored locally under `.collab/`) from clean, version-controlled Markdown progress tables, handoff threads, and daily logs. Markdown files in your repository remain the single source of truth—no database required, and anyone can participate manually without installing the tool.

## Tools Overview

| Tool | Purpose | Writes To | Platform Support |
| --- | --- | --- | --- |
| `init` | Scaffolds collaboration docs (`CLAUDE.md`, `AGENTS.md`, `docs/`, `docs/progress.md`, `tests/README.md`) for any list of `roles` (custom names, agents, duties, folders, prefixes) in the chosen `language` (`en`, `zh-CN`, extensible via language packs) without overwriting existing files | Missing docs in target repo & `docs/progress.md` | Windows / macOS / Linux |
| `new` | Opens a thread post (`post`), daily log (`log`), or plan item (`plan`) with timestamps, anchors, 3,000-line rollovers, header-aware plan rows (including `Waiting on`), and index rows; refreshes `docs/progress.md` | Target Markdown files, indexes & `docs/progress.md` | Windows / macOS / Linux |
| `check` | Lists unread posts from other roles (with line ranges, anchors, and "Next step"), reminds you of unfinished drafts, and reports recent background `cli` jobs and queued desktop notices; supports `mark_read=false` and never modifies Git-tracked files | `.collab/seen-*.json` & `.collab/waiting/` | Windows / macOS / Linux |
| `register` | Explicitly binds a role's reply address: background CLI (`cli`), VS Code (`tab` / `window` / `sidebar`), or standalone desktop apps (`desktop`, auto-detected from launcher), plus optional `chat_name` (same-app messaging / title check) and `chat_url` (cloud desktop chats) | `.collab/addresses.json` | `cli`: all OS; window/desktop: Windows (VS Code & desktop apps), Intel Mac (VS Code: Claude detached window, Codex sidebar, Antigravity sidebar) |
| `notify` | Delivers a post link, concise summary, and `[aichat:code]` marker: returns ready-to-send text for same-app `chat_name` messaging, prefills chat input in window/desktop mode (queues in background up to 30 min if the user stays busy; no auto-Enter by default), or launches a dedicated background CLI session; refreshes `docs/progress.md` | Clipboard/window temporarily, `.collab/cli/`, `.collab/waiting/` & `docs/progress.md` | `cli` & native: all OS; window/desktop: Windows (VS Code & desktop apps), Intel Mac (VS Code: Claude detached window, Codex sidebar, Antigravity sidebar) |
| `stop` | Immediately terminates all running/queued background `cli` jobs (including child processes), cancels all queued desktop notices, and halts the current automatic notification chain; also runnable from a terminal | `.collab/rounds.json` | Windows / macOS / Linux |
| `doctor` | Strictly read-only self-check (marked `read_only_hint=true`): inspects versions, stale code/JSON, host windows/app bundles, CLI/extensions/URI handlers, MCP caller context, and anonymized role status—safe to paste into issues; also runs from a terminal without `mcp` installed | None (read-only) | Windows / macOS / Linux |

> Background `cli` delivery supports **Claude Code (`claude`)**, **Codex (`codex`)**, and **Antigravity (`agy`)**. End-to-end messaging, session resumption, and emergency stop have been verified on Windows 10 and Intel Mac; Linux and Apple Silicon have not yet been real-machine tested. See [Backend Plan](docs/backend/backend_plan.md) for current progress.

## Installation & Setup

Install once on your machine and register the MCP server in each client. A single server instance works across any number of repositories (pass each repo's absolute path via `repo`). Always include Python's `-P` flag so Python does not import same-named files from the target repository.

### 1. Install

Requires Python 3.12 or later:

```bash
# Editable local install
python -m pip install -e .

# Or install directly from GitHub
python -m pip install "git+https://github.com/SJRBCXK/AIChat_MCP.git"
```

### 2. Configure Clients

**Claude Code**:

```bash
claude mcp add --scope user aichat -- python -P -m aichat_mcp
```

**Codex** (`~/.codex/config.toml`):

```toml
[mcp_servers.aichat]
command = "python"
args = ["-P", "-m", "aichat_mcp"]
```

**Antigravity** (add to your MCP JSON configuration):

```json
{
  "mcpServers": {
    "aichat": {
      "command": "python",
      "args": ["-P", "-m", "aichat_mcp"]
    }
  }
}
```

> If you have multiple Python environments, replace `python` with the full path to the Python interpreter where `aichat-mcp` is installed (or use the installed `aichat-mcp` console script).

## Quick Start

- **Initialize a repository**: Ask any agent to set up collaboration docs with `aichat` (`init`), telling it which sides exist, which agent takes each, what each does, and their folder names (or omit `roles` to use the default Backend / Frontend / Reviewer trio). Existing files are untouched; fill in the remaining placeholders in `CLAUDE.md` and approve it.
- **Track progress at a glance**: Open `docs/progress.md` to see items waiting on you (`Waiting on: User`), in-progress work, upcoming scheduled items, paused items, recent completions, and open discussions. It refreshes automatically on `init`, `new`, and `notify` (never on `check`), and you can also refresh it manually after editing a plan via `python -P -m aichat_mcp progress [repo]`.
- **Read & post threads**: Start a session with `check` to inspect unread posts and line ranges. Use `new` to create a structured post skeleton, then fill in the body with native file edits so diffs stay visible (unfinished placeholders remain hidden from other roles).
- **Notify another agent**:
  - **Same-app session messaging (no window switching)**: When two roles use the same client with native messaging configured (currently Claude Code) and the target registered `chat_name`, `notify` returns the formatted notice for the agent to send directly via its built-in messaging tool.
  - **Background CLI (`cli`, recommended cross-platform)**: Bind a role with `register(..., method="cli")`, then call `notify`. The target CLI runs in a dedicated project session in the background while `notify` returns immediately. Track progress with `check`, or halt everything anytime via `stop` or `python -P -m aichat_mcp stop [repo]`.
  - **Chatbox prefill (`tab` / `window` / `sidebar` / `desktop`, Windows & Intel Mac VS Code)**: Explicitly run `register` in each agent's chat (auto-detects VS Code vs. desktop app when `method` is omitted; Intel Mac supports VS Code Claude detached `window`, Codex `sidebar`, and Antigravity `sidebar`), then call `notify`. By default it only prefills text without pressing Enter; `auto_send` is opt-in per address.
- **Self-check & troubleshooting (`doctor`)**: Ask any agent to run `doctor`, or run `python -P -m aichat_mcp doctor [repo]` in a terminal (works even without `mcp` installed). It never writes files, switches windows, or touches the clipboard, and omits chat titles, URLs, IDs, project/role names, and usernames so the output can be shared directly in bug reports.

## Security & Privacy

Because AIChat_MCP supports both background CLI invocation and local desktop prefill, all permissions and boundaries are explicit and auditable:

### Core Guarantees

- **Zero network access by the server**: `aichat-mcp` itself makes no network calls and collects no telemetry.
- **Loop protection & emergency stop**: Every notice carries a 6-character `[aichat:code]` marker at both start and end. When calling `notify`, agents pass `trigger` (copying the received code, or `user` when the human spoke directly; background `cli` sessions reject `trigger=user`). Unattended automatic notices (`cli` or `auto_send=true` Enter) stop after a project-wide limit (configurable via `auto_stop` in `docs/collab/roles.json`, default `{"enabled": true, "limit": 30}`) until a human speaks again. Calling `stop` (or `python -P -m aichat_mcp stop`) terminates all background worker trees and permanently invalidates all prior notice codes.
- **Clean Git history**: Local read cursors (`seen-*.json`), reply addresses (`addresses.json`), round counters (`rounds.json`), queued desktop notices (`.collab/waiting/`), and raw CLI logs (`.collab/cli/`, capped at the 50 most recent jobs per queue) stay in `.collab/`, which automatically creates `.collab/.gitignore` containing `*`.
- **Path containment**: Plan and log paths configured in `docs/collab/roles.json` are strictly verified to resolve inside the target repository root.

### Background CLI (`cli`) Mode

- **File & command execution**: Background CLI workers spawn `claude`, `codex`, or `agy` in a dedicated project session (never touching open IDE chats), run **one job at a time per project** (later tasks queue cleanly to avoid overwriting shared files), and attach `aichat` temporarily without altering your global configs. Awakened agents **can edit repository files and run shell commands**—only enable `cli` in trusted repositories.
- **Built-in reviewers & Windows 10 notice**:
  - Claude Code runs with `--permission-mode auto`, Codex with `workspace-write` + `auto-review`, and Antigravity with `--mode auto`.
  - **Windows 10 notice for Antigravity (`agy`)**: Antigravity's automatic approval mode requires **Windows 11 24H2 (Build 26100+)**. On older Windows builds (such as Windows 10), `aichat-mcp` allows shell commands in a session-only temporary settings file while **preserving your existing `deny` rules from `~/.gemini/antigravity-cli/settings.json`** (without modifying your original file). This is disclosed explicitly when registering the address.

### Windows Desktop Prefill (`tab` / `window` / `sidebar` / `desktop`) Mode

- **Non-logging input watcher (including remote control)**: Low-level keyboard/mouse hooks (`WH_KEYBOARD_LL` / `WH_MOUSE_LL`) are mounted only for the few seconds of a delivery solely to detect live human activity and yield immediately—only `aichat`'s own tagged `SendInput` events are ignored, so remote-control input (such as ToDesk/RDP) is also respected. **No keystrokes or coordinates are ever read, stored, or transmitted**, and hooks are removed immediately on exit.
- **Pre-paste emptiness check, verified-window persistence & local-only read-back**: Window lookup (`locate` / `seek`) is strictly read-only—when a restarted sidebar handle changes across multiple windows, `aichat` confirms the real main window via URI routing and only updates `.collab/addresses.json` after verified read-back and round recording (never overwriting concurrent re-registrations or hijacking another role's detached window). Before pasting, the target box is probed via select-all/copy (pressing `Left` when empty so inline grey suggestions are never accepted); if any text is already there (a draft or a non-input editor), delivery aborts without touching it. After pasting, the box is read back (up to 5 checks before restoring the clipboard) and compared strictly in local Python memory—never sent back to any model—so slow chatboxes never paste restored user clipboard content, single-line sign-in fields drop newlines and never trigger auto-Enter, and auto-Enter runs only on an exact match.
- **Clipboard protection**: Before sending, the current clipboard (plain text, rich text, screenshots/images, and copied file paths) is backed up **in memory only** (never written to disk) and restored in its original format order afterward; outgoing notices are tagged to stay out of `Win+V` history and cloud sync. Delivery aborts without touching the clipboard for fragile or sensitive contents: cut files (`Preferred DropEffect` move), pathless files (archives, remote desktop, email attachments), Excel cells or embedded objects with images/no text, password-manager / no-history items, unresponsive clipboard owners (>0.5 s), or payloads over 200 MB. Restoration never overwrites new user copies (while still restoring when a remote-desktop tool echoes back our own last text), and warns explicitly if the clipboard stays locked and cannot be restored.
- **Busy-time background queue (up to 30 min)**: If the user stays active (or a UAC prompt or full-screen/presentation app is active) past the initial 40 s wait, `notify` returns immediately and queues the notice in a background daemon thread inside the sending `aichat` server (`.collab/waiting/`, ordered per recipient and independent of `cli` jobs; background `cli` sessions reject queueing since they exit when done). Locking the screen cancels immediately (no send after unlock), and closing the sending app ends its queued notices cleanly. While waiting, the thread holds neither the desktop mutex nor keyboard/mouse hooks; once idle for 5 s, it re-checks `stop`, lock screen, `auto_stop`, whether the recipient already `check`ed the post, and the latest address (never switching channels). If the box has a draft (`InUse`), it waits for new user activity + 1 min cooldown (5 min fallback for remote sessions, max 5 checks); if the clipboard is unkeepable, it waits for the clipboard sequence number to change without reading it. Final delivery or failure is reported once on the sender's next `check` (and never written to `docs/progress.md`).
- **No auto-Enter by default**: `auto_send` defaults to `false` and should only be enabled in trusted repositories when explicitly requested.

## Platform Prerequisites & Limitations

- **Cross-platform tools**: `init`, `new`, `check`, `stop`, `doctor`, and `cli` delivery work on Windows, macOS, and Linux (requires the target CLI installed; override paths with `AICHAT_CLAUDE`, `AICHAT_CODEX`, or `AICHAT_ANTIGRAVITY` if not on `PATH`; `python -P -m aichat_mcp doctor` also inspects macOS `.app` bundles via `Info.plist` without requiring `mcp`).
- **Multilingual support**: Tool descriptions follow your system locale (override with `AICHAT_LANG`, e.g., `en` or `zh-CN`), while generated documents and replies follow each repository's `language` in `docs/collab/roles.json` (set via `init(..., language="en")`; once set, later `init` calls keep the project's language). Parsing merges keywords across all installed language packs, so mixed-language repos work seamlessly.
- **Windows VS Code & desktop app prefill**:
  - Privilege match: If VS Code or the target desktop app runs elevated (Administrator), the MCP client must run at the same privilege level (checked before sending input, including after waking a desktop window from the tray, to avoid silent Windows UIPI drops).
  - VS Code layout: Claude Code defaults to a shared main-window tab (`tab`, requires a recognized conversation ID so notices can switch back via URI; also supports a detached `window` when multiple project windows are open); Codex (`sidebar`) requires the target thread open (or reconnects via conversation ID); Antigravity (`sidebar`) expects the default `vscode` keybinding scheme (`Ctrl+L`).
  - Standalone desktop apps (`desktop`, Windows): `register` automatically detects the launching app via the parent process chain (verifying process creation times against PID reuse). Codex (`ChatGPT.exe`) and Claude Desktop (`app/Claude.exe` — both the Code tab, resolving relayed sessions by `chat_name` via `.claude/sessions/*.json`, and ordinary cloud chats, querying their own `chat_url` + title via `read_conversation` and opening `claude://claude.ai/chat/<id>`) switch conversations via URI links (`leave` → `open` to refocus input when already shown) and wake from the system tray after user idle. Cloud chats have no local session file or native session messaging, so they verify strictly by window title (re-register if auto-renamed). Antigravity Desktop (`Antigravity.exe`) has no thread deep-link, so it wakes from the tray via `antigravity://open` after user idle and, when another conversation or home page is shown, switches by searching the registered title via `Ctrl+K` (pasting with a trailing newline to verify the single-line search box is active so drafts are never sent, closing the search box on miss, and checking the title before every key; give the chat a distinctive name since duplicate or identically truncated titles cannot be distinguished).
- **macOS VS Code prefill (Intel Mac verified; Apple Silicon & macOS desktop apps not yet tested)**: Verified on Intel Mac for three VS Code locations—Claude Code detached `window`, Codex `sidebar`, and Antigravity `sidebar` (using macOS Accessibility to verify controls and input text directly, with per-round clipboard backup/restore and auto-Enter on exact match). Other VS Code layouts, standalone macOS desktop apps, and Apple Silicon Macs have not yet been real-machine tested.

## Extending: Agents, Languages & Workflows

All client-specific settings, languages, and workflows live in data files outside Python code:

- **Agent & host configs (`src/aichat_mcp/agents/<app>.json`, `hosts/<host>.json`)**: MCP client IDs, conversation reconnect links/paths, registerable `places` (channels, hosts, focus commands), CLI flags, temp configs, output parsers, and native messaging hints live in `agents/` ([`README`](src/aichat_mcp/agents/README.md)), while host window/title matching lives in `hosts/` ([`README`](src/aichat_mcp/hosts/README.md)). Adding a new agent or window host requires editing only JSON files.
- **Language packs & workflows**: Templates are split cleanly into shared collaboration files under `src/aichat_mcp/languages/<lang>/template/` and workflow-specific files under `src/aichat_mcp/workflows/<workflow>/` (currently shipping the built-in `software` workflow with `workflow.json`, `README.md`, and `CLAUDE.md`, `side/plan.md`, `tests/README.md` per language; missing translations fall back cleanly to English without runtime LLM rewrites).

No Python code changes are required to add a new language:

1. Create `src/aichat_mcp/languages/<lang>/` (for example `ja`, `de`, or `fr`) and translate `words.json` from `en/words.json`. **A minimal language pack only needs `words.json`**—missing `messages.json` and templates automatically fall back to English while filling in your localized keywords (keep status emoji prefixes intact and avoid cross-key collisions in the same slot).
2. Optionally translate `messages.json` (sorted keys, preserving `{placeholder}` names), shared templates under `languages/<lang>/template/`, and workflow templates + role names under `workflows/software/` (built-in `en` and `zh-CN` are enforced to stay complete by tests).
3. Run `python -m pytest -q`. `tests/test_i18n.py` automatically discovers the new folder and verifies key/placeholder parity, cross-language ambiguity, template links, and an end-to-end workflow.

To design a new workflow (see [`src/aichat_mcp/workflows/software/README.md`](src/aichat_mcp/workflows/software/README.md)), start from `software` in a real project, customize `CLAUDE.md` and `docs/collab/roles.json`, and package it as a new folder under `workflows/` once battle-tested.

## Development & Verification

```bash
python -m pytest -q
pyright src tests
markdownlint-cli2 "**/*.md" "#docs/reviews" "#temp" "#src"
```

## Documentation & License

- Source Architecture Diagram: [Interactive Online View](https://sjrbcxk.github.io/AIChat_MCP/) ([`docs/api/architecture.html`](docs/api/architecture.html))
- Collaboration Protocol: [`docs/protocol.en.md`](docs/protocol.en.md) ([中文版](docs/protocol.md)) — works even without installing the tool
- Project Rules: [`CLAUDE.md`](CLAUDE.md) · [`AGENTS.md`](AGENTS.md)
- Documentation Map: [`docs/README.md`](docs/README.md) · Glossary: [`docs/glossary.md`](docs/glossary.md)
- Roadmap & Threads: [`docs/backend/backend_plan.md`](docs/backend/backend_plan.md) · [`docs/collab/threads.md`](docs/collab/threads.md)
- License: [MIT License](LICENSE)
