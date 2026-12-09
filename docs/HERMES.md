# Hermes Agent in selectorai: install and use

selectorai can launch [Hermes Agent](https://github.com/NousResearch/hermes-agent)
(Nous Research) next to Claude Code, Codex, Antigravity and Grok. This guide
covers installing it, loading keys, and the daily flow.

Verified on 2026-12-09 against Hermes Agent v1.0.0 (stable channel) on Linux.

## The rule: nothing runs in the background

Hermes can also run as a messaging gateway (Telegram and others), a cron
scheduler, a web dashboard, or a login-time service. **None of that is
used here.** The flow is:

1. open selectorai,
2. pick Hermes,
3. work in the terminal,
4. quit, and nothing is left running.

To keep it that way, selectorai installs Hermes with `--no-gateway-service`,
never starts `hermes gateway`, and never enables selectorai's own
`background on` tmux persistence for it unless you turn that on yourself
(`./selectorai.py background on`; it is off by default).

**One thing Hermes does on its own.** When you open a session, Hermes starts
a helper process (`hermes gateway run --idle-exit`, ~270 MB) that serves the
session, and by default it keeps running for 10 minutes after you quit
(`gateway.unmanaged_idle_exit_seconds: 600`). It is not a messaging gateway
and connects to nothing, but it is a process left running, so shorten it once
after installing:

```bash
hermes config set gateway.unmanaged_idle_exit_seconds 30
```

Verified: with 30, the helper stays up while a session is open (also while
idle) and exits about 50 seconds after you quit. selectorai does not change
your Hermes config for you.

Check that nothing is left running at any time:

```bash
hermes status          # expect: Gateway: ✗ stopped, Jobs: 0
pgrep -af hermes       # expect: no output about a minute after you quit
```

Hermes also has a skill "curator" that does maintenance on skills the agent
created. It runs only inside a Hermes session, first pass about 7 days after
installation, never deletes anything (archive only). To switch it off:
`hermes curator pause`.

## Install

Through selectorai, either the guided walkthrough or the all-providers command:

```bash
./selectorai.py setup      # guided: includes the providers step
./selectorai.py install    # installs every missing provider AND updates the installed ones
```

`install` takes no provider name, so it also updates Claude Code, Codex and
the rest. To install only Hermes, run the same command selectorai uses:

```bash
curl -fsSL https://hermes-agent.nousresearch.com/install.sh \
  | bash -s -- --no-gateway-service --skip-browser --skip-computer-use
```

Notes:

- It is user-level: files go to `~/.hermes` and the command to
  `~/.local/bin/hermes`. No `sudo` was needed in testing (the script may ask
  for it only if Node.js needs `libatomic`).
- `--skip-browser` and `--skip-computer-use` leave out Chromium and the
  computer-use driver, which a terminal session does not need. Add them later
  with `hermes pm install chromium` / `hermes pm install cua-driver`.
- Read the script before running it if you prefer:
  `curl -fsSL https://hermes-agent.nousresearch.com/install.sh | less`.

Make sure `~/.local/bin` is on your `PATH`, then confirm:

```bash
hermes --version       # Hermes Agent v1.0.0 (2026.9.24) · stable · ...
```

## Load your keys

Hermes keeps its credentials in `~/.hermes` (secrets in `.env` mode 600 and
its credential pool). selectorai never reads, shows or stores a key.

**Remote machines (SSH): never let a login open a browser.** A provider's
OAuth flow can try to open a browser window on the machine Hermes runs on. Over
SSH nobody sees that window, and the flow just hangs or fails. Add keys with
the browserless forms:

```bash
hermes auth add <provider> --type api-key   # prompts for the key (hidden); no browser
hermes auth add <provider> --no-browser   # OAuth providers: prints a URL to open on your own machine
```

`hermes model` is interactive and may offer an OAuth login for some
providers; whether it opens a browser by itself was **not verified**, so over
SSH prefer the `auth add` forms above.

Pick one:

```bash
./selectorai.py auth hermes        # runs `hermes model`: choose provider + model, then log in or paste a key
```

or directly:

```bash
hermes model                                   # interactive provider and model picker
hermes auth add openrouter --type api-key      # add a key for a known provider; it is prompted, hidden
hermes auth add anthropic                      # OAuth or key flow, depending on the provider
hermes auth list                               # what is loaded (non-interactive)
hermes auth priority <provider> <target> 0     # which credential is tried first
hermes fallback --help                         # providers tried when the primary one fails
```

Provider ids are the ones Hermes knows (for example `anthropic`,
`openai-codex`, `openrouter`); `hermes model` lists them. Prefer typing a key
at the prompt over `--api-key <KEY>` on the command line (that flag needs the key as its value; bare `--api-key` is an error), which lands in your
shell history.

The credential pool can hold several keys per provider and rotates between
them, which is useful to spread free-tier limits.

## Use

```bash
./selectorai.py                    # the picker: arrows, Enter on Hermes
./selectorai.py --yolo             # picker; launches skip approvals (see below)
./selectorai.py --continue         # picker; launches resume the last session
```

What the picker does for Hermes:

| Action | Command it runs |
|---|---|
| launch | `hermes` |
| launch with `--continue` | `hermes --continue` (most recent session) |
| launch with a prompt | `hermes chat -q "<prompt>"` (the prompt becomes the first turn of an interactive session) |
| launch with `--yolo` | adds `--yolo`: **no** approval prompts for dangerous commands |

The non-yolo launch uses whatever approval mode you configured in Hermes
(`approvals.mode`: `manual`, `smart` or `off`; see `hermes approvals --help`
and `hermes config`). Unlike the other providers, Hermes has no per-launch
"safer" flag, so selectorai does not add one. Keep it on `manual` or
`smart` unless you are in an isolated environment.

### What the picker shows

- **Online** whenever the binary is installed: Hermes has no quota of its own.
  Its usage depends on the backend you configured, and a limit shows up in
  that backend's own dashboard, not here.
- **Last used**: from `~/.hermes/state.db` (verified: it updates on every run).
- **Update line**: `hermes update --check` (read-only). To update:
  `hermes update` (or `./selectorai.py update`, which updates every provider).

## Known gaps

- **No usage numbers.** `hermes usage --json` exists but only covers Codex,
  Anthropic and OpenRouter backends, and it was not wired in. If you want it
  for those backends, it is a candidate for an opt-in check.
- **Stale default models.** Hermes ships a built-in model list per provider
  and it can lag the provider. Example (2026-12-09): the NVIDIA entry
  `nvidia/nemotron-3-super-120b-a12b` returned HTTP 410 (end of life
  2026-10-03). Ask the provider what is live and pick from that list, e.g.
  for NVIDIA `curl -s -H "Authorization: Bearer $NVIDIA_API_KEY"
  https://integrate.api.nvidia.com/v1/models`. `nvidia/nemotron-3.5-lightning-30b-a3b`
  answered correctly.
- **Auto provider.** The shipped default is `anthropic/claude-opus-4.6` with
  provider "Auto", so with several credentials loaded Hermes may pick a
  provider you did not intend. Pin one with `hermes model`, or per run with
  `--provider nvidia -m <model>`.
- **The "update available" wording** of `hermes update --check` was never
  observed (only "Up to date"), so a newer release shows as "unknown" rather
  than "update available". `hermes update` still works.
- **Launch from the picker** was verified by argument parsing; a real
  non-interactive run (`hermes chat --provider nvidia -m <model> -Q -q "..."`)
  worked end to end. The interactive full-screen session is yours to try.
- **Hermes Agent can do far more** (gateway, cron, MCP, kanban, a desktop
  app). Only the terminal session is integrated, on purpose.

## Uninstall

```bash
hermes uninstall
```

(`hermes backup` first if you want a zip of `~/.hermes`.)
