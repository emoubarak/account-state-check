---
name: account-state-check
description: Look at the real deployed staging app with a fast browser agent (jev), signed in as a chosen account state (free, paid, lapsed, team member, admin, anonymous), and verify what the app shows and allows against the database, not against the agent's own "done". Use when a ticket is about what a plan, role or account state can see or do in the UI (paywalls, plan limits, permissions, cross-account isolation), to reproduce a bug report on a real account state, to confirm a fix on staging or on a local dev server before closing it, or to take before/after screenshots for a ticket. On demand only, never in CI, never against production.
license: MIT
---

# account-state-check

`account-state-check --help` is the reference. The full guide, with the rules for writing personas and hooks, is
`SKILL.md` at the root of the repository (two folders up from this file); read it before the first run in a project.

| Need | Command |
|---|---|
| Set up a project | `account-state-check init` |
| Is it wired | `account-state-check doctor --login PERSONA` (no model calls) |
| One look | `account-state-check ask --as free --goal "..."` |
| Standing checks | `account-state-check audit [--only k1,k2]` |
| Delete kept throw-away accounts | `account-state-check cleanup` |

Never against production. On demand only, never in CI.
