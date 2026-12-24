# Multi-agent project setup prompt

[简体中文](../PROMPT.md)

> Use this when the agent does not have the `multi-agent-collab-init` skill installed. Fill in the bracketed fields and send the fenced block.
> The inputs correspond to step 1 of [the skill](SKILL.md). Mark unresolved choices as “TBD.” The agent will ask about choices that affect the setup.
> Based on PlotLib's collaboration practices as of 2026-12-04.

```markdown
Read [template directory]/SKILL.md, then set up multi-agent collaboration in my new or existing repository. Create or merge the applicable files: CLAUDE.md, the AGENTS.md entry point, .markdownlint.jsonc, .gitignore entries, the documentation map, glossary, plans, execution logs, thread index, review archive, UI component reference, and tests/README.md. Add source scaffolding only when needed for a new project.

Project information:

1. Project: [name], [repository root], [language and version], [build or package layout], [YYYY-MM-DD].
2. Roles, working language, and file ownership:
   - Backend: [agent and owned paths].
   - Frontend: [agent and owned paths].
   - Working language: [language for replies, comments, and documents; any fields an existing thread parser requires].
   - Shared contracts: [files and maintainer; who proposes changes].
   - Jointly edited files: [files to announce before editing].
   - Independent review: [none, or who reviews and where materials come from].
3. Plans: [one domain at docs/plan.md with a prefix such as A, or the domains, plan owners, and distinct prefixes].
4. Architecture: [layering, dependency boundaries, and intentional design constraints].
5. UI: [none, or framework, base language and translations, catalog and stylesheet paths, and preview commands].
6. Checks: [tests], [type checks], [documentation build or not applicable], [markdownlint-cli2 invocation].
7. Platform checks: [offscreen mode, native desktop checks, dependencies for optional tests, and scripts that should be exercised through tests].
8. Existing materials: [source paths, files to link or archive, and authorized handling of prototypes]. Preserve originals by default.
9. Review cadence: [explain, read, decide, test, implement, verify, record, or my preferred process].
10. For an existing repository: [which collaboration files already exist and which may be edited].

Follow the information already provided. Ask together about unresolved choices that affect this setup and record other unknowns as TBD. For an existing repository, inspect and minimally merge the files while preserving existing identifiers and links. Flag merge choices that genuinely need approval before editing dependent files.

Limit the work to collaboration documents, configuration, and approved empty scaffolding. Leave Git initialization, commits, pushes, and external notifications to the user. Mark a newly created CLAUDE.md as an initial draft awaiting user approval.

Use the existing Markdown checker on changed files. Verify relative links, anchors, and section references. Report the files, checks that actually ran and their outcomes, open decisions, and a suggested first collaboration thread.
```
