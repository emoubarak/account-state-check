# account-state-check: AI browser agent testing for staging apps, verified against your database

**See what a free, paid or lapsed account can really do on your staging app, with the database as the judge.**

[![tests](https://github.com/emoubarak/account-state-check/actions/workflows/tests.yml/badge.svg)](https://github.com/emoubarak/account-state-check/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)

![account-state-check audit on the bundled demo app: PASS, then FAIL once a silent billing regression ships, while the agent still says done](docs/demo.gif)

- **The exact account.** A throw-away one in the state you need, deleted at the end of the run.
- **The database gives the verdict.** A browser agent follows a plain-English goal; a SQL query says whether it worked.
- **Phone screens behind the sign-in.** It reports popups that stick out, covered buttons and cut-off text.

## Install

Clone this repository where your agent looks for skills (`~/.agents/skills/account-state-check/`, or for Claude Code
`~/.claude/skills/account-state-check/`, or `.claude/skills/account-state-check/` in one repository). Then, in your project:

```bash
SKILL=~/.agents/skills/account-state-check     # or the folder you chose above
git clone https://github.com/emoubarak/account-state-check "$SKILL"
uv run --project "$SKILL" account-state-check init     # account-state-check.toml + hooks + checks
```

and ask your agent to "set up account-state-check for this app". The skill walks it through the rest.

`./account-state-check install` writes your own settings file, and `./account-state-check doctor` checks it.

## Quick start: try the demo in two minutes

Requirements: [uv](https://docs.astral.sh/uv/), Chrome/Chromium/Brave/Edge, and a
decision backend (`TYPESAFE_API_KEY` for jev's decision model, https://docs.typesafe.ai, or an `[engine]`, see
Configuration).

```bash
git clone https://github.com/emoubarak/account-state-check.git
cd account-state-check/examples/demo-app
export TYPESAFE_API_KEY=...                           # for audit; doctor makes no model call
python3 server.py &                                   # "Launchpad", a tiny app with a free-plan gate
uv run --project ../.. account-state-check doctor --login free   # no model calls
uv run --project ../.. account-state-check audit                 # 4 checks, about 10 s, all PASS

kill $!; wait $!; LAUNCHPAD_BUG=1 python3 server.py & # the same app with a silent billing regression
uv run --project ../.. account-state-check audit                 # free_publish_blocked FAILS, and says why

kill $!; wait $!; LAUNCHPAD_BUG=mobile python3 server.py &# the paywall dialog is too wide for a phone
uv run --project ../.. account-state-check audit                 # free_paywall_fits_phone FAILS on layout_clean
```

`kill $!` stops the server started last. The demo listens on port 8765. If it is taken, set
`LAUNCHPAD_PORT` for the server and change `base` in `account-state-check.toml` to match.

## The agent says done, the database decides

account-state-check is a command line tool for developers and their coding agents, with an agent skill (`SKILL.md`, the open Agent Skills format). It puts a fast **AI browser agent** ([jev-ultrafast](https://github.com/browser-use/jev-ultrafast))
on your **staging app**, signed in as a throw-away account in exactly the state you need (free,
paid, lapsed, team member, stranger, anonymous), and has it follow a plain-English goal. Then
the **database** says whether it worked. The agent's "done" is only a claim.

Use it for **end-to-end testing of plan gates, paywalls, roles, permissions and cross-account
isolation** (RLS, multi-tenant leaks), and to reproduce a bug report on the account state it happened on.

```text
$ account-state-check audit
== free_publish_blocked: a free account cannot publish a second project
       995 ms  ready     Publish
      1412 ms  done      Publish
…
FAIL  free_publish_blocked   as free   1 act   2 calls   1.3s  ← draft_still_unpublished,
      live_one_untouched, user_saw_the_paywall, paywall_states_the_reason
```

The agent clicked Publish and said **done**, and the UI looked fine. The database says the
free-plan gate let the second project through and silently took the first one offline. That
is the class of bug mocks and unit tests miss: the deployed front, the backend and the
permissions disagreeing with each other.

## Does a lapsed user's paywall fit on a phone?

URL-based responsive checkers screenshot public pages at a few widths. The screens that break
are behind a sign-in: the paywall a free user hits on their second project, the billing page of
a lapsed subscription, the invite dialog of a team member. account-state-check gets there as that
account, on an emulated phone, then measures the page the agent ended on: anything sticking out
of the screen, any control covered by a banner or a floating button, any sideways scroll, any text cut off
by the screen edge while the page itself does not scroll. A
control that only scrolls under a fixed or sticky bar (tab bar, action bar, sticky title) is not
a defect, so it is reported only when no scroll is left to clear it.

![The demo app's paywall on a 390 px phone, signed in as a free account](docs/phone-paywall.png)

Give the same dialog a fixed 520 px width and its text is cut off on the right. The probe reports it:

```text
$ account-state-check audit --only free_paywall_fits_phone      # LAUNCHPAD_BUG=mobile
   ! offscreen: div[role=dialog] "Upgrade to Pro The Free plan includes 1 " sticks out right by 178px
FAIL  free_paywall_fits_phone        as free          1 act   2 calls   0.8s  ← layout_clean
```

One `Check(viewport="phone", layout=True)` turns it into a standing guard; `ask --viewport phone`
answers it once. The probe reads the page geometry, with no model call, and a modal dialog
covering the page is not reported.

## What you get: a browser-agent QA tool for permissions and paywalls

- **`account-state-check ask`**: one look, no test to write. "What does a free account get when it
  tries X?" It prints what the agent did, what the page said, **every control that account
  could click**, and the SQL rows you asked for.
- **`account-state-check audit`**: standing checks (a path, a goal, a verdict read from the database),
  for plan gates, permissions and cross-account isolation.
- **A screen-fit probe** (`--viewport phone`, `--no-seed`): after each run it reads the
  geometry of the page the agent ended on and reports popups sticking out of the screen,
  controls covered by a fixed banner, sideways scroll, and text cut off at the screen edge. The bugs a text-reading agent and a
  green build both miss. `Check(viewport="phone", layout=True)` makes it a standing guard.
- **Throw-away accounts** in the states you need, created by your own hooks in the shape your
  production code writes them, deleted at the end of every run (on failure too), with a TTL
  sweep for anything a killed run left behind.
- **Before/after screenshots** for tickets, cropped to one element, published to an orphan
  branch, pasted as a markdown table.
- **Safety by construction**: a host whitelist that fails closed, a guard that refuses a
  localhost front wired to anything but staging, and a dedicated Chrome with a throw-away
  profile, so it never touches your own browser or its production sessions.
- The workarounds an LLM browser agent needs on a web app: sign-in over
  CDP (the agent can never type a password), animations killed so dialogs are visible in a
  background tab, a settle on the app's spinner, two observations per run (the toast that
  explained a refusal is gone a second later), an empty page (no text, no control) never put
  to the model (it waits and observes again, then fails with "page stayed empty"), and "0 actions proves nothing".

The `SKILL.md` teaches your coding agent when to reach for it, how to set it up for your app
**by reading your code**, how to write goals and checks, and how to read a result.

## Use

| Command | What it does |
|---|---|
| `init` | writes the project files |
| `doctor [--login PERSONA] [--json]` | checks the settings and the project, without a model call |
| `ask --as free --goal "..."` | one look as one account state |
| `audit [--only k1,k2]` | the standing checks, verified in the database |
| `cleanup [--all]` | deletes kept throw-away accounts |
| `publish-shots` | uploads before and after screenshots for an issue |
| `install`, `uninstall [--purge]`, `config`, `status` | your settings file; nothing runs on its own, so there is no unit |

## Configuration

Two places: `account-state-check.toml` in your project (see [references/configuration.md](references/configuration.md)),
and your own `~/.config/account-state-check/config.toml` with `secrets.env` beside it (`ACCOUNT_STATE_CHECK_HOME` moves
the folder, `ACCOUNT_STATE_CHECK_CONFIG` names the file). Both may carry these tables; the project's win.

| Table | Meaning |
|---|---|
| `[decision] type` | `typesafe`: jev's own decision model. `engine`: the model of `[engine]`. Unset: `typesafe` when `TYPESAFE_API_KEY` is set, else `engine` when `[engine]` exists |
| `[engine]` | `type = "command"` with `command = [...]` (any command line agent, prompt on stdin), or `type = "openai"` with `base_url`, `model`, `api_key_env` |

With the `engine` backend no probabilities are measured, and an answer naming anything the page does not offer
executes nothing. It is slower and less tried than jev's decision model. A command line agent reads page content:
give it no tools.

## Renamed from jev-check

This project was called **jev-check** until November 2026. Nothing breaks for existing installs
(the old GitHub URL redirects):

| Before | Now | Old name still works? |
|---|---|---|
| repo `emoubarak/jev-check` | `emoubarak/account-state-check` | yes, GitHub redirects. Run `git remote set-url origin https://github.com/emoubarak/account-state-check.git` |
| command `jevcheck` | `account-state-check` | yes, `jevcheck` prints a deprecation warning and runs the new command |
| Python package `jevcheck` | `account_state_check` | yes, `from jevcheck import Check, result, ...` forwards (with a `DeprecationWarning`) |
| config `jevcheck.toml` | `account-state-check.toml` | yes, still found if the new file is absent |
| artifacts folder `.jevcheck/` | `.account-state-check/` | yes, kept while it exists and `[run] artifacts` is not set |
| screenshots branch `jevcheck-assets` | `account-state-check-assets` | yes, kept if your repo already has it |
| skill folder `.../skills/jev-check` | `.../skills/account-state-check` | move or re-clone it |

`init` now writes `account-state-check.toml`, `account_state_check_hooks.py` and
`account_state_check_checks.py`, and the scaffolded test accounts use the `asc-` e-mail prefix instead
of `jev-`. The tool reads no product-specific environment variable, so there is nothing to
migrate there. The aliases will be removed in a future major version.

## Requirements

| | |
|---|---|
| Python | 3.12+ (managed by `uv`) |
| Browser | Chrome, Chromium, Brave or Edge. Tested on Linux. macOS and Windows are untested |
| A decision model | `TYPESAFE_API_KEY` ([TypeSafe](https://docs.typesafe.ai), billed by them) or your own `[engine]` |
| A text model | optional: `[engine]`, or the `TEXT_MODEL_*` variables. Only goals that make the agent type need it |
| Your app | a **staging** environment with a password login, and SQL access to its database (sqlite, Postgres, Supabase, or any command that returns JSON rows) |

Built on [jev-ultrafast](https://github.com/browser-use/jev-ultrafast) and
[browser-harness](https://github.com/browser-use/browser-harness) by Browser Use (MIT), installed
from their own repositories and pinned by commit. browser-harness telemetry is switched off by
default.

## Scope

- Owns: signing a test account into a staging app, running a goal in the browser, reading the verdict from the database, checking screen fit, publishing screenshots.
- Does not: create your accounts for you (your hooks do), run against production, or host the models.

## Works with

- Works with the `gh` CLI to publish before and after screenshots, if present. Without it, that step fails and `ask` and `audit` still run.
- Works with a text model if `[engine]` or `TEXT_MODEL_API_KEY` is set. Without it, only click-only goals work.
- Works as an agent skill if your agent reads skills. Without one, run the command from any shell.

## Data sources

External pages checked 2026-12-24.

- What the account sees: your staging app, in a dedicated Chrome driven over the DevTools protocol. No API reports what a signed-in user sees on screen.
- Verdicts: your database (SQLite, Postgres, a command returning JSON, or the [Supabase Management API](https://supabase.com/docs/reference/api/v1-run-a-query), whose query endpoint is in beta).
- Next action: [TypeSafe API](https://docs.typesafe.ai/introduction/quickstart.md) or your `[engine]`, which receives the goal and the page content.
- Typed text: your `[engine]`, or jev's helper on the endpoint named by `TEXT_MODEL_BASE_URL`.
- Screenshots: [GitHub REST API](https://docs.github.com/en/rest/repos/contents) through `gh`.

## FAQ

**How is this different from Playwright, Cypress or Selenium?**
Those run scripts you write and maintain. account-state-check runs a plain-English goal with an AI
browser agent, and the verdict comes from a SQL query on your database, not from the agent.
It complements your E2E suite: it finds what mocks and unit tests cannot, the front, the
backend and the permissions disagreeing on a deployed app.

**Which agents and apps does it work with?**
Any agent that reads `SKILL.md` skills can use it, and the command runs from any shell. Any web app with a staging
environment, a password login and SQL access to its database (SQLite, Postgres, Supabase, or
any command returning JSON rows).

**Can it test a Supabase RLS policy or a multi-tenant data leak?**
Yes: sign in as account A, try to reach account B's data, and let
the database confirm nothing changed.

**Is it safe?**
It refuses any host not on a fail-closed whitelist, refuses a local dev server wired to
anything but staging, runs in its own Chrome with a throw-away profile, and deletes its
accounts after every run.

## Tests

```bash
uv run --with pytest pytest
```

No model call and no network. The layout probe and the empty page guard run in a headless
Chrome against local pages, and are skipped when no Chrome is installed. GitHub Actions runs them on
every push.

## Design choices

- **The database gives the verdict.** The agent's `done` is not evidence, so every check reads rows.
- **The harness signs in over CDP.** The agent never sees a password, which rules out SSO, magic links and CAPTCHAs.
- **A separate Chrome on a throw-away profile.** Your own cookies and production sessions are out of reach.
- **Dependencies pinned by commit.** jev-ultrafast is at 0.1.0 and its API can change.

## When not to use account-state-check

Production (refused by design), CI gates (it needs a browser and costs model calls),
payment lifecycles (test those against your payment provider's test mode), SSO, magic-link
or CAPTCHA logins.

## License

[MIT](LICENSE). Use it, fork it, ship it. Never point it at production.
