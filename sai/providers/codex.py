"""Codex CLI provider."""
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

from sai import session
from sai.i18n import t
from sai.timeutil import _reset_with_countdown, fmt_ago

NAME = "codex"
LABEL = "Codex CLI (OpenAI)"
BIN = "codex"
INSTALL_CMD = "curl -fsSL https://chatgpt.com/codex/install.sh | sh"
UPDATE_CMD = ["codex", "update"]
# `codex login --help` -> `--device-auth` explicitly requests the URL+code
# flow (phone-friendly, vs. defaulting to auto-opening a local browser).
LOGIN_CMD = ["codex", "login", "--device-auth"]
LOGIN_STATUS_CMD = ["codex", "login", "status"]


def _home():
    return Path.home() / ".codex"


def last_used_epoch():
    f = _home() / "history.jsonl"
    return int(f.stat().st_mtime) if f.exists() else 0


# Codex records its own rate-limit readout in every session transcript
# (~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl): each turn appends an event
#   {"timestamp": "...Z", "payload": {"type": "token_count",
#     "rate_limits": {"primary":   {"used_percent": 31.0,
#                                   "window_minutes": 43200,
#                                   "resets_at": <epoch>},
#                     "secondary": null | {...}, "plan_type": "free", ...}}}
# Verified 2026-12-09 against real files on a free plan (one 30-day window).
# It is the same number the TUI's /status prints, but read from a file the
# CLI already wrote: nothing is launched, nothing touches the network, and
# nothing runs in the background. The price is that it is only as fresh as
# the last Codex turn, so status() below refuses to show it when it can no
# longer be true (window reset since, or the login changed since).
_TAIL_BYTES = 1 << 20  # transcripts can be huge; the newest event is at the end
_MAX_FILES = 8         # newest transcripts to look through for a snapshot


def _rollouts_newest_first():
    """Yield transcript paths, newest first, without walking the whole tree:
    the layout is sessions/YYYY/MM/DD/rollout-<timestamp>-<id>.jsonl, so
    reverse-sorted directory names and file names are already time order."""
    root = _home() / "sessions"

    def subdirs(d):
        try:
            return sorted((x for x in d.iterdir() if x.is_dir()), reverse=True)
        except OSError:
            return []

    for y in subdirs(root):
        for m in subdirs(y):
            for d in subdirs(m):
                try:
                    files = sorted(d.glob("rollout-*.jsonl"), reverse=True)
                except OSError:
                    continue
                yield from files


def _snapshot_from(path):
    """(timestamp_epoch, rate_limits dict) of the last token_count event that
    carries rate limits in this transcript, or None."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - _TAIL_BYTES))
            data = fh.read()
    except OSError:
        return None
    best = None
    for raw in data.splitlines():
        if b"rate_limits" not in raw:
            continue
        try:
            ev = json.loads(raw)
        except ValueError:
            continue  # the first line of a tail read can be cut in half
        pl = ev.get("payload") if isinstance(ev, dict) else None
        if not isinstance(pl, dict) or pl.get("type") != "token_count":
            continue
        rl = pl.get("rate_limits")
        if not isinstance(rl, dict) or not any(
            isinstance(rl.get(k), dict) and isinstance(rl[k].get("used_percent"), (int, float))
            for k in ("primary", "secondary")
        ):
            continue  # an event without any window is not a reading
        try:
            ts = datetime.fromisoformat(str(ev.get("timestamp")).replace("Z", "+00:00")).timestamp()
        except ValueError:
            continue
        best = (ts, rl)
    return best


def _latest_snapshot():
    for i, f in enumerate(_rollouts_newest_first()):
        if i >= _MAX_FILES:
            break
        snap = _snapshot_from(f)
        if snap:
            return snap
    return None


def _window_label(minutes):
    if minutes == 300:
        return t("label_session_5h")
    if minutes == 10080:
        return t("label_weekly")
    if minutes == 43200:
        return t("label_monthly")
    if not isinstance(minutes, (int, float)) or minutes <= 0:
        return t("label_limit")
    if minutes % 1440 == 0:
        return t("label_codex_window_d", n=int(minutes // 1440))
    return t("label_codex_window_h", n=max(1, int(round(minutes / 60))))


def status():
    snap = _latest_snapshot()
    if snap is None:
        return {"pct_used": None, "rows": [], "note": t("note_codex_no_snapshot"), "kind": "no-usage-api"}
    ts, rl = snap
    # A re-login (possibly to another account) rewrites auth.json; a number
    # recorded before that may describe a different account.
    try:
        if (_home() / "auth.json").stat().st_mtime > ts:
            return {"pct_used": None, "rows": [], "note": t("note_codex_login_changed"), "kind": "no-usage-api"}
    except OSError:
        pass
    now = time.time()
    rows = []
    for key in ("primary", "secondary"):
        w = rl.get(key)
        if not isinstance(w, dict) or not isinstance(w.get("used_percent"), (int, float)):
            continue
        reset = w.get("resets_at")
        if not isinstance(reset, (int, float)):
            continue
        if reset <= now:
            # That window rolled over after the last recorded turn: the old
            # percentage no longer applies and the new one is unknown.
            continue
        pct = max(0, min(100, int(round(w["used_percent"]))))
        when = datetime.fromtimestamp(reset).strftime("%b %d, %H:%M")
        text = _reset_with_countdown(when, epoch=reset)
        if now - ts > 600:
            text += t("codex_as_of", ago=fmt_ago(int(ts)))
        rows.append((_window_label(w.get("window_minutes")), pct, text))
    if not rows:
        return {"pct_used": None, "rows": [], "note": t("note_codex_window_reset"), "kind": "no-usage-api"}
    return {"pct_used": max(r[1] for r in rows), "rows": rows, "note": None, "kind": "ok"}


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
        latest = json.loads((_home() / "version.json").read_text()).get("latest_version")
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
