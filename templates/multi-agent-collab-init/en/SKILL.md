---
name: multi-agent-collab-init
description: Set up multi-agent collaboration in a new or existing repository when asked to follow the PlotLib approach to file ownership, plans, execution logs, discussion threads, and documentation checks.
---

# Set up multi-agent collaboration

Use these templates to give a repository a working collaboration model based on PlotLib as of 2026-12-04. Generate documents people can use immediately with the project facts available. Leave unresolved project-specific choices visibly marked.

For provenance, the PlotLib source documents are `CLAUDE.md`, `docs/README.md`, the kernel and GUI plans, the collaboration and review indexes, `tests/README.md`, and the GUI component reference.

## Scope

- Read the existing project guidance, file layout, configuration, and worktree. Use explicit project facts and group the questions that affect layout, ownership, or shared interfaces. Record other unknowns as “TBD (reason).”
- For an existing repository, make focused merges. Preserve file names, stable identifiers, links, and edits in progress. Re-read shared files before writing. Use the thread to agree who edits first when another agent has work in progress.
- Limit initialization to collaboration documents, configuration, and approved empty scaffolding. Git initialization, commits, and pushes are outside this workflow. Tool installation, external messages, and collaboration automation require separate authorization for the action.
- Mark a new `CLAUDE.md` as an initial draft awaiting user approval. Check changed Markdown under the project's shared rules and report actual results.

## Roles

Use the names and responsibilities chosen by the user. “Frontend” can mean CLI, user-facing documentation, or another module in a project without a graphical interface.

| Role | Owns | Handoff |
| --- | --- | --- |
| User | Design choices, approval of collaboration rules, real-environment acceptance, and commit timing | Confirms decisions and scope |
| Backend, for example Claude | Domain logic, state and actions, integration, services, core plan, initial API docstrings | Provides API semantics, defaults, errors, and compatibility |
| Frontend, for example Codex | User-facing UI or CLI, components, styling, copy, localization, previews, interface plan, published API docs, and editorial review | Maintains the assigned contract files only when agreed |
| Independent reviewer | Review, retest, and proposal materials | Files review artifacts in the archive. The owning agent implements changes |

## Step 1. Gather project inputs

Use information the user already provided and facts from the repository.

1. **Project**. Name, root, language and version, package layout, and the date for the initial entry. Keep verifiable dates for existing work.
2. **Roles, working language, and ownership**. Identify frontend and backend paths, the owner of each shared contract, jointly edited files, and optional independent reviewers. Use the agreed language for replies, comments, and documents. Preserve the role tokens and fields recognized by any existing thread parser.
3. **Plans**. A single domain uses `docs/plan.md` and `docs/log/` with a prefix such as `A`. Multiple domains use `docs/<domain>/<domain>_plan.md` and a corresponding `<domain>_log/`. Each has a maintainer and stable prefix. Rank scheduled work across plans with a single execution sequence.
4. **Architecture**. Record layers, allowed dependency directions, and intentionally preserved decisions. Point to the relevant architecture section.
5. **UI**. If applicable, record framework, supported languages, fallback language, catalog, styles, and preview commands.
6. **Checks**. Record the actual test, type-check, documentation-build, and Markdown commands. Specify their scope.
7. **Platform validation**. Identify offscreen tests, native desktop checks, optional programs, and scripts tested through a harness.
8. **Existing materials**. Inventory design and review sources and prototypes. Record which files the user authorized you to copy or link. Preserve originals by default. Archive a recorded round under its original start date. Record provenance when the date is unknown.
9. **Review cadence**. Confirm whether the project follows “explain, read, decide, test, implement, verify, record” for logic and architecture changes.

## Step 2. Prepare the root files

### `AGENTS.md`

Use this for a new file. Preserve existing entry points in an established repository.

```markdown
# AGENTS.md

Before editing, read [CLAUDE.md](CLAUDE.md) for file ownership, collaboration threads, validation, and handoff rules.

CLAUDE.md holds the shared collaboration rules. This file points to them.
```

### `.markdownlint.jsonc`

Merge with the existing shared configuration when present.

```jsonc
{
  // A dated thread can go directly from its title to level-three posts.
  "MD001": false,
  // Wrap prose and tables for readability.
  "MD013": false,
  "MD024": { "siblings_only": true },
  // Preserve stable anchors and table-cell breaks.
  "MD033": { "allowed_elements": ["a", "br"] },
  // Standalone bold post labels are intentional.
  "MD036": false,
  "MD060": { "style": "compact" }
}
```

### `.gitignore`

Preserve existing patterns. Add temporary, cache, build, environment, or generated documentation paths that the project actually uses. Ignore `.collab/` when local collaboration state is stored there.

### `CLAUDE.md`

A new project uses the nine sections below. Fill the brackets with project facts. An existing repository keeps approved section numbers, links, and entry points. Tailor the relevant sections to a single domain, a project without UI, or a project without published API docs.

````markdown
# [Project] collaboration guide

> **Status: Initial draft ([YYYY-MM-DD]), awaiting user approval.** After approval, record the decision date and the discussion topic.
> Read this guide before starting. It holds shared rules and links to maintained details.
> Propose changes in docs/collab/threads.md. The user approves project-wide rules. AGENTS.md points here.

## 1. Project map

| Path | Purpose |
| --- | --- |
| `[core path]` | [Core responsibility] |
| `[UI, CLI, or second module]` | [Responsibility and relevant owners] |
| `tests/` | [Test areas and shared fixtures]. See [the test guide](tests/README.md). |
| `temp/` | Task-specific reproductions and diagnostic output. |
| `docs/` | [Plans and logs], [collaboration index](docs/collab/threads.md), [review archive](docs/reviews/README.md), and [API source if applicable]. |

## 2. Documentation

The [documentation map](docs/README.md) lists each file, its readers, and when to update it. Each domain maintains a plan and dated execution logs. Use the [glossary](docs/glossary.md) for project terms.

## 3. Shared working rules

- Use [working language] for replies, comments, and documents. Keep code identifiers and file names unchanged.
- Follow the [Markdown style and checks](docs/README.md#markdown-style).
- Explain significant logic or architecture changes, their impact, and trade-offs before implementation. The user decides design choices. Routine mechanical edits can proceed within scope.
- Coordinate changes to user workflows, data semantics, ownership, and shared interfaces under section 7.
- Keep work within the agreed scope. Report mismatches between code and documentation and use the current implementation as evidence of actual behavior.
- Reflect approved changes to scope and sequencing in the plan. Record the work in the dated log after verification.
- Preserve reviewable diffs. The user decides when to commit or push.

## 4. Core

- Record [layers and dependency directions] and [intentional design decisions]. Consult [the core architecture section] before proposing structural changes.
- Use the agreed review cadence for logic changes. Changes needed by a caller follow the core project's review process.
- Write public docstrings in [style, for example numpydoc] with parameters, outputs, exceptions, and examples where appropriate. Put development history in the log. Run the documentation build when public documentation changes.
- [Documentation owner] maintains API sources, build workflow, and editorial quality. The implementation owner supplies the initial docstrings and verifies semantics, defaults, exceptions, and compatibility.
- In API handoffs, list affected objects, signature and default changes, errors, and migration instructions.

## 5. Backend responsibilities

- Record [passive view → integration → state → core] where relevant. Keep the state layer independent of the UI framework.
- Identify backend modules, which can run without UI dependencies, and the matching plan or module table.
- Validate and prepare new state before committing it. Notify observers after success. Keep stable identifiers and preserve prior state when a command fails.
- Report operation failures as operation errors. Report failures in refreshing an already committed view separately.
- Keep transient selection, open dialogs, and window state in the UI or integration layer.

## 6. Frontend responsibilities

- Maintain [entry points, components, styles, localization, previews]. [Agreed owner] maintains shared contract types, with both sides confirming interface semantics.
- Refresh from plain data and emit operations through signals or the framework equivalent. Suppress change callbacks during refresh. Keep drafts in their window and bind actions to stable item IDs.
- Define signals, accepted payloads, optional fields, and defaults in the component interface reference and the corresponding code.
- Reuse shared styles and let the layout system manage sizes. Preserve selection, disabled states, and keyboard focus. Give icon-only controls tooltips and accessible names. Add new visible states to the project's preview entry point.
- Maintain [base language] and [translations] together. Use stable semantic keys, complete sentences, and named placeholders. Pass user input, option values, and diagnostic details through unchanged. See [the component localization guide].

## 7. Coordination

Append posts to `docs/collab/threads/YYYY-MM-DD.md` using the post's date. After 3,000 lines, add another file for that date with suffix `-2`, then `-3` as needed. Register new files and topic states in [the thread index](docs/collab/threads.md).

```markdown
### YYYY-MM-DD · Topic · Frontend or Backend · Proposal / Reply / Confirmation / Notice / Delivery

**Topic** `YYYY-MM-DD-short-topic-id`. Link to the first post when replying.

**Details** State the question, old and new contracts, or confirmed result.

**Impact and validation** Name affected paths, compatibility, checks, and actual results.

**Next step** Name the next owner, pending decision, and document to update.
```

Reuse the topic ID across dates. Keep discussions about independent reviews in the same thread system. Link formal review responses kept in the review archive. Update the component reference, shared contract, or this guide when the respective decision is approved.

| File or area | Maintainer | Other participants |
| --- | --- | --- |
| [Frontend code] | Frontend | Propose changes in the thread |
| [Backend code] | Backend | Propose changes in the thread |
| [Shared contract] | [Agreed owner] | Suggest changes and confirm compatibility |
| [Localization catalogs] | Frontend | Backend may add integration keys in every supported language and post a notice |
| [Entry point and build metadata] | Joint | Announce proposed edits before writing |
| [Component reference] | Frontend, with agreed backend sections | Each owner updates the finalized contract details |
| [Core and UI plans] | Relevant domain owners | Share progress or schedule changes in a thread |
| `docs/collab/threads/` and the index | Both | Append posts and update index entries |
| [Domain logs] | Each work owner | Append their own entries and register new volumes |
| `tests/` and `tests/README.md` | Matching code owners | Update the associated coverage summary |
| `docs/api/` and publication workflow | [Documentation owner] | Implementation owner supplies technical changes |
| Docstrings and comments | Implementation owner for semantics, documentation owner for editorial wording | Coordinate edits to work in progress |
| `CLAUDE.md`, `AGENTS.md`, and `docs/README.md` | User-approved shared rules | Propose changes in a thread |

Before touching a shared file or another owner's in-progress work, agree who edits and when. Use the latest post for dependencies and handoff status.

1. Propose the change to a signal, method, field, command, or result. Include defaults, compatibility, and migration order.
2. The receiving side confirms.
3. The contract owner updates shared types and the interface reference first when the payload changes. For a signature-only change, update the corresponding definition and reference.
4. Each side implements and tests its own changes.
5. Each side posts validation results. For a phased migration, retain existing calls until their replacements are accepted. For an incompatible switch, coordinate the update in one step.

## 8. Testing and validation

- Run [tests], [scoped type checks], and [documentation build] where applicable. Use the agreed Markdown command for documentation changes.
- Use tests that distinguish outcomes using values, order, or state. For a regression, confirm that a targeted test fails before applying the fix when practical.
- Record [offscreen setup, native-dialog handling, teardown, render markers, and external test dependencies] that apply to this project.
- Check affected UI states at normal and minimum supported sizes and in the base language plus a long applicable translation. Look for clipping, overlap, focus, and keyboard behavior. Record what each kind of validation actually covered.
- Use real-environment acceptance checks where a substitute cannot exercise native behavior.

## 9. After each task

- Append execution notes to the appropriate YYYY-MM-DD log and register new dated volumes in its README. Use the same 3,000-line rollover convention as threads.
- Update the original plan row and the summary at the top. Keep a single chronological table per plan with stable IDs and the seven agreed statuses. Proposed date controls row order. The Schedule column records the shared execution sequence. Write — for an unscheduled item.
- Keep an item in its domain's plan once. Update it in place, and on completion add its actual completion date and a link to the execution record. Archive the completed design details in the dated log.
- Update tests/README.md when tested behavior changes.
- File independent review artifacts under `docs/reviews/YYYY-MM-DD/` using the round's start date. Add a short suffix for another round that day. Keep reports, supplements, retests, and formal responses together. Use the agreed role suffixes for responses (PlotLib uses `_gpt_reply.md` and `_claude_reply.md`). Register the round and new materials in the review index. Coordinate the work in threads.
- Extend an existing document when it already owns the subject. Use the documentation map to register new documents and relocated sections.
````

## Step 3. Set up docs and tests

### Layout

```text
docs/
  README.md                   Documentation map
  glossary.md                 Project terminology
  plan.md                     Single chronological plan table
  log/README.md                Execution-log index
  log/YYYY-MM-DD.md            Dated execution notes
  collab/threads.md            Collaboration index
  collab/threads/YYYY-MM-DD.md Dated posts
  reviews/README.md            Independent review index
  reviews/YYYY-MM-DD/          Review artifacts and formal replies
```

For several domains, use `docs/<domain>/<domain>_plan.md` and `docs/<domain>/<domain>_log/`. If there is a UI, add `docs/<ui-domain>/<ui-domain>_components.md`.

### `docs/README.md`

````markdown
# Documentation map

[CLAUDE.md](../CLAUDE.md) is the entry point for collaboration rules.

## Layout

```text
[Copy the project's actual documentation tree and label each path.]
```

## Types of information

| Type | Purpose | Maintenance |
| --- | --- | --- |
| Current state | Architecture, interfaces, progress, next work | Keep current and link to historical details |
| Record | Decisions, implementation notes, and verification | Append entries and retain source links |
| Reference | Usage, terminology, and API documentation | Update as the relevant behavior changes |

Assign each fact one home and link from other documents.

## Document inventory

| Document | Readers | Purpose | Type | Update when |
| --- | --- | --- | --- | --- |
| [CLAUDE.md](../CLAUDE.md) | Everyone | Shared collaboration rules | Current state | The user approves a rule change |
| [AGENTS.md](../AGENTS.md) | Tools and agents | Entry point | Current state | The entry point changes |
| [Glossary](glossary.md) | Everyone | Project terms | Reference | A term is added or renamed |
| [Plans and owners] | User and domain owners | Progress and open designs | Current state | Work or sequencing changes |
| [Log indexes] | User and domain owners | Dated records | Record | Work is verified or a volume is added |
| [Thread index](collab/threads.md) | Project participants | Dated coordination and topics | Record | A topic changes or a day file is added |
| [Review archive](reviews/README.md) | Project participants and reviewers | Reports, retests, and formal replies | Record | Review artifacts are added |
| [Test guide](../tests/README.md) | Contributors | Tested behaviors and commands | Current state | Coverage changes |

## Maintenance

- Append the result of each completed task to its dated log and update the matching plan row.
- Discuss work in dated threads. Keep approved contracts and project-wide rules in their owning documents.
- Archive original review materials by round and add relative links to their index.
- Record old locations when moving files or public anchors.

## Markdown style

Use the shared [.markdownlint.jsonc](../.markdownlint.jsonc). Use one top-level title and ordinary heading progression. Dated threads may go from the date title directly to level-three posts. Leave a single blank line around headings, lists, tables, and code fences, and one final newline.

Start each list item on its own line. Align continuation lines and children to the parent's text: two spaces for `-`, three for `1.`, and four for `10.`. Apply a scoped MD029 exception when historic numbering must survive.

Use compact tables with `| A | B |` and `| --- | --- |`. Match the header's cell count, use — for an empty entry, use `<br>` for a cell break, and escape a literal pipe as `\|`. Label code fences with a language. Use descriptive relative links and stable anchors.

Use the project checker on changed files before delivery. Confirm links and anchors after moves. Preserve third-party originals in their source format.

```powershell
markdownlint-cli2 "docs/plan.md"
markdownlint-cli2 "**/*.md" "#docs/reviews" "#temp" "#build" "#dist"
```

## Old locations

| Former location | Current location |
| --- | --- |
| — | — |
````

### `docs/glossary.md`

Use one title and a short note indicating the date and source of vocabulary decisions. Record terms, meanings, and corresponding identifiers, including legacy names where needed. Include shared workflow terms such as topic ID, delivery, schedule, and execution record.

### Plan

````markdown
# [Domain] plan

> Maintainer: [owner]. [Related plans, log index, and thread index].
> Append to one table by proposed date. Keep stable IDs, update rows in place, and put cross-domain execution order in Schedule.

**Current state ([YYYY-MM-DD])** [Delivered scope, latest observed results, and remaining acceptance checks].

**Next item** [Rank and linked ID, or —].

## 1. Main table

| ID | Proposed | Item | Owner | Status | Schedule | Completed | Progress / next step | Detail / evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| <a id="x01"></a>X01 | [YYYY-MM-DD] | [Item] | [Owner] | ⬜ Not started | — | — | [Next action] | [Details](#x01-detail) |

Use these states: ⬜ Not started, 💬 Discussing, 🔨 In progress, 👀 Awaiting acceptance, ✅ Done, ⏸ Paused, ✖ Cancelled.

## 2. Working agreements

| Step | Action |
| --- | --- |
| Explain | State the problem, intended change, and timing |
| Read | Point to relevant files and symbols |
| Decide | Record the user's choice and the reason |
| Test | Add a check that distinguishes the intended behavior |
| Implement | Change the agreed scope |
| Verify | Run the applicable checks and confirm acceptance criteria |
| Record | Update the plan row and append the dated log |

## 3. Architecture

[Layers, module ownership, dependency limits, and intentionally preserved choices.]

## 4. Details

<a id="x01-detail"></a>

### X01 · [Item]

- Background and dependency.
- Agreed decision and date.
- Acceptance criteria.
````

### Execution logs

Create an index grouped by date, linking the matching plan and each daily log.

```markdown
# [Domain] execution log index

| Date | Record | Contents |
| --- | --- | --- |
| — | — | Register the first daily log after work is verified |
```

Use `# YYYY-MM-DD [Domain] execution log` in each daily volume. Append each finished task under `## [ID] · [Item] ([YYYY-MM-DD])`. Capture the approved approach, affected behavior, checks, results, and outstanding acceptance or handoff. Move the original design details from the plan to this entry on completion and link them from the plan row.

### Collaboration threads

```markdown
# Collaboration index

Append to the dated thread file. The first author creates the volume with the date title and a reference to the current CLAUDE.md coordination section. Register later volumes as needed.

## Active topics

| Topic ID | Description | Status | First post |
| --- | --- | --- | --- |
| — | — | — | — |

## Closed topics

| Topic ID | Description | Closed | First post | Last post |
| --- | --- | --- | --- | --- |
| — | — | — | — | — |

## Daily volumes

| Date | File | Contents |
| --- | --- | --- |
| — | — | — |
```

Use proposal, reply, confirmation, notice, and delivery posts. Reuse the topic ID, link to the first post, and append corrections separately. The final author moves the index entry to Closed topics. Use local anchors within a file and relative paths across volumes.

Before taking over a shared change, read the latest post, identify the editor and affected files, and agree on the handoff. Pause affected work while another agent holds those files. Treat automatic notifications as reminders and use the Markdown post as the record.

A delivery post names changed files, applicable contract and compatibility changes, actual checks and results, pending acceptance, and the next owner. Keep targeted, full-suite, and unrun checks distinguishable.

### Review archive

```markdown
# Independent review archive

Find the original report, supplemental material, retests, and formal replies by review start date. Track discussion, scheduling, and implementation in the collaboration threads.

| Start date | Review scope | Materials |
| --- | --- | --- |
| — | — | — |
```

Preserve provenance and original historical references. For supplied baseline material, copy only authorized files into the relevant round, describe their source in that round's index, and register it in the top-level index. Link cross-date retests to the original round.

### `tests/README.md`

````markdown
# [Project] test guide

**Current state ([YYYY-MM-DD])** [Latest actual validation, or “not run”].

## Running tests

| Command | Purpose |
| --- | --- |
| [Full suite command] | Run the whole suite |
| [Targeted command] | Run the affected tests |

### Temporary development files

Use a task-specific ignored directory for temporary data, reproductions, screenshots, and package probes. Use `tests/` for permanent fixtures. For pytest, use a fresh base directory each run because pytest may replace it.

```powershell
New-Item -ItemType Directory -Path 'temp' -Force | Out-Null
$testRun = Join-Path 'temp' ('pytest-' + [guid]::NewGuid().ToString('N'))
python -m pytest -q --basetemp $testRun
```

Use the project's cleanup policy after confirming work has ended. For a hung run, stop only the process or tree started for that run.

## Files and behaviors

| Test file | Module | Behavior covered |
| --- | --- | --- |
| — | — | — |

## Regressions

[Describe the failure, cause, and covering test.]

## Manual acceptance and gaps

[Describe behavior that automated checks do not cover and the environment needed.]

## Test conventions

Keep tests with their corresponding modules. Use small realistic synthetic inputs and assert behavior, such as actual values and order. Check raised exceptions within a single call. Replace file dialogs and other UI boundaries with test doubles when appropriate. For a bug, reproduce it with a failing test before fixing it when practical. Update the inventory when coverage changes.
````

### Component reference

For a UI project, the frontend maintains the component reference with the following sections.

1. Shared component rules for ownership, passive data refresh, actions, drafts, and stable IDs.
2. Options with separate display labels and wire values.
3. Component inventory with purpose and status.
4. Finalized interface table with signals, methods, payload fields, defaults, and optional fields. Record which backend-owned conversion notes belong here.
5. Localization covering catalog location, base-language fallback, stable keys, named placeholders, and unchanged user data. Verify key and placeholder parity, long copy, clipping, and actual startup or preview commands.
6. Links to relevant coordination topics.

## Step 4. Add empty scaffolding when needed

In an empty project, create only the minimum requested package, shared contract placeholder, and matching tests directory after the structure is agreed. In Python, a package may have a one-line module docstring. Add `conftest.py` when the project has shared fixtures. Business implementation is a separate task.

## Step 5. Verify

Use the project's existing tool from the repository root.

```powershell
markdownlint-cli2 "**/*.md" "#docs/reviews" "#temp" "#build" "#dist"
markdownlint-cli2 "docs/reviews/README.md"
```

In an existing repository, prioritize the files changed for this task. Check new review indexes and formal replies by file path while preserving original review artifacts. Verify relative links, anchors, and section numbers across the guide, indexes, and daily headers. Apply the actual project checks to any scaffolding. Record passed, failed, and unrun checks separately.

## Step 6. Deliver

List created or merged files, the reviewable changes, actual validation results, and unresolved choices. Leave the guide ready for user approval. Suggest the first discussion topic, usually the ownership and shape of a shared contract.
