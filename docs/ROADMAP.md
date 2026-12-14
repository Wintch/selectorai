# Roadmap

Not a promise and not a dated backlog: a short list of what could come next
and why. Background and sourcing live in
[`docs/RESEARCH.md`](RESEARCH.md) (provider candidates, prior art, local
models) and [`docs/CAPABILITIES.md`](CAPABILITIES.md) (what each tracked CLI
exposes for plugins, skills, MCP, updates and sessions). Both are dated
snapshots; re-verify before building on them.

Order reflects the project's stance: get the existing providers solid
first, then consider new providers, then local models, then ideas borrowed
from other projects.

Already shipped and therefore not listed: read-only update checks in
`status` and the picker (see "Update checks" in
[`docs/BEHAVIOR.md`](BEHAVIOR.md)).

## Deepening the existing providers

### 1. Session browsing beyond blind `--continue`

Grok has `grok sessions list` and bare `codex resume` opens a picker.
Claude Code and Antigravity currently expose only resume-by-ID or
most-recent. Where a listing exists, the picker could offer "browse
sessions" as a menu action; where it does not, behavior stays as it is.

### 2. Context-cost warning for always-on plugins (Claude Code first)

`claude plugin details <name>` reports a plugin's always-on token cost and
`claude plugin disable <name>` acts on it. A `selectorai plugins claude`
command could list enabled plugins with that cost. Scope it to Claude Code:
Codex and Grok expose no per-skill cost, and Antigravity has no discovered
way to disable its builtin skills.

### 3. Evaluate Grok's bundled `learn` skill first

Grok ships a skill described as retiring unused skills, plugins and MCP
servers. Evaluate it end to end before building an equivalent in selectorai;
the result decides whether selectorai only needs to surface it.

## New providers

No new cloud provider is currently recommended. The August 2026 survey
([`docs/RESEARCH.md`](RESEARCH.md#cli-candidates-reviewed)) found that the
standalone Gemini CLI's free personal tier is no longer supported (it points
users to Antigravity, which is already a provider), and the remaining
candidates (iFlow, Mistral Vibe, GitHub Copilot CLI, Kiro, Cursor) each have
a weaker reset story or unverified claims. Revisit when a candidate shows a
recurring free quota, a non-interactive flag and a working resume; follow
[`docs/ADDING_PROVIDERS.md`](ADDING_PROVIDERS.md) so unverified behavior is
caught before code is written.

## Local models

A different shape from the cloud providers: no account, no quota, no
outage to poll. Plan, per the
[survey](RESEARCH.md#local-models):

- Model "local" as a provider type with no quota or auth concept.
- Detect Ollama with a short-timeout `GET http://localhost:11434/api/tags`
  (liveness and model list in one call), honor `OLLAMA_HOST`, let manual
  config win over auto-detection, and provide an opt-out flag. Keep it
  opt-in like other live checks.
- Reuse an installed CLI rather than adding an agent: `codex --oss
  --local-provider ollama` is the least effort; OpenCode is the standalone
  alternative.

## Possible extensions

Listed last because they extend the tool rather than complete its core.
Each is credited to the project that inspired it in
[`docs/RESEARCH.md`](RESEARCH.md#prior-art-adjacent-projects).

- **Auto-pick mode with named policies** (round robin, fill first), built on
  the existing health classification in `sai/health.py`, opt-in.
- **A `selectorai statusline` command**, a one-line summary for a shell
  prompt or tmux status bar, reusing the existing status helpers.
- **Burn-rate and exhaustion forecasting**, labeled as an estimate wherever
  the underlying data is not verified-live.

## Out of scope

A persistent local proxy, a supervisor daemon, parallel multi-agent
orchestration and OS-keyring credential storage are deliberately not planned.
The reasoning is in
[`docs/RESEARCH.md`](RESEARCH.md#ideas-adopted-and-ideas-declined).
