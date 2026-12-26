# Working together on {{project}}

> **Status: first draft ({{date}}, waiting for the user's approval).**
> Everyone reads this file before starting work. It holds only rules and pointers; details live in the linked documents. Fill in the parts marked "To fill in" and delete the rules you do not need.
> To change this file, propose it in a [post](docs/collab/threads.md) first; the user approves the final text. Codex enters through `AGENTS.md`, which only points here.

## 1. Project map

| Path | What it is |
| --- | --- |
| To fill in | To fill in: code folders, one per line, with their purpose |
| `tests/` | Automated tests; see [`tests/README.md`](tests/README.md) for what each file guarantees |
| `temp/` | Temporary data, scripts that reproduce problems and diagnostic output; not in Git |
| `docs/` | Development documents, see section 2 |

## 2. Where the documents are

See the [document map](docs/README.md): who each document is for, what it covers and when it is updated.
Each side keeps what it did and what it plans in its own folder: backend in `{{backend_folder}}`, frontend in `{{frontend_folder}}`. Each has one plan and a set of work logs, and its other documents go there too. Review material goes into `docs/reviews/`.
For the terms we use, see the [glossary](docs/glossary.md).

## 3. Rules for everyone

- **Language**: replies, comments and documents are in English. Identifiers and file names stay as they are.
- **Markdown** style and the check before delivery are described in the [document map](docs/README.md#markdown-style).
- **The user wants to understand**: before changing logic or architecture, explain what changes, why, and what the trade-offs are. Start after the user agrees, and do not do everything in one go. Mechanical work (moving files, fixing imports, syncing documents) can be done right away; report the result.
- **Design decisions belong to the user**: give your reasons once, then follow the user's decision. If the user changes their mind, update the plan.
- **Announce changes with a wide effect**: for changes to what the user does, the meaning of data, module responsibilities or shared interfaces, explain the effect and trade-offs first and confirm them between the sides as described in section 7.
- **Plan first**: write changes to order, sequence or scope into the plan before you start.
- **Stay in scope**: do not skip steps or fix problems that were not listed. Note them and tell the user. If documents and code disagree, the code is right; tell the user.
- **Commits**: the user decides when to commit. Agents do not commit, push or remind the user to commit.
- **Edit code in place**, so that the user can see the diff.

## 4. Core architecture

- **Structure**: To fill in. State the layers, the direction of dependencies and which layer must not import which.
- **Deliberate design choices**: To fill in. List what should not be proposed for change, and why.

## 5. Backend

- To fill in: the modules the backend is responsible for, and their limits.

## 6. Frontend

- To fill in: the modules the frontend is responsible for, and their limits. In a project without a user interface, describe what this side actually does.

## 7. Between the sides

| Role | Who | What they do |
| --- | --- | --- |
| **User** | — | Makes design decisions, approves this file, accepts work in the real environment, decides when to commit |
| **Backend** | {{backend}} | Core logic, state and wiring, the meaning of public interfaces |
| **Frontend** | {{frontend}} | User interface, styling, interface text, wording of API documents and comments |
| **Reviewer** | {{reviewer}} | Reviews, verifies and suggests; does not change code directly |

**Where posts go**: discussions, notices, confirmations and deliveries are appended to `docs/collab/threads/YYYY-MM-DD.md`, one file per day. The [index](docs/collab/threads.md) lists the topics and the files by day and explains how to use them. If the AIChat tools are installed, start a post with `new`: the time, anchor, links and index are written for you and you only fill in the body. Use `notify` once if the other side has to act. After reading a "Review passed" or "Closing" post that leaves nothing for you to do, do not use `notify` again. Without the tools, write the post by hand in the format below, using the current system time to the second. Older posts that only have a date are still recognized.

```markdown
<a id="short-anchor"></a>

### YYYY-MM-DD HH:MM:SS · Subject · Backend · Proposal

**{{word:post.topic}}** `YYYY-MM-DD-short-topic`; in a reply, link the previous post.

**{{word:post.content}}** The question to discuss, the old and new interface, or the conclusion that was reached.

**{{word:post.impact}}** The files involved, compatibility, how it will be accepted, or the actual results.

**{{word:post.next}}**

- Reviewer: what to do, what still has to be confirmed, and which document the conclusion goes into.
```

- The third part of the heading is the **author**: Backend, Frontend or Reviewer.
- The fourth part is the **type**, one of these 8: Proposal, Reply, Confirmation, Notice, Delivery, Review passed, Changes needed, Closing. Put any remarks in the body. Decisions by the user are reported by the side concerned, as "decided by the user on MM-DD".
- **Next step** has one line per role; leave out roles with nothing to do. To notify someone, there must be a line for them; `notify` checks this.
- **Append only**: do not change posts by others. If you were wrong, write another post to correct it. Do not change a heading after posting.
- A **delivery** states which files changed, how interfaces changed, which checks were actually run with their results, and what has not been verified yet.

**Who changes which files** (the owner changes their own code; announce changes to shared files first):

| File | Kept by | What the others may do |
| --- | --- | --- |
| To fill in: backend code folders | Backend | Read only; propose changes in a post |
| To fill in: frontend code folders | Frontend | Read only; propose changes in a post |
| To fill in: types or interface definitions both sides depend on | To fill in | Propose; the owner makes the change once the interface is agreed |
| Program entry point, dependencies, `README.md` in the root | Shared | Write a post before changing them |
| `{{backend_folder}}` | Backend | Read only; report progress and open work in posts |
| `{{frontend_folder}}` | Frontend | Read only; report progress and open work in posts |
| `docs/collab/` | Everyone appends | Posts are append only; anyone may update the index |
| `tests/`, `tests/README.md` | Each side, for its own tests and rows | — |
| `docs/reviews/` | The reviewer adds reports, both sides add formal replies | For names see section 9 |
| `CLAUDE.md`, `AGENTS.md`, `docs/README.md` | Propose first; the user approves | — |

**How to change an interface**:

1. The proposing side states what changes into what, with default values, compatibility and the order of migration.
2. The other side confirms.
3. If data structures change, change the shared type definitions first and let the type checker find the places to update.
4. Each side changes its own implementation and tests.
5. Each side posts a delivery with its verification results. In a step-by-step migration, keep the old way working until the other side has switched and accepted it, then remove it.

## 8. Tests and verification

- **Commands**: To fill in: the test command and the type check command. After changing Markdown, run `markdownlint-cli2`.
- **Keep tests lean**: one test per kind of behavior, with the cases looped inside it. Assertions must be able to tell right from wrong. For logic changes, write the test first and make sure it fails before the change.
- **Real environment**: verify in the real environment what test doubles cannot cover, and note in the work log which environment was used.

## 9. After finishing a step

- **Work log**: append to today's `YYYY-MM-DD.md` in your own folder, with the time of completion to the second in the heading. Register a new daily file in the `README.md` next to it; `new` does this for you.
- **Plan**: change the status and "{{word:plan.turn}}" in the existing row of your main table, fill in the finish date and link the work log. Then update the current state and next item at the top. The format is described at the start of the plan. Change the plan before you write the post: the [progress page](docs/progress.md) is refreshed with the post.
- **Tests**: update `tests/README.md` when the covered behavior changes.
- **New volumes**: once a file of posts or work logs has more than 3000 lines, the next entry goes into `YYYY-MM-DD-2.md`, and so on.
- **Reviews**: each round gets a folder `docs/reviews/YYYY-MM-DD/` named after its start date; add a topic suffix for a second round on the same day. Reports, verifications and formal replies go into the same folder. A reply keeps the file name of the report and adds `_{{backend_mark}}_reply.md` for the backend or `_{{frontend_mark}}_reply.md` for the frontend. Register it in the [review index](docs/reviews/README.md).
- **End of a phase**: move the finished details from the plan into the work log unchanged, and leave only a link in the plan.
- **Ask before adding a document**: if it fits into an existing one, do not create a new one. Otherwise propose it in a post first, and register it in the [document map](docs/README.md).
