# Provider and prior-art research

Snapshot: **as of 2026-11**. Findings were gathered between August and
November 2026 from first-party documentation and, where marked, third-party
sources. This page is a starting point for contributors, not a live
reference: vendors change free tiers, quotas and CLI flags often, so
**re-check anything here before wiring it into code**. Per
[`docs/ARCHITECTURE.md`](ARCHITECTURE.md) and
[`docs/ADDING_PROVIDERS.md`](ADDING_PROVIDERS.md), a claim that was not
confirmed against a real command or first-party docs must be treated as
**assumed** and labeled that way in the code and docs.

Confidence markers used below: `verified-docs` (first-party docs) >
`multiple-sources` > `single-source`. Anything marked *unverified* needs a
real check first.

Contents:

1. [Selection criteria](#selection-criteria)
2. [CLI candidates reviewed](#cli-candidates-reviewed)
3. [Considered and not added](#considered-and-not-added)
4. [Prior art: adjacent projects](#prior-art-adjacent-projects)
5. [Ideas adopted and ideas declined](#ideas-adopted-and-ideas-declined)
6. [Local models](#local-models)

---

## Selection criteria

A CLI is a good fit for a selectorai provider module when it has, in order of
importance:

1. **A recurring free or included quota with a periodic reset** (daily best,
   weekly fine). One-time trial credits, rotating promotional model lineups
   and bring-your-own-key (BYOK) tools do not count, even if the CLI itself
   is free or open source.
2. **Simple Linux install**: a native binary or install script beats npm,
   which beats pip/uv/git-clone build steps.
3. **Automation support**: a non-interactive flag, an auto-approve mode, and
   a working resume flag.
4. **A non-interactive way to read remaining quota.** Rare across the board;
   most vendors only expose usage in a web dashboard or a TUI.
5. **Documentation confidence**, per the markers above.

## CLI candidates reviewed

Reviewed in August 2026; none of these is implemented as a provider.
Quota and tier figures are deliberately omitted because they go stale within
weeks: check the vendor's current page.

| CLI | Install | Headless / auto-approve | Resume | Free tier shape (2026-08) | Notes |
|---|---|---|---|---|---|
| Gemini CLI (`@google/gemini-cli`) | npm (Node 20+) | `-p`, `--approval-mode yolo` (legacy `--yolo`) | checkpointing exists, exact flag *unverified* | Was a free personal-account OAuth tier with a daily reset | **Superseded.** In a 2026-09 test the CLI failed with `IneligibleTierError`: the free "Gemini Code Assist for individuals" tier is no longer supported there, and the CLI points users to Google's Antigravity products (`agy`, already a selectorai provider). Do not rank this as a free-tier candidate without re-verifying. |
| GitHub Copilot CLI (`@github/copilot`) | npm (Node 22+), install script, brew | `--allow-all-tools`, `--allow-tool`/`--deny-tool` | `copilot --resume` (best documented of the set) | Monthly allowance on the Free plan, shared with IDE and chat | No CLI quota query; usage is a web dashboard. `verified-docs`. |
| Kiro CLI (successor to Amazon Q Developer CLI) | install script | `q chat --no-interactive --trust-all-tools` | `q chat --resume` (bare `q --resume` reported unreliable, *unverified*) | Monthly credits; new signups for the legacy Amazon Q free tier were blocked from 2026-05, so an integration must target Kiro, not legacy Q | No CLI quota query. `verified-docs`. |
| iFlow CLI | npm (Node 22+) | `-p`, `-y`/yolo | `-r`/`-c`; headless `-r` reported to hang (iflow-ai/iflow-cli#196) | Third-party sources report a daily allowance; reset cadence *unverified* against first-party docs | `multiple-sources` only. |
| Cursor CLI (`cursor-agent`) | install script | `-p`; no single auto-approve flag confirmed (*unverified*) | `agent resume`, `--continue`, `--resume=<id>` | Cursor no longer publishes fixed Hobby-tier numbers | No CLI quota query (`agent status` is auth only). `multiple-sources`. |
| Mistral Vibe CLI | install script | `--prompt`, `--auto-approve`/`--yolo` | `--continue`, `--resume [id]` | Free evaluation tier on the vendor's API platform, rate limited and monthly capped, positioned for evaluation not sustained agent use | `--max-price`/`--max-tokens` are spend guards, not usage queries. `verified-docs`. |

Outstanding unverified items if one of these is ever picked up: Gemini CLI
resume syntax, iFlow reset cadence and headless resume, Cursor auto-approve
and reset date, Kiro bare-`--resume` behavior.

## Considered and not added

No qualifying free tier, wrong category, or both. Web research only: none of
these was installed or run.

| Candidate | Why not |
|---|---|
| Perplexity `pplx` | A stateless search/fetch utility billed per request via API key, meant to be called *by* agents. No interactive coding session and no quota with a reset. Category mismatch. |
| Qwen Code | The first-party free OAuth tier was cut and then discontinued on 2026-04-15; BYOK only now. |
| Z.ai GLM / Zhipu | The coding-CLI-compatible plan is a paid subscription. Only small flash models are free, via raw API, and there is no CLI of its own (it is an endpoint to point an existing CLI at). At most a config preset for an already-supported CLI. |
| Kimi Code (Moonshot AI) | Closest in shape: open-source CLI with a real quota window. But the quota sits behind a paid membership or API key; there is no free account tier. First one to retest if this changes. |
| Cerebras Code CLI | The recurring free allowance was replaced by a one-time trial credit (2026-07). |
| OpenCode (Zen gateway) | The "free" models are a rotating promotional slate with no published limit or reset. OpenCode itself is interesting as a local-model harness; see [Local models](#local-models). |
| Crush (Charm), OpenHands CLI, Trae Agent CLI | BYOK with no bundled vendor quota. |
| Factory Droid CLI | No free usage tier. |
| Windsurf / Codeium | No standalone terminal agent as of 2026-08; the `windsurf` shell command only opens the IDE. |
| Ollama | A local model server, not a coding CLI. It needs a harness on top (see [Local models](#local-models)) and has no auth, quota or outage to probe. |
| HarnessRouter | A self-hosted gateway for programmatic multi-agent routing over BYOK API keys. A different problem (cost/latency routing, not subscription quota) and not something a human picks at a prompt. Its benchmark claims have no visible methodology and are not treated as fact. |
| Neural-LLM "Power Agents" | A paid third-party wrapper around existing CLIs, not a CLI itself. Its multi-account rotation pitch risks violating the underlying providers' terms. Not worth revisiting unless the product changes shape. |

## Prior art: adjacent projects

Surveyed in 2026-08. selectorai sits closest to the account switchers and the
quota trackers, and borrows ideas from the tmux/session managers.

**Account and profile switchers** (swap credentials between accounts):

- **aisw**: profile manager across Claude Code, Codex, Gemini CLI and
  Antigravity; OS keyring storage with snapshot/rollback; a guard mode that
  binds a workspace to an account; no daemon.
  [github.com/burakdede/aisw](https://github.com/burakdede/aisw)
- **CC Switch**: desktop/TUI/web assistant for config switching, MCP and
  skills management, and a local proxy for OpenAI-compatible providers.
  [github.com/farion1231/cc-switch](https://github.com/farion1231/cc-switch)

**Quota and usage trackers** (closest functional overlap):

- **ccusage**: analyzes local JSONL usage logs across many agent CLIs; has a
  `statusline` snippet and billing-window-aware ("5-hour blocks") reporting.
  [github.com/ryoppippi/ccusage](https://github.com/ryoppippi/ccusage)
- **Quotio**: macOS menu-bar app with a local proxy, per-account quota
  dashboards and two named failover strategies (round robin, fill first).
  [github.com/nguyenphutrong/quotio](https://github.com/nguyenphutrong/quotio)
- **Claude-Code-Usage-Monitor**: terminal monitor with burn-rate forecasting
  and explicit official-data-vs-local-estimate labeling.
  [github.com/Maciek-roboblog/Claude-Code-Usage-Monitor](https://github.com/Maciek-roboblog/Claude-Code-Usage-Monitor)
- **caut**: consolidates quota across several CLIs through pluggable
  per-provider data sources, with a versioned machine-readable schema and
  fail-safe degradation.
  [github.com/Dicklesworthstone/coding_agent_usage_tracker](https://github.com/Dicklesworthstone/coding_agent_usage_tracker)
- **claude-code-router** and **Hermes credential pools**: local proxy or key
  pool with routing rules, rotation and ordered fallback.
  [github.com/musistudio/claude-code-router](https://github.com/musistudio/claude-code-router)

**Parallel-agent orchestrators** (a different problem): AgentGrid, Codeman,
TokenTelemetry run or observe many agents concurrently rather than switching
serially.

**tmux and session managers** (reattach after an SSH drop):

- **claude-squad**, **ccmanager**, **agent-deck**: one TUI, one tmux session
  (or git worktree) per agent, one keypress to attach.
- **tmux-claude-session-manager**: reads Claude Code's own session-state
  files instead of scraping, and prefixes managed sessions so a picker can
  enumerate them.
  [github.com/craftzdog/tmux-claude-session-manager](https://github.com/craftzdog/tmux-claude-session-manager)
- **tmux-resurrect**: survives host reboots; its trick of capturing pane
  contents with `tmux capture-pane -p` is reusable on its own.
- **Claude Code's own `claude agents`**: a per-user supervisor daemon, the
  reference design for a tool that *owns* the agent process.
  [code.claude.com/docs/en/agent-view](https://code.claude.com/docs/en/agent-view)
- The tool-free baseline is `ssh host -t 'tmux attach || tmux new -s agents'`
  with `tmux has-session` as the liveness check.

**What none of them combine**: install, health/quota display and
rotation-aware launch as a lightweight, dependency-light hook that runs at
the start of an SSH session. selectorai is stdlib-only Python (plus an
isolated-venv Textual picker) with a dependency-free bash fallback.

## Ideas adopted and ideas declined

Adopted (already reflected in the design):

- A stable, documented status shape returned by every provider (inspired by
  caut's versioned schema); see [`docs/ARCHITECTURE.md`](ARCHITECTURE.md).
- Graceful degradation: a failing or slow probe never takes down the whole
  status display (`sai/health.py`).
- Live checks that could trigger an auth prompt are opt-in with long-backoff
  caches.
- A cheap liveness probe before any heavier call.

Declined, so a future contributor does not have to rediscover the reasoning:

- **A persistent local proxy** (claude-code-router, Quotio): adds a
  background process and a new failure mode for what is meant to be a thin
  hook at SSH start.
- **A supervisor daemon of its own**: right for a tool that owns the agent
  process; selectorai shells out to each CLI's native commands instead.
- **Parallel multi-agent orchestration**: a different product shape from
  serial pick-one-and-launch.
- **OS-keyring credential storage with snapshot/rollback** (aisw):
  selectorai reads each CLI's existing auth state and does not own or rotate
  credentials. Revisit only if multi-account rotation is ever added.
- **Cross-machine session listing** and an **MCP server exposing selectorai's
  status**: plausible later, with no concrete consumer today.

Candidate extensions that fit the design are listed in
[`docs/ROADMAP.md`](ROADMAP.md).

## Local models

Not implemented. Recorded here because the survey shows a consistent shape
that would keep an integration small.

Coding CLIs treat a local model server as another HTTP endpoint on
`localhost`, with no login, no key and no quota. The common pattern:

1. Probe a cheap liveness endpoint (Ollama `GET /` or `/api/version`; LM
   Studio `GET /v1/models`; llama.cpp and vLLM `GET /health`).
2. List models (Ollama `GET /api/tags`; LM Studio `GET /api/v0/models`;
   others `GET /v1/models`). Ollama's `GET /api/ps` shows which are loaded in
   memory.
3. Populate a model picker from that response.
4. Hand inference to the OpenAI-compatible `/v1/` path.

A design proposal in a sibling launcher project
([pi-mono#1321](https://github.com/badlogic/pi-mono/issues/1321),
`single-source`) is close to a ready-made spec: a short-timeout `/api/tags`
probe, an `OLLAMA_HOST` override, manual config taking precedence over
auto-detection, and an explicit opt-out flag.

Least-effort integration paths, assuming "local" is modeled as a provider
type with no quota or auth concept:

- **`codex --oss --local-provider ollama`** points the already-managed Codex
  CLI at `http://localhost:11434/v1/` (default model `gpt-oss:20b`): no new
  install or login, just a flag in the Codex launch path
  (`multiple-sources`; context-window and RAM requirements disagree between
  sources, so verify before hardcoding either).
- **OpenCode** as a standalone harness: single-command install, local-model
  auto-discovery built in, no config templating to hide.
- **Aider** and **Crush** work but each has a footgun to paper over (Aider's
  `ollama_chat/` vs `ollama/` model prefix; Crush needs
  `discover_models: true`).
- `ollama launch <app>` already auto-configures several CLIs against a local
  model, so it is useful prior art for the profile-writing step.
