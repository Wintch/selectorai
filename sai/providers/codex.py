"""Codex CLI provider."""
import json
import os
import subprocess
from pathlib import Path

from sai import session
from sai.i18n import t

NAME = "codex"
LABEL = "Codex CLI (OpenAI)"
BIN = "codex"
INSTALL_CMD = "curl -fsSL https://chatgpt.com/codex/install.sh | sh"
UPDATE_CMD = ["codex", "update"]
# `codex login --help` -> `--device-auth` explicitly requests the URL+code
# flow (phone-friendly, vs. defaulting to auto-opening a local browser).
LOGIN_CMD = ["codex", "login", "--device-auth"]
LOGIN_STATUS_CMD = ["codex", "login", "status"]


def last_used_epoch():
    f = Path.home() / ".codex" / "history.jsonl"
    return int(f.stat().st_mtime) if f.exists() else 0


def status():
    # Codex exposes no usage/quota readout anywhere a script can reach
    # (no `/usage`-style headless command, no local file), and launches are
    # exec'd — never piped — so there's no captured output to scan for a
    # rate-limit error either (docs/ARCHITECTURE.md rule 3). So there is
    # honestly nothing to report: kind "no-usage-api", no quota rows.
    return {"pct_used": None, "rows": [], "note": t("note_codex_no_cli_usage"), "kind": "no-usage-api"}


def list_models():
    # No `models` subcommand anywhere in `codex --help` (verified
    # 2026-08-17) — model choice is only ever a `-m <name>`
    # flag on individual invocations, with no enumerable list exposed by
    # the CLI at all. Nothing to return.
    return None


def check_update():
    # `~/.codex/version.json` is maintained by Codex itself in the
    # background (confirmed live, docs/CAPABILITIES.md), e.g.
    # {"latest_version":"0.154.0","last_checked_at":"...",
    # "dismissed_version":null} — a pure file read, no network call
    # needed for the check itself. `codex --version` (installed version)
    # is likewise local/instant, just the binary printing its own build.
    try:
        installed = subprocess.run(
            ["codex", "--version"], capture_output=True, text=True, timeout=5
        ).stdout.strip().split()[-1]
    except Exception:
        installed = None
    try:
        latest = json.loads((Path.home() / ".codex" / "version.json").read_text()).get("latest_version")
    except Exception:
        latest = None
    if installed is None and latest is None:
        return None
    update_available = (installed != latest) if (installed and latest) else None
    return {"installed": installed, "latest": latest, "update_available": update_available}


def launch(yolo, prompt, cont):
    if yolo:
        print(t("launch_codex_yolo"))
        extra = ["--dangerously-bypass-approvals-and-sandbox"]
    else:
        print(t("launch_codex_safe"))
        extra = ["--ask-for-approval", "never", "--sandbox", "workspace-write"]
    sub = []
    if cont:
        print(t("launch_codex_resume"))
        sub = ["resume", "--last"]
    args = ["codex"] + sub + extra
    if prompt:
        args.append(prompt)
    # exec'd, same as claude/agy — Codex is a full-screen TUI and checks
    # isatty(stdout) at startup. Routed through wrap_launch so a persisted
    # `background on` (see sai/session.py) transparently runs this inside
    # a reattachable tmux session instead — a no-op argv passthrough when
    # tmux is unavailable/disabled/already-nested.
    args = session.wrap_launch(NAME, args)
    os.execvp(args[0], args)
