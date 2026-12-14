# Provider capabilities audit: plugins, skills, MCP, subagents, updates, sessions

Research snapshot: **September 2026** (CLI versions current at that time;
subcommands and output formats change between releases, so re-check before
building on any of it). Scope: what each of the four CLIs audited here
(`claude`, `codex`, `agy`, `grok`; Hermes was added later and is covered in
[HERMES.md](HERMES.md) instead) exposes for (1) listing and disabling
installed plugins/skills, (2) MCP servers, (3) subagents, (4) a
non-interactive version/update check, and (5) session listing/resume beyond
a blind `--continue`. The motivating problem: an enabled skill or plugin
costs context tokens on **every** session whether or not it is invoked, and
providers differ in whether you can see or control that cost.

Same rule as [`docs/RESEARCH.md`](RESEARCH.md) and
[`docs/BEHAVIOR.md`](BEHAVIOR.md): every claim below is either **verified**
(confirmed against a real command's actual output or a real config file) or
**unverified** (the `--help` text did not confirm it, or running the real
command risked a side effect such as an auth popup or network mutation, so it
was not run). Per [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) rule 1, nothing
was run if it risked triggering auth/OAuth or mutating installed state; a
command's output is quoted only when it was confirmed safe first (a
`list`/`--check`/`--json`-style read, or a local config file).

## Summary table

| Provider | List plugins (safe) | Disable a specific skill | MCP list (safe) | Version/update check (safe, read-only) | Session listing beyond blind resume |
|---|---|---|---|---|---|
| Claude Code | `claude plugin list` | `claude plugin disable <name>`; `claude plugin details <name>` shows the token cost | `claude mcp list` | `claude doctor` reports the installed version and the last auto-update result; it has no "latest available" field | not found (only `-c`/`-r`) |
| Codex CLI | `codex plugin list` is **unverified as safe**: help text says it also queries remote marketplaces | not found; `codex features enable/disable` is feature-flag level, not per-skill | `codex mcp list` | `~/.codex/version.json`, a file Codex maintains itself (read-only; can be stale if Codex has not refreshed it) | `codex resume` (bare, no `--last`) opens a picker |
| Antigravity (`agy`) | `agy plugin list` (user-imported plugins only) | **not found**: the 5 builtin skills have no discovered disable path | `agy mcp list` | **not found safe**: `agy update --help` does not confirm read-only | not found (only `--conversation <id>`) |
| Grok Build | `grok plugin list` covers grok's own store only, **not** the cross-vendor items `grok inspect --json` also loads | not found for grok's own skills; ships a bundled `learn` skill described as retiring unused skills/plugins/MCP servers (unverified end to end) | `grok mcp list` | `grok update --check --json`, confirmed safe | `grok sessions list` shows history with summaries, the richest of the four |

## Per-provider detail

### Claude Code

- **Plugins**: `claude plugin list` (local, safe). Subcommands:
  `list [--json] [--available]`, `install`/`i`, `uninstall`/`remove`,
  `enable <plugin>`, `disable [plugin] [-a|--all] [-s user|project|local]`,
  `marketplace list/add/remove/update`.
- **Token cost, verified live**: `claude plugin details <name>` prints the
  component counts and a cost estimate, for example:
  ```
  <plugin> — Skills(1) Agents(0) Hooks(0) MCP(0) LSP(0)
  Always-on: ~N tok (added to every session regardless of use)
  Per-component: <skill> → always-on ~N tok / on-invoke ~M tok
  ```
  An enabled plugin therefore costs always-on tokens even when never
  invoked, and the number is available without guessing.
- **Where the toggle lives**: `~/.claude/settings.json` →
  `"enabledPlugins": {"<plugin>@<marketplace>": true}`. It is persisted
  config, not a per-invocation flag. `claude plugin init|new <name>`
  scaffolds a skill under `~/.claude/skills/<name>/`, auto-loaded next
  session.
- **MCP**: `claude mcp list` (local, safe). Subcommands:
  `add/add-json/add-from-claude-desktop/get/list/login/logout/remove/
  reset-project-choices/serve`.
- **Subagents**: `claude agents [--json] [--agent <a>] [--mcp-config ...]
  [--plugin-dir <path>] [--permission-mode ...]
  [--dangerously-skip-permissions]` is a **background-agent session
  dispatcher**, not a listing of custom subagent definitions. Custom agents
  are a plugin/skill-dir concept, not a separate registry.
- **Version/update**: `claude doctor` (local, no login) reports the running
  version, the channel and the last auto-update attempt (status and
  version). It does not report the latest available version, so any
  "update available" derived from it means "the last successful auto-update
  installed a different version", not a real latest-version comparison.

### Codex CLI

- **Plugins**: `codex plugin {add,list,marketplace,remove}`. The `codex
  plugin list --help` text says it lists what is "available from configured
  **and remote** marketplaces", so it is **not confirmed safe to run bare**
  (likely a network call by default); `--json`/`--available` exist for
  scripting once that is confirmed. Installed plugins are cached under
  `~/.codex/plugins/cache/`.
- **Features, the on/off switch Codex has**: `codex features list` runs
  entirely locally (reads `~/.codex/config.toml`, no network) and prints
  every flag with its `stage` (`stable`/`under development`/`removed`) and
  current `true`/`false` state. `codex features enable|disable <name>` (or
  `--enable`/`--disable <FEATURE>` on any subcommand) writes back to
  `config.toml`. This is coarser than a per-skill toggle (a whole
  capability, not one skill) but it is a confirmed, safe, local mechanism.
- **Skills**: no `codex skill*` subcommand exists (confirmed absent from the
  full `--help`). Skills are plain directories under
  `~/.codex/skills/.system/*` (for example `imagegen`, `skill-creator`,
  `skill-installer`, `plugin-creator`, `openai-docs`), each with a
  `SKILL.md` (same `name` + `description` frontmatter shape as Claude
  Code's) plus optional `agents/`, `scripts/`, `references/`, `assets/`.
  The `imagegen` skill needs `OPENAI_API_KEY`. **No per-skill
  enable/disable mechanism found**; it is unverified whether one exists
  behind an undiscovered flag or whether deleting the directory is the only
  lever.
- **MCP**: `codex mcp {list,get,add,remove,login,logout}`; `codex mcp list`
  is local and safe.
- **Subagents**: `codex agents` is "Browse all agent sessions on the shared
  local app-server daemon", a browser of **past sessions**, not definable
  custom subagents like Claude Code's.
- **Version/update**: `~/.codex/version.json` has the shape
  `{"latest_version":"X.Y.Z","last_checked_at":"...","dismissed_version":null}`
  and is maintained by Codex itself in the background. `codex --version`
  prints the installed version. Both are local reads with no network call
  from selectorai, but `latest_version` is only as fresh as Codex's last
  background refresh.

### Antigravity (`agy`)

- **Plugins**: `agy plugin {list,import,install,uninstall,enable,disable,
  validate,link}`. `agy plugin list` was confirmed safe (no auth triggered),
  but it covers only **user-imported** plugins, not the builtin skills
  below.
- **MCP**: `agy mcp {add,remove,list,enable,disable}`; `agy mcp list` was
  confirmed safe.
- **Agents**: `agy agent`/`agents` ("List available agents") was confirmed
  safe (exit 0, no auth). There is no subcommand to *define* one;
  `--agent <NAME>` selects an existing one for a session.
- **Version/update, a real gap**: `agy update --help` prints a minimal help
  ("Usage of update:", exit 2) with no documented flags and no indication
  whether it is read-only or mutates the installed binary. It was **not
  run**; confirm it in a disposable environment before wiring it into
  anything automatic.
- **Builtin skills with no discovered disable path.**
  `~/.gemini/antigravity-cli/builtin/skills/` (read-only filesystem check)
  holds `SKILL.md` files for `antigravity_guide`, `generative_ui`,
  `migrate-workflows`, `permissioned-github` and `agy-customizations`. They
  do not appear in `agy plugin list`, and a review of
  `~/.gemini/antigravity-cli/settings.json` found no `skill`/`plugin`/`mcp`/
  `agent` key to toggle them. This is Antigravity's version of the
  always-on-cost problem, without Claude Code's `plugin disable` fix.

### Grok Build

- **`grok inspect --json`** (local, safe, no auth) dumps the manifest of
  everything a session in the current directory loads. In this survey it
  listed grok's own bundled skills (`~/.grok/bundled/skills/*/SKILL.md`)
  plus cross-vendor items detected through an `externalCompat` layer:
  `cursor` and `claude` entries covered skills, rules, agents, MCP servers,
  hooks and sessions (all enabled by default), while `codex` covered only
  `sessions`. A Claude Code plugin enabled in the same project appeared
  inside grok's manifest (`source.type: "plugin"`, `vendor: "claude"`).
  Counts and coverage are version-dependent. **Implication (inferred, not
  tested)**: a Grok session in a project inherits Claude Code's enabled
  plugins, so disabling one at the Claude Code layer
  (`claude plugin disable <name>`) probably reduces context cost for both
  CLIs. `inspect --json` also lists builtin `agents` (`general-purpose`,
  `explore`, `plan`) and installed `plugins`/`marketplaces`/`mcpServers`/
  `lspServers`.
- **Plugins (grok's own store only)**: `grok plugin
  {list,install,uninstall,update,enable,disable,details,validate,tag,
  marketplace}`. `grok plugin list` is safe and does not count the
  Claude plugins visible through `inspect --json`; those are detected via
  compat, not installed into grok's store.
- **MCP**: `grok mcp {list,add,remove,enable,disable,doctor}`; `grok mcp
  list` is safe.
- **Subagents**: no listing subcommand beyond what `inspect --json` shows
  (3 builtin: `general-purpose`/`explore`/`plan`).
  `--agent`/`--agents`/`--no-subagents` are invocation-only flags, not a
  management surface.
- **Version/update, confirmed safe**: `grok update --check --json` returns
  ```json
  {"currentVersion":"X.Y.Z","latestVersion":"X.Y.Z","updateAvailable":false,"channel":"stable"}
  ```
  Clean, scriptable, no login needed. `grok version --json` gives just the
  current version.
- **Config**: `~/.grok/config.toml` has `[marketplace.sources]` and can
  persist `permission_mode` under `[ui]`, so a bypass state can live in
  config and not only be passed as a launch flag. This has no effect on
  `sai/providers/grok.py` today, since `launch()` always passes an explicit
  `--permission-mode`.
- **Sessions**: `grok sessions list` (safe, local) prints historical
  sessions with summaries, a genuine session browser rather than a blind
  `-c`.
- **Related bundled skills, noted but not evaluated**: `resume-claude`,
  `resume-codex` and `resume-cursor` (resume *other* CLIs' sessions from
  inside grok) and `learn`, described in its own `SKILL.md` as retiring
  skills, plugins or MCP servers that are never used. Whether `learn` works
  end to end is **unverified**.

## Cross-cutting findings

1. **Grok ships two of the capabilities selectorai might otherwise
   build**: a clean version check (`grok update --check --json`) and a
   bundled skill aimed at retiring unused skills/plugins/MCP servers
   (`learn`). The version check is confirmed; `learn` is unverified end to
   end.
2. **The always-on context cost is not confined to Claude Code.** Grok's
   compat layer loads Claude's enabled plugins in the same project, so
   disabling a plugin at Claude Code's layer is the most promising single
   lever across both CLIs (inferred, not tested), rather than four separate
   provider-specific mechanisms.
3. **Antigravity is the one real gap** in this survey: builtin skills with
   no discovered disable path and no confirmed-safe update check. Both read
   as upstream limitations rather than something selectorai can route
   around.
4. **Read-only version checks are viable for 3 of 4**: Claude
   (`claude doctor`, installed version and last update result only), Codex
   (`~/.codex/version.json`) and Grok (`grok update --check --json`) are
   confirmed local and safe. Antigravity would need its own opt-in gate (the
   same shape as the `--check-antigravity` quota probe) or stay excluded
   until confirmed.
5. **Session listing beyond blind resume varies**: Grok (`sessions list`)
   and Codex (bare `resume` picker) expose something to browse; Claude and
   Antigravity expose only resume by ID or most-recent.

## Relation to the roadmap

`check_update()` has since been added to the provider contract (see
[`docs/ARCHITECTURE.md`](ARCHITECTURE.md) and "Update checks" in
[`docs/BEHAVIOR.md`](BEHAVIOR.md)); Antigravity returns `None` for the reason
above. Still open: a `list_plugins()` counterpart, which would follow the
same optional-function, `None`-when-unsafe shape `list_models()` uses, and
the always-on-cost warning, which is only actionable today on Claude Code
(the other three expose no cost figure or no disable path). Both are tracked
in [`docs/ROADMAP.md`](ROADMAP.md).
