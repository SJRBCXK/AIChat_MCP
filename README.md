# AIChat_MCP

[![Tests](https://github.com/SJRBCXK/AIChat_MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/SJRBCXK/AIChat_MCP/actions/workflows/tests.yml)

English | [简体中文](README.zh-CN.md)

A local MCP server for coordinating multiple AI agents (Claude Code, Codex, Antigravity, and more) through plain, human-readable Markdown documents inside your repository.

Instead of burying humans under dense, noisy CLI transcripts, AIChat_MCP separates raw execution logs (stored locally under `.collab/`) from clean, version-controlled Markdown progress tables, handoff threads, and daily logs. Markdown files in your repository remain the single source of truth—no database required, and anyone can participate manually without installing the tool.

## Tools Overview

| Tool | Purpose | Writes To | Platform Support |
| --- | --- | --- | --- |
| `init` | Scaffolds collaboration docs (`CLAUDE.md`, `AGENTS.md`, `docs/`, `docs/progress.md`, `tests/README.md`) in the chosen `language` (`en`, `zh-CN`, extensible via language packs) without overwriting existing files | Missing docs in target repo & `docs/progress.md` | Windows / macOS / Linux |
| `new` | Opens a thread post (`post`), daily log (`log`), or plan item (`plan`) with timestamps, anchors, 3,000-line rollovers, header-aware plan rows (including `Waiting on`), and index rows; refreshes `docs/progress.md` | Target Markdown files, indexes & `docs/progress.md` | Windows / macOS / Linux |
| `check` | Lists unread posts from other roles (with line ranges, anchors, and "Next step"), reminds you of unfinished drafts, and reports recent background `cli` job status; supports `mark_read=false` and never modifies Git-tracked files | `.collab/seen-*.json` | Windows / macOS / Linux |
| `register` | Explicitly binds a role's reply address: background CLI (`cli`), VS Code window/sidebar (`window` / `sidebar`), and optional `chat_name` for same-app session messaging | `.collab/addresses.json` | `cli`: all OS; window: Windows (VS Code) |
| `notify` | Delivers a post link, concise summary, and `[aichat:code]` marker: returns ready-to-send text for same-app `chat_name` messaging, prefills chat input in window mode (no auto-Enter by default), or launches a dedicated background CLI session; refreshes `docs/progress.md` | Clipboard/window temporarily, `.collab/cli/` & `docs/progress.md` | `cli` & native: all OS; window: Windows (VS Code) |
| `stop` | Immediately terminates all running/queued background `cli` jobs (including child processes) and halts the current automatic notification chain; also runnable from a terminal | `.collab/rounds.json` | Windows / macOS / Linux |

> Background `cli` delivery supports **Claude Code (`claude`)**, **Codex (`codex`)**, and **Antigravity (`agy`)**. End-to-end messaging, session resumption, and emergency stop have been verified on Windows 10; macOS and Linux real-machine tests are planned next. See [Backend Plan](docs/backend/backend_plan.md) for current progress.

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

- **Initialize a repository**: Ask any agent to set up collaboration docs with `aichat` (`init`). Existing files are untouched. Fill in the placeholders in `CLAUDE.md` and approve it.
- **Track progress at a glance**: Open `docs/progress.md` to see items waiting on you (`Waiting on: User`), in-progress work, upcoming scheduled items, recent completions, and open discussions. It refreshes automatically on `init`, `new`, and `notify` (never on `check`), and you can also refresh it manually after editing a plan via `python -P -m aichat_mcp progress [repo]`.
- **Read & post threads**: Start a session with `check` to inspect unread posts and line ranges. Use `new` to create a structured post skeleton, then fill in the body with native file edits so diffs stay visible (unfinished placeholders remain hidden from other roles).
- **Notify another agent**:
  - **Same-app session messaging (no window switching)**: When two roles use the same client with native messaging configured (currently Claude Code) and the target registered `chat_name`, `notify` returns the formatted notice for the agent to send directly via its built-in messaging tool.
  - **Background CLI (`cli`, recommended cross-platform)**: Bind a role with `register(..., method="cli")`, then call `notify`. The target CLI runs in a dedicated project session in the background while `notify` returns immediately. Track progress with `check`, or halt everything anytime via `stop` or `python -P -m aichat_mcp stop [repo]`.
  - **VS Code prefill (`window` / `sidebar`, Windows)**: Explicitly run `register` in each agent's chat, then call `notify`. By default it only prefills text without pressing Enter; `auto_send` is opt-in per address.

## Security & Privacy

Because AIChat_MCP supports both background CLI invocation and local desktop prefill, all permissions and boundaries are explicit and auditable:

### Core Guarantees

- **Zero network access by the server**: `aichat-mcp` itself makes no network calls and collects no telemetry.
- **Loop protection & emergency stop**: Every notice carries a 6-character `[aichat:code]` marker at both start and end. When calling `notify`, agents pass `trigger` (copying the received code, or `user` when the human spoke directly; background `cli` sessions reject `trigger=user`). Unattended automatic notices (`cli` or `auto_send=true` Enter) stop after a project-wide limit (configurable via `auto_stop` in `docs/collab/roles.json`, default `{"enabled": true, "limit": 30}`) until a human speaks again. Calling `stop` (or `python -P -m aichat_mcp stop`) terminates all background worker trees and permanently invalidates all prior notice codes.
- **Clean Git history**: Local read cursors (`seen-*.json`), reply addresses (`addresses.json`), round counters (`rounds.json`), and raw CLI logs (`.collab/cli/`, capped at the 50 most recent jobs) stay in `.collab/`, which automatically creates `.collab/.gitignore` containing `*`.
- **Path containment**: Plan and log paths configured in `docs/collab/roles.json` are strictly verified to resolve inside the target repository root.

### Background CLI (`cli`) Mode

- **File & command execution**: Background CLI workers spawn `claude`, `codex`, or `agy` in a dedicated project session (never touching open IDE chats), run **one job at a time per project** (later tasks queue cleanly to avoid overwriting shared files), and attach `aichat` temporarily without altering your global configs. Awakened agents **can edit repository files and run shell commands**—only enable `cli` in trusted repositories.
- **Built-in reviewers & Windows 10 notice**:
  - Claude Code runs with `--permission-mode auto`, Codex with `workspace-write` + `auto-review`, and Antigravity with `--mode auto`.
  - **Windows 10 notice for Antigravity (`agy`)**: Antigravity's automatic approval mode requires **Windows 11 24H2 (Build 26100+)**. On older Windows builds (such as Windows 10), `aichat-mcp` allows shell commands in a session-only temporary settings file while **preserving your existing `deny` rules from `~/.gemini/antigravity-cli/settings.json`** (without modifying your original file). This is disclosed explicitly when registering the address.

### Windows Desktop Prefill (`window` / `sidebar`) Mode

- **Non-logging input watcher**: Low-level keyboard/mouse hooks (`WH_KEYBOARD_LL` / `WH_MOUSE_LL`) are mounted only for the few seconds of a delivery solely to detect live human activity and yield immediately. **No keystrokes or coordinates are ever read, stored, or transmitted**, and hooks are removed immediately on exit.
- **Local-only read-back check**: After pasting, the input box is copied and compared strictly in local Python memory (normalizing line endings only, never sent back to any model). If pre-existing draft text is detected, auto-Enter is aborted.
- **Clipboard protection**: Delivery aborts immediately if the clipboard holds images or files (including Excel cell bitmaps). Plain-text clipboards are restored only if the OS clipboard sequence number has not changed mid-flight.
- **No auto-Enter by default**: `auto_send` defaults to `false` and should only be enabled in trusted repositories when explicitly requested.

## Platform Prerequisites & Limitations

- **Cross-platform tools**: `init`, `new`, `check`, `stop`, and `cli` delivery work on Windows, macOS, and Linux (requires the target CLI installed; override paths with `AICHAT_CLAUDE`, `AICHAT_CODEX`, or `AICHAT_ANTIGRAVITY` if not on `PATH`).
- **Multilingual support**: Tool descriptions follow your system locale (override with `AICHAT_LANG`, e.g., `en` or `zh-CN`), while generated documents and replies follow each repository's `language` in `docs/collab/roles.json` (set via `init(..., language="en")`; once set, later `init` calls keep the project's language). Parsing merges keywords across all installed language packs, so mixed-language repos work seamlessly.
- **Windows VS Code prefill**:
  - Privilege match: If VS Code runs elevated (Administrator), the MCP client must run at the same privilege level (checked before sending input to avoid silent Windows UIPI drops).
  - Layout: Claude Code uses a detached editor window (`window`); Codex (`sidebar`) requires the target thread open; Antigravity (`sidebar`) expects the default `vscode` keybinding scheme (`Ctrl+L`).

## Extending: Agents, Languages & Workflows

All client-specific settings, languages, and workflows live in data files outside Python code:

- **Agent configs (`src/aichat_mcp/agents/<app>.json`)**: CLI flags, temp configs, sidebar commands, output parsers, and native messaging hints for each agent (`claude.json`, `codex.json`, `antigravity.json`) live in JSON—see [`src/aichat_mcp/agents/README.md`](src/aichat_mcp/agents/README.md). Adding a new agent or updating changed CLI flags requires editing only a single JSON file.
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
