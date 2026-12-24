# Multi-Agent Markdown Collaboration Protocol

English | [简体中文](protocol.md)

> This document specifies the plain-Markdown collaboration protocol behind AIChat_MCP. **Any human or AI agent can participate manually without installing the MCP server.**
>
> The protocol has two layers: a **domain-agnostic core** (usable for software engineering, research, technical writing, or product planning) and optional **domain presets** (such as software development).

## 1. Purpose & Core Principles

Raw multi-agent CLI logs are high-density and hard for humans to scan. This protocol separates **raw execution noise** from **human-readable progress views**:

| Layer | Location | Committed to Git | Audience | Purpose |
| --- | --- | --- | --- | --- |
| **Human progress & decision layer** | `docs/progress.md`, `plan.md`, `docs/collab/threads/`, daily logs, `docs/reviews/` | Yes | Humans + handing-off agents | One-page progress overview ("Waiting on you"), per-role plans, concise handoff threads, auditable decisions |
| **Raw execution & local state layer** | IDE sessions, `.collab/cli/*.log`, read cursors, reply addresses | No | Tooling & debugging | Full CLI transcripts, local read state, write locks, background job state |

Four core rules:

1. **Markdown is the single source of truth**: Plans, discussion threads, and daily logs live as plain Markdown in the repository—no database and no hidden machine comments inside post bodies.
2. **Append-only history**: Threads and daily logs are append-only. Never edit another role's post; issue a follow-up post for corrections and never rename a published post heading.
3. **Agents write bodies natively**: Tooling (`new`) writes timestamps, anchors, links, and index rows, leaving a single-line placeholder so agents fill the body via native file edits with clear IDE diffs.
4. **Humans decide trade-offs**: Any architectural trade-off, scope change, rule edit, or ambiguity stops for human confirmation.

---

## 2. Core Protocol (Domain-Agnostic)

### 2.1 Repository Layout

```text
<project-root>/
├── CLAUDE.md                     # Entry-point collaboration rules
├── AGENTS.md                     # Pointer to CLAUDE.md for AGENTS.md-aware tools
├── docs/
│   ├── README.md                 # Documentation map & Markdown style rules
│   ├── progress.md               # Auto-generated overview (waiting on you, in progress, recent, open topics)
│   ├── glossary.md               # Shared terminology
│   ├── collab/
│   │   ├── roles.json            # Protocol version, language, and role definitions
│   │   ├── threads.md            # Thread index (open topics, closed topics, daily files)
│   │   └── threads/
│   │       └── YYYY-MM-DD.md     # Daily threads (rolls over to YYYY-MM-DD-2.md past 3,000 lines)
│   ├── reviews/
│   │   └── README.md             # Independent audit/review archive index
│   └── <role-folder>/            # Per-role plan & daily logs (or shared across roles)
└── .collab/                      # Machine-local state (auto-creates .gitignore "*", never committed)
```

### 2.2 Roles & Language (`docs/collab/roles.json`)

`roles.json` declares the protocol format version, the project's working language, and participating roles. Any number of roles and custom names are supported, and roles may either own separate folders or share one plan and log directory:

```json
{
  "version": 1,
  "language": "en",
  "roles": [
    {
      "name": "Backend",
      "agent": "Claude",
      "plan": "docs/backend/backend_plan.md",
      "log": "docs/backend/backend_log",
      "prefix": "B"
    },
    {
      "name": "Reviewer",
      "agent": "Antigravity",
      "plan": "",
      "log": "",
      "prefix": ""
    }
  ]
}
```

Safety & compatibility rules:

- `plan` and `log` must be relative paths resolving strictly inside the repository root (path traversal is rejected).
- Empty `plan` and `log` strings mark a role without its own plan/log (for example, an independent reviewer storing reports under `docs/reviews/`).
- **Backward compatibility**: Legacy array-only `roles.json` files remain readable and default to `zh-CN` when `language` is omitted.
- **Multilingual interoperability**: Writing follows the repository's `language`, while parsing merges keywords from all installed language packs (case-insensitive, optional colon). Mixed-language repositories parse cleanly without dropping posts. Changing `language` mid-project affects only newly written content.

### 2.3 Progress Table (`plan.md`) & Overview (`docs/progress.md`)

Each role's plan holds one main table plus a `Details` section, and the tool aggregates all plans and open threads into `docs/progress.md`:

- **Columns**: `ID | Raised | Item | Owner | Waiting on | Status | Order | Finished | Progress / next step | Details / source` (localized per language pack).
  - **`Owner` vs. `Waiting on`**: `Owner` is responsible for the item; `Waiting on` is whoever must act right now (a role name or `User`). Legacy 9-column plans without `Waiting on` remain fully supported—`new` maps columns dynamically by header, and `docs/progress.md` defaults empty/`—` turns to `Owner`.
- **Stable IDs**: Sequential per role prefix (e.g., `B01`, `B02`). New items append at the bottom; completed rows never move and IDs are never reused.
- **Status markers**: `⬜ Not started` · `💬 Discussing` · `🔨 In progress` · `👀 Awaiting acceptance` · `✅ Done` · `⏸ Paused` · `✖ Dropped` (status parsing relies on the leading icon; unrecognized statuses are surfaced at the top of `docs/progress.md` instead of being silently dropped).
- **Finished dates**: Write new dates as `YYYY-MM-DD`; legacy `MM-DD` values recover their year only if a matching full date appears in the same row's links, otherwise they sort after full-year entries without guessing.
- **Generated overview (`docs/progress.md`)**:
  - Begins with `<!-- aichat:generated -->` (existing handwritten files without this marker are never overwritten); omits timestamps and skips writing when unchanged; on merge conflicts, keep either side and let the next refresh regenerate it.
  - Refreshes automatically on `init`, `new`, and `notify` (never on `check`), or manually via `python -P -m aichat_mcp progress [repo]`. Update your plan before posting so the refresh picks up the latest state.
  - "Waiting on you" reads strictly from `Waiting on: User` (or localized `role.user`) in plan tables—never guessed from thread prose.
- **Details & archiving**: Long specifications live in the `Details` section with stable anchors (e.g., `<a id="b01"></a>`) and can be archived into daily logs once finished.

### 2.4 Handoff Threads (`docs/collab/threads/`) & Index (`threads.md`)

Threads are appended to `docs/collab/threads/YYYY-MM-DD.md` and roll over to `YYYY-MM-DD-2.md` once a file exceeds **3,000 lines** (including blank lines). Standard post format:

```markdown
<a id="short-anchor"></a>

### YYYY-MM-DD HH:MM:SS · Short Title · Role · Type

**Topic** `YYYY-MM-DD-short-slug`, first post (or `, replying to [Role · Type](link#anchor).`).

**Content** Problem statement, proposal, or confirmed decision.

**Impact and verification** Affected files, compatibility, and checks actually run.

**Next step** Who does what next and what needs human confirmation.
```

Parsing & stability rules:

- **Format-invariant anchors & timestamps**: Dates (`YYYY-MM-DD HH:MM:SS` or legacy `YYYY-MM-DD`), the `·` separator, `<a id="..."></a>` anchors, and filenames stay untranslated so sorting and cross-file links remain universal across languages.
- **Fenced code safety**: Headings inside fenced code blocks (```` ``` ````) are ignored.
- **Stable read keys**: Unread tracking uses `filename|heading|repeat_index`, not line numbers or body hashes, so formatting cleanups never trigger duplicate alerts.
- **Draft placeholders**: Posts created by `new` start with a localized placeholder line (e.g., `(TODO: <anchor>)` or `（待写：<anchor>）`). Until replaced with real content, other roles do not see the unfinished post in `check`, while the author gets a draft reminder. All language pack placeholders are recognized during parsing.
- **Index maintenance**: `docs/collab/threads.md` tracks open topics, closed topics, and daily files.

### 2.5 Daily Logs & Review Archives

- **Daily logs**: Appended to `<log-dir>/YYYY-MM-DD.md` (with the same 3,000-line rollover), summarizing what was done, how it was verified, and what was intentionally left untouched.
- **Independent reviews**: Grouped by initiation date under `docs/reviews/YYYY-MM-DD/` and indexed in `docs/reviews/README.md`.

---

## 3. Workflows & Domain Examples

> Currently, only the **`software`** workflow ships as a built-in template (`src/aichat_mcp/workflows/software/`). The research and writing rows below are **illustrative examples** showing how the domain-agnostic protocol can be adapted—not ready-made built-in templates.

| Domain | Example `roles.json` Roles | Plan & Log Layout | Typical Checks |
| --- | --- | --- | --- |
| **Software engineering (built-in)** | `Backend` / `Frontend` / `Reviewer` | Separate folders per side + `tests/README.md` | `pytest`, `pyright`, `markdownlint-cli2` |
| **Research / papers (example)** | `Literature` / `Experiments` / `Reviewer` | Shared `docs/plan.md` & `docs/log/` | Citation checks, data reproducibility |
| **Product / documentation (example)** | `Planner` / `Writer` / `Editor` | Shared `docs/plan.md` & `docs/log/` | Terminology, links, style linting |

---

## 4. Participating Manually (No Tooling Required)

1. **Read current state**: Inspect `CLAUDE.md`, `docs/collab/threads.md`, the latest `docs/collab/threads/YYYY-MM-DD.md`, and the relevant `plan.md`.
2. **Append a post**: Add a new post at the end of today's thread file using the Section 2.4 format with a unique `<a id="..."></a>`, and update `docs/collab/threads.md` if starting a new topic or daily file.
3. **Update progress & logs**: Update the item's row in `plan.md` and append a summary to today's log file.
4. **Lint Markdown**: Run `markdownlint-cli2 "**/*.md" "#docs/reviews" "#temp" "#src"` before handing off.

---

## 5. Machine-Local State (`.collab/`)

`.collab/` stores per-machine runtime state and auto-creates `.collab/.gitignore` containing `*`. Deleting `.collab/` never loses repository history:

| Path | Purpose | Compatibility & Safety |
| --- | --- | --- |
| `seen-<role>.json` | Stable keys of posts already read by `<role>` | First run surfaces the 10 most recent posts from other roles |
| `addresses.json` | Bound window handles or dedicated `cli` session IDs | Unknown fields are ignored on load for forward/backward compatibility |
| `rounds.json` | Consecutive auto-notify counter & global `stop` timestamp | Halts after 10 automatic handoffs; `stop` immediately cuts active chains |
| `cli/` | Background CLI job records (`*.json`, language-neutral state codes), raw logs (`*.log`), and temporary configs | Keeps the 50 most recent jobs/logs; isolates noisy CLI output from Git |
| `write.lock` | Cross-process exclusive write lock | Stale locks older than 60 seconds are reclaimed automatically |

---

## 6. Extending with Language Packs & Workflows

Protocol keywords, messages, and templates live outside the Python code in two directories:

- `src/aichat_mcp/languages/<lang>/` (built-in: `en/` and `zh-CN/`): shared `messages.json`, `words.json`, and workflow-agnostic starter templates under `template/`.
- `src/aichat_mcp/workflows/<workflow>/` (built-in: `software/`): `workflow.json` (localized default role names, folders, prefixes), `README.md`, and workflow-specific templates per language that override matching files from the language pack.

Adding a new language requires no code changes:

1. Create `src/aichat_mcp/languages/<lang>/` (for example `ja/`) and translate `words.json` from `en/words.json`. **Only `words.json` is strictly required**—missing `messages.json` and templates fall back deterministically to English while inserting your localized keywords (keep status emoji prefixes intact).
2. Optionally translate `messages.json`, `languages/<lang>/template/`, and workflow role names/templates under `workflows/software/` (built-in `en` and `zh-CN` are enforced to remain complete by tests).
3. Run `python -m pytest -q`; `tests/test_i18n.py` automatically validates key/placeholder parity, cross-language ambiguity, and an end-to-end run for every folder under `languages/`.

Pass `language` to `init` to choose a project's language (defaults to `AICHAT_LANG`, then OS locale, falling back to `en`). The `new` tool uses language-neutral `kind` values across all languages: `post`, `log`, and `plan`.
