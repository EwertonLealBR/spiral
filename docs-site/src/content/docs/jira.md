---
title: Jira tracker
description: Spiral's work tracker — project SPR, the category epics, Story/Bug ticket types and summary prefixes.
---

Work is tracked in Jira Cloud at [spiralfactory.atlassian.net](https://spiralfactory.atlassian.net), project **Spiral** (key `SPR`), on [board 2](https://spiralfactory.atlassian.net/jira/software/projects/SPR/boards/2?filter=&groupBy=none) and its [backlog](https://spiralfactory.atlassian.net/jira/software/projects/SPR/boards/2/backlog).

Tickets are `SPR-<n>`. The board workflow is three columns: `To Do` → `In Progress` → `Done`.

## Ticket types

| Type | Level | Use |
| --- | --- | --- |
| **Epic** | Category | One epic per Spiral category (table below). Every activity ticket belongs to one. |
| **Story** | Activity | A feature or unit of work delivering part of a category. |
| **Bug** | Defect | An issue or incident to fix inside a category. Not yet enabled in the team-managed project; the 10 mirrored issues are all Stories for now. |
| Subtask | Breakdown | Optional split of a story or bug. |

Priority follows the GitHub label scale: `P0-critical` → Highest, `P1-high` → High, `P2-normal` → Medium, `P3-low` → Low.

## Categories (Epics)

Fourteen category epics, one per area of the repo:

| Prefix | Epic | Scope | Key |
| --- | --- | --- | --- |
| `[APP]` | App | Human-facing clients: desktop (egui/macOS), web dashboard UI, mobile/companion | SPR-14 |
| `[DESIGN]` | Design | UI/UX and product design: tokens, logo/icons, theme, component kit, motion, onboarding, visual review, accessibility | SPR-15 |
| `[RUNNER]` | Runner | Agent execution: spawn/launch, engine adapters, subprocesses, retry, resume, teardown | SPR-16 |
| `[STORE]` | Store | Trace store, state fold, JSONL/SQLite persistence, migrations, indexes, pagination | SPR-17 |
| `[SECURITY]` | Security | Credentials, tokens, OAuth, secrets, redaction, sandbox/isolation, permissions | SPR-18 |
| `[MODELS]` | Models | Model catalog, providers, fallback chains, context/compaction, cost, quota, budgets | SPR-19 |
| `[QUEUE]` | Queue | Queueing, scheduling, cron, dispatch, concurrency, wake/admission, fairness | SPR-20 |
| `[WORKSPACES]` | Workspaces | Worktrees, git operations, branches, checkout, repository identity | SPR-21 |
| `[INTEGRATIONS]` | Integrations | GitHub/forges, CI checks, webhooks, MCP, trackers | SPR-22 |
| `[OPS]` | Ops | Release, packaging, installer, self-update, observability, diagnostics, health | SPR-23 |
| `[VERIFY]` | Verify | Independent verifier, scorecards, DQS, merge gates, rubrics | SPR-24 |
| `[FLEET]` | Fleet | Multi-host, SSH, pairing, relay, placement | SPR-25 |
| `[ORCHESTRATION]` | Orchestration | Subagents, delegation, agent-to-agent messaging, memory/skills, intake/triage | SPR-26 |
| `[CLI & DOCS]` | CLI & Docs | `spiral-cli`, YAML/factory config, docs, ADRs, design system | SPR-27 |

## Summary format

Every ticket summary starts with its category prefix in square brackets, then the original title:

```text
[STORE] Span schema and the append-only JSONL trace store
[STORE] Ingest the issue-agent daemon log and ledger into the trace store
[INTEGRATIONS] GitHub ingest adapter behind a trait (pull requests, CI, merges, releases)
[APP] Desktop app shell: spiral-app crate, pure app state in core, headless UI tests
```

The GitHub issue number is not in the summary — it lives in the description footer next to the source link.

## Mirrored from GitHub

Spiral's backlog is mirrored from [masoudghanbarii/spiral issues](https://github.com/masoudghanbarii/spiral/issues):

- Exact duplicate titles are dropped before import (1,841 GitHub issues → 1,817 unique).
- Description carries the original issue body converted to Jira ADF, plus a footer with the source URL, GitHub state, open date and labels.
- Labels: `github`, `gh-<number>`, and the original GitHub labels (e.g. `enhancement`, `P2-normal`, `bug`).
- GitHub `bug`-labelled issues map to **Bug** once that type is added to the project; everything else is **Story**. Both attach to the ticket's category epic.

| GitHub issue | Jira key | Type | Epic | Summary |
| --- | --- | --- | --- | --- |
| [#12](https://github.com/masoudghanbarii/spiral/issues/12) | SPR-6 | Story | Store | `[STORE] [ADR-0001 F2] Span schema and the append-only JSONL trace store` |
| [#16](https://github.com/masoudghanbarii/spiral/issues/16) | SPR-10 | Story | Integrations | `[INTEGRATIONS] [ADR-0001 F6] GitHub ingest adapter behind a trait` |
| [#24](https://github.com/masoudghanbarii/spiral/issues/24) | SPR-13 | Story | App | `[APP] [ADR-0001 A1] Desktop app shell: spiral-app crate` |

## Current state (2026-12-20)

- Project renamed from `KAN` "Spiral Board" to `SPR` "Spiral".
- All 14 category epics created (SPR-14 to SPR-27).
- First 10 mirrored issues imported as Stories (SPR-4 to SPR-13) and attached to their epics.
- The project is team-managed: its issue types are Epic, Story, Task and Subtask. Adding the **Bug** type is done once in project settings → Issue types (or by recreating the project as company-managed, which has Bug built in).
