"""Hermes Agent provider (Nous Research).

Hermes is a model-agnostic agent: it has no quota of its own, the quota
belongs to whichever backend its credential pool points at (Nous Portal,
OpenRouter, Codex, Anthropic, a custom endpoint). So it is modelled like
Codex: no usage numbers, always "no-usage-api".

VERIFIED 2026-12-09 against a real install, Hermes Agent v1.0.0
(2026.9.24, stable channel), by running only read-only commands
(`--version`, `--help`, `chat --help`, `auth --help`, `auth add --help`,
`auth list`, `update --check`, `status`):
  - installer: curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash
    (user-level, writes ~/.hermes and ~/.local/bin/hermes; installed with
    --no-gateway-service so nothing stays in background; no sudo was needed)
  - `hermes --version` -> "Hermes Agent v1.0.0 (2026.9.24) · stable · local <sha>"
  - `hermes update --check` -> "Up to date with the latest release (...)";
    read-only by its own help text. The "update available" wording was never
    seen, so only the up-to-date case is parsed.
  - `hermes auth add <provider>` REQUIRES the provider; with no provider it
    errors, so LOGIN_CMD is `hermes model` (interactive provider + login).
  - `hermes auth list` is a non-interactive credential listing.
  - `--yolo`, `-c/--continue [NAME]` exist on both bare `hermes` and `chat`;
    `chat -q PROMPT` seeds an interactive session on a TTY. `-q` does NOT
    exist at top level.
  - `--safe-mode` exists but disables user config/plugins/MCP: not a "safer
    default" and deliberately unused.
  - `hermes usage --json` exists but covers only some backends: left out of
    status() on purpose (not run; rule 1).
  - after one real `hermes chat -Q -q ...` run (NVIDIA NIM key in the pool),
    `~/.hermes/state.db` and `state.db-wal` were touched at once, so
    last_used_epoch() is verified (it stat()s exactly those files).
"""
import os
import re
import subprocess
from pathlib import Path

from sai import session
from sai.i18n import t
from sai.providers.base import _extract

NAME = "hermes"
LABEL = "Hermes Agent (Nous Research)"
BIN = "hermes"
# Flags (all in the installer's own --help): no login-time background
# service (selectorai's rule for Hermes is "nothing runs unless the picker
# launched it"), and no Chromium / computer-use driver, which a terminal
# coding session does not need. The interactive setup wizard still runs.
INSTALL_CMD = (
    "curl -fsSL https://hermes-agent.nousresearch.com/install.sh"
    " | bash -s -- --no-gateway-service --skip-browser --skip-computer-use"
)
UPDATE_CMD = ["hermes", "update"]
# `hermes login` is deprecated upstream and `hermes auth add` needs a
# provider argument, so the interactive `hermes model` picker is the entry
# point: it chooses provider + model and walks through that provider's own
# login or key prompt. Keys for a known provider can also be added with
# `hermes auth add <provider> --type api-key` (prompts, hidden). Verified:
# bare `--api-key` is an argparse error, it needs a value. selectorai never sees a key.
LOGIN_CMD = ["hermes", "model"]
LOGIN_STATUS_CMD = ["hermes", "auth", "list"]


def _home():
    return Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")


def last_used_epoch():
    # Verified 2026-12-09: a real run updates state.db and state.db-wal.
    home = _home()
    cands = [home / "state.db", home / "state.db-wal"]
    sessions = home / "sessions"
    try:
        cands += list(sessions.iterdir()) if sessions.is_dir() else []
    except OSError:
        pass
    best = 0
    for f in cands:
        try:
            best = max(best, int(f.stat().st_mtime))
        except OSError:
            continue
    return best


def status():
    # No quota concept: see the module docstring. Not shelling out to
    # `hermes usage` — unverified live, and it only covers some backends.
    return {"pct_used": None, "rows": [], "note": t("note_hermes_no_quota"), "kind": "no-usage-api"}


def list_models():
    # Model choice lives in `hermes model` (interactive) and the credential
    # pool; no confirmed non-interactive, side-effect-free listing.
    return None


def check_update():
    # Installed version from `hermes --version` (local). `hermes update
    # --check` is read-only (it installs nothing) but does contact the
    # release channel, like Grok's check; only its "Up to date" result is
    # understood, anything else leaves latest/update_available unknown.
    try:
        out = subprocess.run(["hermes", "--version"], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return None
    installed = _extract(out, r"v?(\d+\.\d+(?:\.\d+)*)")
    if installed is None:
        return None
    latest = update_available = None
    try:
        chk = subprocess.run(["hermes", "update", "--check"], capture_output=True, text=True, timeout=30).stdout
    except Exception:
        chk = ""
    if re.search(r"up to date", chk, re.I):
        latest, update_available = installed, False
    return {"installed": installed, "latest": latest, "update_available": update_available}


def launch(yolo, prompt, cont):
    # No per-launch "safer" flag exists: approvals are the persisted
    # `approvals.mode` (manual/smart/off) in config.yaml, so the non-yolo
    # launch just honours whatever the user configured. --yolo bypasses all
    # dangerous-command approvals. Documented exception in BEHAVIOR.md.
    flags = []
    if yolo:
        print(t("launch_hermes_yolo"))
        flags.append("--yolo")
    else:
        print(t("launch_hermes_safe"))
    if cont:
        print(t("launch_hermes_resume"))
        flags.append("--continue")
    if prompt:
        # `-q` only exists on the `chat` subcommand; on a TTY it seeds an
        # interactive session with the prompt as the first turn. Flags go
        # after `chat` because `--continue` takes an optional value and
        # would swallow a following subcommand name.
        args = ["hermes", "chat"] + flags + ["-q", prompt]
    else:
        args = ["hermes"] + flags
    args = session.wrap_launch(NAME, args)
    os.execvp(args[0], args)
