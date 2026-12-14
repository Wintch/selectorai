# selectorai

Rotate between your AI coding CLIs from one retro terminal picker — built
for the start of an SSH session.

selectorai installs, updates, and picks between Claude Code, Codex CLI,
Antigravity, Grok Build, and Hermes Agent (no quota of its own; see [docs/HERMES.md](docs/HERMES.md)): shows quota and last-use for each, probes
whether the provider's own service is actually up, and launches whichever
one you pick with a fixed, predictable set of flags. Provider-agnostic on
purpose — it works the same whether your CLIs are on free or paid plans;
the point is a fast fallback between *whichever* CLIs you actually have, so
one being tapped out or down never blocks you. See [What quota visibility each provider really
has](#what-quota-visibility-each-provider-really-has) below for exactly
what each one's numbers do and don't mean, including a couple of real
caveats worth reading before you trust them blindly.

![selectorai picker screenshot](docs/screenshot.svg)

## Features

- **A full-screen picker**, not a numbered list — arrow keys, big
  block-letter title, boxed HUD-style panels. Providers are grouped into
  **online / warning / offline** sections instead of one flat list, so a
  quota-exhausted or service-down provider is visually out of the way
  without being hidden.
- **Quota countdowns**, not just reset dates — `resets in 2h 39m` next to
  the absolute time, for every bucket every provider exposes.
- **Service-status probes** — an independent check of each provider's own
  public status page, in parallel with the quota check, so a real outage
  shows even when your account quota looks fine. Claude and Codex are judged
  by the status of their own components (not the page-wide indicator, which
  covers unrelated products); Antigravity only by active Gemini-related
  Google Cloud incidents, as a warning at most; Grok has no machine-readable
  status page and Hermes is model-agnostic (no single service), so neither is
  probed.
- **Background tmux sessions + reattach** — launches persist through an
  SSH drop or a closed laptop lid, with a "reattach" offer and an output
  peek the next time you open the picker.
- **Guided setup** (`setup`) — a ten-step walkthrough (language, machine
  summary, providers, auth, the Antigravity and Grok live-check opt-ins,
  tmux, theme, models, final status) that only ever runs the real
  subcommands it's offering, never a separate implementation.
- **Clean-URL auth flows** — every provider's login goes through the same
  wrapper that reconstructs a copy-pastable single-line URL, even when
  your terminal line-wrapped it.
- **Update-availability checks** — read-only checks for Claude Code, Codex
  Grok and Hermes (installed version, latest known version, update available
  or not) shown in the detail panel and in `status`, cached for six hours.
  They never install anything; Antigravity is skipped because its update
  command can't be confirmed read-only. Some probes (Grok's, Hermes's) contact the
  provider's update server.
- **Three languages** (English, Spanish, Russian) and **three themes**,
  switchable live from inside the picker (`L`/`T`). Languages are
  `i18n/{en,es,ru}.json` (flat key/value, identical key sets); a theme is
  a standalone Textual stylesheet in `themes/*.tcss`, so dropping in a
  new file makes it selectable with no code change.

## Quick start

```bash
git clone <this-repo-url> selectorai
cd selectorai
./selectorai.py setup     # guided: language, install, auth, theme
./selectorai.py           # the picker
```

Requires Python 3.9 or newer (stdlib only for everything except the picker
itself, which bootstraps its own isolated venv on first interactive run and
installs [Textual](https://textual.textualize.io/) (`textual>=8.2,<9`)
from PyPI into it — the one network install; see
[Config & state](#config--state-selectorai) below). `tmux` is optional: it
enables background sessions and `--check-grok`. `selectorai.sh` is a
dependency-free bash fallback for machines without Python (launch + quota
only, feature-frozen).

Run the offline test suite with `python3 tests/run_tests.py` (and again
with `~/.selectorai/venv/bin/python3` to cover the Textual picker tests).
`python3 -m pytest -q tests` works too if pytest is installed.
No test ever invokes a real AI CLI.

## What quota visibility each provider really has

| Provider | Quota check | Why |
|---|---|---|
| **Claude Code** | ✅ Live, always | The only CLI with a confirmed working non-interactive usage query (`claude -p "/usage"`) — no gating needed. |
| **Codex CLI** | ✅ Read from Codex's own session files | Codex has no non-interactive usage command, but it records the same limits `/status` shows in every session transcript (`~/.codex/sessions/`). selectorai reads that file: nothing is launched, no network, nothing in the background. The number is as fresh as your last Codex turn, so it shows how old it is, and it is hidden (with a note) once that limit window has reset or you logged in again. |
| **Antigravity** | ✅ Live, opt-in | `agy -p "/usage"` works, but an unauthenticated call can pop a real Google OAuth browser window — gated behind `--check-antigravity` for that reason. |
| **Grok Build** | ⚠️ Live, opt-in, **experimental** | The "Usage limit" tab of grok's own `/info` popup has it, but only as an interactive TUI panel — no headless flag or JSON field exposes it. Gated behind `--check-antigravity`'s sibling flag, `--check-grok`, which opens a real `grok` session in a throwaway tmux window to read that panel. **Don't trust the % blindly**: in testing this bar showed `0% used` right up until a real session got cut off entirely — the visible weekly bar and whatever undocumented limit actually stops you don't appear to be the same thing. Treat it as "some signal", not a reliable countdown. |
| **Hermes Agent** | ➖ Not applicable | Hermes is model-agnostic: the quota belongs to whichever backend you pointed it at (NVIDIA, OpenRouter, Anthropic…), not to Hermes, so selectorai shows a note instead of a number and runs nothing to find one. Its last-use time (from `~/.hermes`) and update check still work. See [docs/HERMES.md](docs/HERMES.md). |

Full sourcing, confirmation steps, and the incidents behind each of these
is in [`docs/BEHAVIOR.md`](docs/BEHAVIOR.md#what-status-actually-means-per-provider).

## Commands

Every subcommand below is dispatched in `sai/cli.py`'s `main()`.

| Command | What it does |
|---|---|
| `./selectorai.py` | Interactive picker (or plain numbered menu without a real terminal). |
| `./selectorai.py "prompt text"` | Same, with an initial prompt passed to whichever provider you pick. |
| `./selectorai.py setup [--dry-run]` | Guided first-run walkthrough. `--dry-run` prints what each step would do, changes nothing. |
| `./selectorai.py install` (alias `update`) | Install what's missing, update what's already there, for every provider. |
| `./selectorai.py status [--who]` | Machine status + quota/reset info per provider. `--who` adds who else is logged in (opt-in; see [SSH context](#background-sessions-and-ssh-context)). |
| `./selectorai.py auth [provider...]` | Log into every installed provider (or the ones named) with the clean-URL flow. |
| `./selectorai.py check-antigravity [on\|off]` | Show, or persist, whether Antigravity's live usage check runs by default. |
| `./selectorai.py check-grok [on\|off]` | Show, or persist, whether Grok's live usage check (tmux-driven) runs by default. |
| `./selectorai.py background [on\|off]` | Show, or persist, whether launches run inside a reattachable tmux session. |
| `./selectorai.py models [provider...]` | Refresh + print model listings for every installed provider (or the ones named). |
| `./selectorai.py theme [name]` | Show + pick, or set directly, the picker's visual theme. |
| `./selectorai.py lang [code]` | Show + pick, or set directly, the display language. |

Global flags, valid anywhere before or mixed into the above (parsed in
`sai/cli.py`'s `main()`, ahead of subcommand dispatch):

| Flag | Effect |
|---|---|
| `--refresh`, `-r`, `--no-cache` | Force a fresh network probe of quota, bypassing the short-term cache. |
| `--lang <code>` / `--lang=<code>` | One-off language override for this run only, not saved. |
| `--check-antigravity` | One-off: probe Antigravity's live usage for this run only, not saved. |
| `--check-grok` | One-off: probe Grok's live usage (tmux-driven) for this run only, not saved. |

Bare picker / prompt mode only — parsed inside `cmd_menu()`, so they only
take effect when `argv[0]` isn't one of the subcommands above (e.g.
`./selectorai.py --yolo` or `./selectorai.py -c "keep going"`; they are
inert on `status`, `auth`, `models`, etc.):

| Flag | Effect |
|---|---|
| `--yolo` | Full permission bypass instead of each provider's safer default (see [`docs/BEHAVIOR.md`](docs/BEHAVIOR.md#auto-mode-flags-per-provider)). |
| `--continue`, `-c` | Resume the chosen provider's most recent session instead of starting fresh. |

Flags compose and order doesn't matter: `./selectorai.py -c --yolo "keep going"`.

## Config & state (`~/.selectorai/`)

Everything mutable lives here, never in the repo — the repo is safe to
`git clean` at any time.

| File | Purpose |
|---|---|
| `lang` | Saved display language. |
| `theme` | Saved picker theme. |
| `cache.json` | Short-TTL quota/status cache + long-TTL model listings. |
| `check_antigravity` | Persisted opt-in toggle for Antigravity's live probe. |
| `check_grok` | Persisted opt-in toggle for Grok's tmux-driven live probe. |
| `background` | Persisted tmux-wrapping toggle (absent = on, once tmux is installed). |
| `launch.log` | Informational history of launches made through this script. |
| `venv/` | Isolated venv holding the picker's one real dependency, [Textual](https://textual.textualize.io/) — created on first interactive run, never touches system Python. |

## Background sessions and SSH context

- **Background sessions**: when `tmux` is installed, launches run inside a
  shared detached session so an SSH drop doesn't kill them — see
  [`docs/BEHAVIOR.md`](docs/BEHAVIOR.md#background-sessions-tmux--reattach-after-an-ssh-drop).
- **SSH context** (`status --who`): an opt-in view of who else is
  connected. It never runs unless you pass `--who`. It reads the
  `SSH_CONNECTION`/`SSH_TTY`/`SSH_CLIENT` environment variables (to
  recognise your own session), the output of `who`, the login history in
  `/var/log/wtmp`, and `ip route get 1.1.1.1` (a local routing-table
  lookup, no packets sent) to detect NAT. It also makes **one outbound
  HTTPS request to `https://api.ipify.org`**, a third-party service, to
  print your public IP; if the request fails, that line is silently
  skipped. No tty ioctls, nothing that can trigger a permission prompt.

## Known limitations

- Codex usage is only as fresh as your last Codex turn (it is read from the session files Codex writes); before your first turn, or after a window reset or re-login, it shows a note instead of a number.
- Antigravity's quota is live but opt-in, and its own session persistence
  is flaky upstream: it can re-prompt for login unpredictably.
- Grok's quota bar is experimental and unreliable (see the table above).
- The tmux background-session wrap/reattach logic is covered by stubbed
  tests; the underlying `new-session`/`capture-pane` primitives were
  exercised against a real tmux through `--check-grok`.

Full detail, sourcing, and the incidents behind each of these is in
[`docs/BEHAVIOR.md`](docs/BEHAVIOR.md#known-limitations).

## Contributing

Start with [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the module
layout and the provider contract, then
[`docs/ADDING_PROVIDERS.md`](docs/ADDING_PROVIDERS.md) for a practical
walkthrough of adding a new one. The safety rules every provider must
follow live in one place:
[ARCHITECTURE.md](docs/ARCHITECTURE.md#safety-rules).

## Documentation

| Doc | What it covers |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Module layout, the provider contract, and the safety rules. |
| [`docs/ADDING_PROVIDERS.md`](docs/ADDING_PROVIDERS.md) | Step-by-step guide and skeleton for a new provider. |
| [`docs/BEHAVIOR.md`](docs/BEHAVIOR.md) | Behavior reference: what each provider's status really means, flags, caching, state files, known limitations. |
| [`docs/CAPABILITIES.md`](docs/CAPABILITIES.md) | Audit of what each CLI exposes for plugins, skills, MCP, subagents, update checks and sessions. |
| [`docs/RESEARCH.md`](docs/RESEARCH.md) | Candidate providers considered and a survey of adjacent projects. |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Ranked near-term provider additions, a local-model integration plan, and ideas borrowed (with credit) from adjacent projects. |
| [`docs/screenshot.svg`](docs/screenshot.svg) | The picker screenshot above (sample data). |

## License

MIT — see [`LICENSE`](LICENSE).
