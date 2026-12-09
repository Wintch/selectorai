#!/usr/bin/env python3
"""Codex usage, read from Codex's own session transcripts. Everything runs
against a temp directory standing in for ~/.codex: no real `codex` is
launched and the real ~/.codex is never read."""
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from sai.providers import codex  # noqa: E402


def check(label, cond):
    print(f"  [{'ok' if cond else 'FAIL'}] {label}")
    if not cond:
        raise AssertionError(label)


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _event(epoch, rate_limits):
    return json.dumps({"timestamp": _iso(epoch), "type": "event_msg",
                       "payload": {"type": "token_count", "info": None, "rate_limits": rate_limits}})


def _write(home, day, name, lines):
    d = home / "sessions" / day
    d.mkdir(parents=True, exist_ok=True)
    f = d / name
    f.write_text("\n".join(lines) + "\n")
    return f


def _with_home(fn):
    real = codex._home
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        codex._home = lambda: home
        try:
            fn(home)
        finally:
            codex._home = real


def _win(pct, minutes, reset):
    return {"used_percent": pct, "window_minutes": minutes, "resets_at": reset}


def test_no_transcripts_is_honest_about_it():
    def run(home):
        s = codex.status()
        check("no-usage-api, no rows, a note", s["kind"] == "no-usage-api" and s["rows"] == [] and s["note"])
    _with_home(run)


def test_reads_latest_snapshot_and_labels_windows():
    def run(home):
        now = time.time()
        _write(home, "2026/12/08", "rollout-2026-12-08T10-00-00-aaa.jsonl",
               [_event(now - 7200, {"primary": _win(5.0, 300, now + 100), "secondary": None})])
        _write(home, "2026/12/09", "rollout-2026-12-09T10-00-00-bbb.jsonl",
               ["not json at all",
                _event(now - 3600, {"primary": _win(10.0, 300, now + 5000), "secondary": _win(40.4, 10080, now + 90000)}),
                json.dumps({"payload": {"type": "agent_message"}}),
                _event(now - 60, {"primary": _win(12.0, 300, now + 4900), "secondary": _win(41.0, 10080, now + 89900)})])
        s = codex.status()
        check("kind ok", s["kind"] == "ok")
        check("newest event wins", [r[1] for r in s["rows"]] == [12, 41])
        check("worst-case pct", s["pct_used"] == 41)
        check("labels from window_minutes", [r[0] for r in s["rows"]] == ["Session (5h)", "Weekly"])
        check("fresh reading carries no age suffix", "as of" not in s["rows"][0][2])
    _with_home(run)


def test_monthly_free_plan_window_and_age_suffix():
    def run(home):
        now = time.time()
        _write(home, "2026/12/09", "rollout-2026-12-09T10-00-00-ccc.jsonl",
               [_event(now - 7200, {"primary": _win(31.0, 43200, now + 86400 * 20), "secondary": None})])
        s = codex.status()
        check("monthly label", s["rows"][0][0] == "Monthly" and s["rows"][0][1] == 31)
        check("old reading says how old it is", "as of" in s["rows"][0][2])
    _with_home(run)


def test_skips_transcripts_without_a_reading():
    def run(home):
        now = time.time()
        _write(home, "2026/12/08", "rollout-2026-12-08T10-00-00-old.jsonl",
               [_event(now - 90000, {"primary": _win(7.0, 300, now + 500), "secondary": None})])
        _write(home, "2026/12/09", "rollout-2026-12-09T10-00-00-new.jsonl",
               [json.dumps({"payload": {"type": "agent_message"}}), _event(now - 5, {"primary": None})])
        s = codex.status()
        check("falls back to the older transcript", s["kind"] == "ok" and s["rows"][0][1] == 7)
    _with_home(run)


def test_window_that_already_reset_is_not_shown():
    def run(home):
        now = time.time()
        _write(home, "2026/12/09", "rollout-2026-12-09T10-00-00-ddd.jsonl",
               [_event(now - 90000, {"primary": _win(99.0, 300, now - 80000),
                                      "secondary": _win(60.0, 10080, now + 5000)})])
        s = codex.status()
        check("only the live window remains", [r[1] for r in s["rows"]] == [60])
        _write(home, "2026/12/10", "rollout-2026-12-10T10-00-00-eee.jsonl",
               [_event(now - 90000, {"primary": _win(99.0, 300, now - 80000), "secondary": None})])
        s = codex.status()
        check("nothing live -> no rows, says the window reset",
              s["rows"] == [] and s["pct_used"] is None and s["note"] == codex.t("note_codex_window_reset"))
    _with_home(run)


def test_login_after_the_reading_hides_it():
    def run(home):
        now = time.time()
        _write(home, "2026/12/09", "rollout-2026-12-09T10-00-00-fff.jsonl",
               [_event(now - 3600, {"primary": _win(50.0, 43200, now + 5000), "secondary": None})])
        auth = home / "auth.json"
        auth.write_text("{}")
        os.utime(auth, (now - 7200, now - 7200))
        check("login older than the reading: shown", codex.status()["kind"] == "ok")
        os.utime(auth, (now, now))
        s = codex.status()
        check("login newer than the reading: hidden, explained",
              s["rows"] == [] and s["note"] == codex.t("note_codex_login_changed"))
    _with_home(run)


def test_only_looks_at_the_newest_transcripts():
    def run(home):
        now = time.time()
        for i in range(codex._MAX_FILES + 2):
            _write(home, f"2026/12/{i + 1:02d}", f"rollout-x{i}.jsonl", [json.dumps({"payload": {"type": "agent_message"}})])
        _write(home, "2026/11/01", "rollout-very-old.jsonl",
               [_event(now - 99999, {"primary": _win(3.0, 300, now + 500), "secondary": None})])
        check("gives up after _MAX_FILES", codex.status()["rows"] == [])
    _with_home(run)


def test_status_never_launches_anything():
    import subprocess
    real = subprocess.run
    subprocess.run = lambda *a, **k: (_ for _ in ()).throw(AssertionError("status() must not subprocess"))
    try:
        _with_home(lambda home: codex.status())
    finally:
        subprocess.run = real
    check("no subprocess", True)


if __name__ == "__main__":
    test_no_transcripts_is_honest_about_it()
    test_reads_latest_snapshot_and_labels_windows()
    test_monthly_free_plan_window_and_age_suffix()
    test_skips_transcripts_without_a_reading()
    test_window_that_already_reset_is_not_shown()
    test_login_after_the_reading_hides_it()
    test_only_looks_at_the_newest_transcripts()
    test_status_never_launches_anything()
    print("codex usage: all ok")
