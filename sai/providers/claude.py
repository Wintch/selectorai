"""Claude Code provider."""
import os
import re
import subprocess
from pathlib import Path

from sai import session
from sai.i18n import t
from sai.providers.base import _extract
from sai.timeutil import _reset_with_countdown

NAME = "claude"
LABEL = "Claude Code (Anthropic)"
BIN = "claude"
INSTALL_CMD = "curl -fsSL https://claude.ai/install.sh | bash"
UPDATE_CMD = ["claude", "update"]
# Verified against `claude auth --help` -> `login` subcommand.
LOGIN_CMD = ["claude", "auth", "login"]
LOGIN_STATUS_CMD = ["claude", "auth", "status"]

# `claude models --help` (verified 2026-08-17) has no
# dedicated `models` subcommand at all — it just reprints the general
# --help text. The only place model names show up anywhere in the CLI is
# the --help text's own alias list. MODELS_STATIC (read by sai.models,
# not part of the provider contract itself) tells callers this list came
# from that static text, not a live query, so they can say so instead of
# implying it's fresh.
MODELS_STATIC = True
_STATIC_MODEL_ALIASES = ["fable", "opus", "sonnet", "haiku"]


def last_used_epoch():
    f = Path.home() / ".claude" / "history.jsonl"
    return int(f.stat().st_mtime) if f.exists() else 0


def status():
    try:
        out = subprocess.run(
            ["claude", "-p", "/usage"], capture_output=True, text=True, timeout=20
        ).stdout
    except Exception:
        out = ""
    session = _extract(out, r"Current session: (\d+)(?=% used)")
    s_reset = _extract(out, r"^Current session:.*resets (.*)$", re.M)
    week = _extract(out, r"Current week \(all models\): (\d+)(?=% used)")
    w_reset = _extract(out, r"^Current week \(all models\):.*resets (.*)$", re.M)
    fable = _extract(out, r"Current week \(Fable\): (\d+)(?=% used)")
    f_reset = _extract(out, r"^Current week \(Fable\):.*resets (.*)$", re.M)

    # One row per bucket that was actually parsed. Claude Code versions
    # differ in which buckets /usage prints (a recent build printed only the
    # weekly ones, no "Current session" line), so a missing bucket is simply
    # absent — never rendered as a made-up "0% used / reset unknown" row,
    # and never counted toward the worst-case percentage.
    buckets = [
        (t("label_session_5h"), session, s_reset),
        (t("label_weekly"), week, w_reset),
        (t("label_weekly_fable"), fable, f_reset),
    ]
    rows = [
        (label, int(pct), _reset_with_countdown(reset or t("unknown")))
        for label, pct, reset in buckets
        if pct is not None
    ]
    if not rows:
        return {"pct_used": None, "rows": [], "note": t("note_claude_login_expired"), "kind": "auth-needed"}
    pct_used = max(pct for _, pct, _ in rows)
    return {"pct_used": pct_used, "rows": rows, "note": None, "kind": "ok"}


def list_models():
    # Static, not a probe — see MODELS_STATIC above for why there's
    # nothing to safely call here. list(...) so callers can't mutate the
    # module-level constant through the returned list.
    return list(_STATIC_MODEL_ALIASES)


def check_update():
    # `claude doctor` is local and confirmed live not to require login
    # (docs/CAPABILITIES.md) — safe to call automatically on every
    # status/menu run, unlike `claude update`, which would actually
    # install one. Real confirmed output:
    #   Running: native (2.1.272)
    #   ...
    #   Last update attempt: success → 2.1.272 (2026-09-15)
    # doctor has NO "newest published version" field. "Last update attempt
    # → X" is only the version the last background auto-update installed,
    # which equals the running version right after any update — so equality
    # proves nothing about whether something newer exists. Only a mismatch
    # is a real signal: an update was already installed but this binary
    # predates it (restart pending). Otherwise latest/update_available are
    # None (unknown), never a claimed "up to date".
    try:
        out = subprocess.run(["claude", "doctor"], capture_output=True, text=True, timeout=15).stdout
    except Exception:
        return None
    installed = _extract(out, r"Running: \S+ \(([^)]+)\)")
    if installed is None:
        return None
    attempt_status = _extract(out, r"Last update attempt: (\S+)")
    attempt_version = _extract(out, r"Last update attempt: \S+ → (\S+)")
    latest = attempt_version if attempt_status == "success" and attempt_version != installed else None
    update_available = True if latest else None
    return {"installed": installed, "latest": latest, "update_available": update_available}


def launch(yolo, prompt, cont):
    # Default: --permission-mode auto — Claude Code's own classifier
    # (rules-based allow/soft_deny/hard_deny, see `claude auto-mode
    # --help`) decides what to auto-approve, instead of bypassing
    # permission checks entirely. --yolo keeps the full bypass available
    # for when that's actually wanted, same shape as Codex's --yolo.
    if yolo:
        args = ["claude", "--dangerously-skip-permissions"]
    else:
        args = ["claude", "--permission-mode", "auto"]
    if cont:
        args.append("--continue")
    print(t("launch_claude", flags=" ".join(args[1:])))
    if prompt:
        args.append(prompt)
    # See sai/providers/codex.py's launch() comment: routed through
    # wrap_launch so a persisted `background on` runs this inside a
    # reattachable tmux session — no-op passthrough otherwise.
    args = session.wrap_launch(NAME, args)
    os.execvp(args[0], args)
