#!/usr/bin/env python3
"""Plain-python3 test: feed each provider's status() function canned CLI
output (never a real subprocess — subprocess.run is monkeypatched for the
whole test) and assert the returned dict has the documented shape,
including the "kind" field (see sai/providers/base.py's contract
docstring). Also covers each provider's launch() argv (os.execvp is
stubbed, nothing is ever exec'd) and Codex's always-"no-usage-api" status.

Never touches ~/.selectorai and never subprocesses a real AI CLI.
"""
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from sai.providers import antigravity, claude, codex, grok  # noqa: E402


def check(label, cond):
    status = "ok" if cond else "FAIL"
    print(f"  [{status}] {label}")
    if not cond:
        raise AssertionError(label)


def assert_status_shape(label, st):
    check(f"{label}: is dict", isinstance(st, dict))
    check(f"{label}: has pct_used/rows/note/kind keys", set(st.keys()) == {"pct_used", "rows", "note", "kind"})
    check(f"{label}: kind is a known value", st["kind"] in ("ok", "auth-needed", "not-checked", "no-usage-api"))
    check(f"{label}: rows is a list", isinstance(st["rows"], list))
    for row in st["rows"]:
        check(f"{label}: row is a 3-tuple", len(row) == 3)


class _FakeRun:
    """Drop-in for subprocess.run that returns canned stdout for a given
    argv prefix and refuses (raises) anything unrecognized — so a bug that
    would otherwise shell out to a real `claude`/`codex`/`agy`/`grok`
    fails the test loudly instead of silently popping a browser."""

    def __init__(self, canned):
        self.canned = canned  # {tuple(argv): stdout}
        self.calls = []

    def __call__(self, cmd, *args, **kwargs):
        self.calls.append(cmd)
        key = tuple(cmd) if isinstance(cmd, list) else cmd
        if key not in self.canned:
            raise AssertionError(f"unexpected subprocess.run call, would hit a real CLI: {cmd!r}")

        class _Result:
            stdout = self.canned[key]
            returncode = 0

        return _Result()


def test_claude_ok(monkeypatch_run):
    # Real confirmed format (see sai/providers/claude.py's status()):
    # "Current session: N% used ... resets <text>" lines.
    out = (
        "Current session: 40% used, resets Aug 21, 4am (America/New_York)\n"
        "Current week (all models): 10% used, resets Aug 24, 9am (America/New_York)\n"
    )
    monkeypatch_run({("claude", "-p", "/usage"): out})
    st = claude.status()
    assert_status_shape("claude ok", st)
    check("claude ok: kind == ok", st["kind"] == "ok")
    check("claude ok: pct_used == 40", st["pct_used"] == 40)
    check("claude ok: 2 rows", len(st["rows"]) == 2)


def test_claude_no_session_bucket_is_not_fabricated(monkeypatch_run):
    # Some Claude Code builds print only the weekly buckets. The missing
    # "Current session" bucket must be absent, not a made-up 0% row, and
    # must not count toward pct_used.
    out = (
        "Current week (all models): 30% used, resets Aug 24, 9am (America/New_York)\n"
        "Current week (Fable): 10% used, resets Aug 24, 9am (America/New_York)\n"
    )
    monkeypatch_run({("claude", "-p", "/usage"): out})
    st = claude.status()
    assert_status_shape("claude weekly-only", st)
    check("claude weekly-only: kind == ok", st["kind"] == "ok")
    check("claude weekly-only: 2 rows (no fabricated session row)", len(st["rows"]) == 2)
    check("claude weekly-only: pct_used == 30", st["pct_used"] == 30)
    check("claude weekly-only: no row claims an unknown reset", all("unknown" not in r[2].lower() for r in st["rows"]))


def test_claude_login_expired(monkeypatch_run):
    monkeypatch_run({("claude", "-p", "/usage"): "Please run /login to authenticate.\n"})
    st = claude.status()
    assert_status_shape("claude auth-needed", st)
    check("claude auth-needed: kind == auth-needed", st["kind"] == "auth-needed")
    check("claude auth-needed: pct_used is None", st["pct_used"] is None)
    check("claude auth-needed: no rows", st["rows"] == [])


def test_antigravity_ok(monkeypatch_run):
    # Real confirmed format (tab-separated, "% remaining"):
    #   Gemini Models\tWeekly Limit Remaining\t60%\t2026-08-22T00:00:00Z
    out = (
        "Gemini Models\tWeekly Limit Remaining\t60%\t2026-08-22T00:00:00Z\n"
        "Claude and GPT models\tWeekly Limit Remaining\t100%\t2026-08-24T00:00:00Z\n"
    )
    monkeypatch_run({("agy", "-p", "/usage"): out})
    antigravity.set_check_enabled(True)
    try:
        st = antigravity.status()
    finally:
        antigravity.set_check_enabled(False)
    assert_status_shape("antigravity ok", st)
    check("antigravity ok: kind == ok", st["kind"] == "ok")
    # 60% remaining -> 40% used; 100% remaining -> 0% used; worst-case max.
    check("antigravity ok: pct_used == 40", st["pct_used"] == 40)
    check("antigravity ok: 2 rows", len(st["rows"]) == 2)


def test_antigravity_not_checked():
    antigravity.set_check_enabled(False)
    st = antigravity.status()
    assert_status_shape("antigravity not-checked", st)
    check("antigravity not-checked: kind == not-checked", st["kind"] == "not-checked")
    check("antigravity not-checked: pct_used is None", st["pct_used"] is None)


def test_antigravity_no_usage(monkeypatch_run):
    monkeypatch_run({("agy", "-p", "/usage"): "not authenticated\n"})
    antigravity.set_check_enabled(True)
    try:
        st = antigravity.status()
    finally:
        antigravity.set_check_enabled(False)
    assert_status_shape("antigravity auth-needed (no usage)", st)
    check("antigravity no-usage: kind == auth-needed", st["kind"] == "auth-needed")


def test_grok_not_checked():
    grok.set_check_enabled(False)
    st = grok.status()
    assert_status_shape("grok not-checked", st)
    check("grok not-checked: kind == not-checked", st["kind"] == "not-checked")
    check("grok not-checked: pct_used is None", st["pct_used"] is None)


# Fake tmux pane text, same shape confirmed live 2026-08-18 (Grok Build
# 1.0.5) via `/info` + Tab + Tab inside a real
# tmux session — see sai/providers/grok.py's _live_usage_limit()
# docstring. The "│ ❯" substring is the ready-prompt marker
# _live_usage_limit polls for; "Weekly limit"/"%"/"Resets:" are what it
# regex-searches for once ready.
_GROK_PANE_WITH_USAGE = (
    "  │  Weekly limit (Standard)                        │\n"
    "  │  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░  40%          │\n"
    "  │  Resets: August 21, 21:00                    │\n"
    "  │ ❯                                             │\n"
)
_GROK_PANE_NO_USAGE = "  │ ❯                                             │\n"


def test_grok_ok(monkeypatch_run):
    session_name = grok._PROBE_SESSION
    monkeypatch_run({
        ("tmux", "kill-session", "-t", session_name): "",
        ("tmux", "new-session", "-d", "-s", session_name, "-x", "200", "-y", "50", *grok._PROBE_CMD): "",
        ("tmux", "capture-pane", "-t", session_name, "-p"): _GROK_PANE_WITH_USAGE,
        ("tmux", "send-keys", "-t", session_name, "/info"): "",
        ("tmux", "send-keys", "-t", session_name, "Enter"): "",
        ("tmux", "send-keys", "-t", session_name, "Escape"): "",
    })
    orig_available = grok.session.available
    orig_sleep = grok.time.sleep
    orig_has_login = grok._has_login
    grok.session.available = lambda: True
    grok._has_login = lambda: True
    grok.time.sleep = lambda s: None  # this test's pane is "ready" from the first capture, so nothing waits on real time
    grok.set_check_enabled(True)
    try:
        st = grok.status()
    finally:
        grok.session.available = orig_available
        grok.time.sleep = orig_sleep
        grok._has_login = orig_has_login
        grok.set_check_enabled(False)
    assert_status_shape("grok ok", st)
    check("grok ok: kind == ok", st["kind"] == "ok")
    check("grok ok: pct_used == 40", st["pct_used"] == 40)
    check("grok ok: 1 row", len(st["rows"]) == 1)
    check("grok ok: row label is grok's own text", st["rows"][0][0] == "Weekly limit (Standard)")
    check("grok ok: reset text includes grok's own date", "August 21, 21:00" in st["rows"][0][2])


def test_grok_no_usage(monkeypatch_run):
    session_name = grok._PROBE_SESSION
    monkeypatch_run({
        ("tmux", "kill-session", "-t", session_name): "",
        ("tmux", "new-session", "-d", "-s", session_name, "-x", "200", "-y", "50", *grok._PROBE_CMD): "",
        ("tmux", "capture-pane", "-t", session_name, "-p"): _GROK_PANE_NO_USAGE,
        ("tmux", "send-keys", "-t", session_name, "/info"): "",
        ("tmux", "send-keys", "-t", session_name, "Enter"): "",
        ("tmux", "send-keys", "-t", session_name, "Tab"): "",
        ("tmux", "send-keys", "-t", session_name, "Escape"): "",
    })
    orig_available = grok.session.available
    orig_sleep = grok.time.sleep
    orig_has_login = grok._has_login
    grok.session.available = lambda: True
    grok._has_login = lambda: True
    grok.time.sleep = lambda s: None
    grok.set_check_enabled(True)
    try:
        st = grok.status()
    finally:
        grok.session.available = orig_available
        grok.time.sleep = orig_sleep
        grok._has_login = orig_has_login
        grok.set_check_enabled(False)
    assert_status_shape("grok no-usage", st)
    check("grok no-usage: kind == no-usage-api", st["kind"] == "no-usage-api")
    check("grok no-usage: pct_used is None", st["pct_used"] is None)
    check("grok no-usage: no rows", st["rows"] == [])


def test_grok_no_stored_login_never_starts_grok(monkeypatch_run):
    # Regression 2026-12-09: with an expired session the probe's real grok
    # started its own browser sign-in. No stored login -> report auth-needed
    # and make NO subprocess call at all (the fake raises on any call).
    monkeypatch_run({})
    subprocess.run.calls.clear()
    orig_available, orig_login = grok.session.available, grok._has_login
    grok.session.available = lambda: True
    grok._has_login = lambda: False
    grok.set_check_enabled(True)
    try:
        st = grok.status()
    finally:
        grok.session.available, grok._has_login = orig_available, orig_login
        grok.set_check_enabled(False)
    assert_status_shape("grok no-login", st)
    check("grok no-login: kind == auth-needed", st["kind"] == "auth-needed")
    check("grok no-login: grok/tmux never invoked", subprocess.run.calls == [])


def test_grok_login_screen_is_auth_needed(monkeypatch_run):
    session_name = grok._PROBE_SESSION
    monkeypatch_run({
        ("tmux", "kill-session", "-t", session_name): "",
        ("tmux", "new-session", "-d", "-s", session_name, "-x", "200", "-y", "50", *grok._PROBE_CMD): "",
        ("tmux", "capture-pane", "-t", session_name, "-p"): "Approve in your browser to finish signing in.\n   WTHT-CEYV\nMake sure your browser shows this code.\nClick to copy sign-in URL\nWaiting for approval…\n   ctrl+q  quit\n",  # captured from grok 1.0.106
        ("tmux", "send-keys", "-t", session_name, "Escape"): "",
    })
    orig_available, orig_login, orig_sleep = grok.session.available, grok._has_login, grok.time.sleep
    grok.session.available = lambda: True
    grok._has_login = lambda: True
    grok.time.sleep = lambda s: None
    grok.set_check_enabled(True)
    try:
        st = grok.status()
    finally:
        grok.session.available, grok._has_login, grok.time.sleep = orig_available, orig_login, orig_sleep
        grok.set_check_enabled(False)
    check("grok login screen: kind == auth-needed", st["kind"] == "auth-needed")


def test_grok_login_screen_regex_matches_the_captured_screen():
    real = "Approve in your browser to finish signing in.\nWaiting for approval…"
    check("captured login screen matches", bool(grok._LOGIN_SCREEN_RE.search(real)))
    check("the ready prompt does not", not grok._LOGIN_SCREEN_RE.search("Ask anything…  /info for session details"))


def test_grok_probe_cannot_open_a_browser():
    check("probe runs grok with no display and a failing BROWSER",
          grok._PROBE_CMD[:6] == ["env", "-u", "DISPLAY", "-u", "WAYLAND_DISPLAY", "BROWSER=/bin/false"]
          and grok._PROBE_CMD[-1] == "grok")


def test_grok_has_login_reads_no_secrets():
    import tempfile
    from pathlib import Path as P
    orig = P.home
    with tempfile.TemporaryDirectory() as tmp:
        P.home = classmethod(lambda cls: P(tmp))
        try:
            check("no auth.json -> False", grok._has_login() is False)
            (P(tmp) / ".grok").mkdir()
            (P(tmp) / ".grok" / "auth.json").write_text('{"scope": {"key": "k"}}')
            check("entry without refresh_token -> False", grok._has_login() is False)
            (P(tmp) / ".grok" / "auth.json").write_text('{"scope": {"refresh_token": "x"}}')
            check("entry with refresh_token -> True", grok._has_login() is True)
        finally:
            P.home = orig


def test_grok_tmux_missing():
    orig_available = grok.session.available
    grok.session.available = lambda: False
    grok.set_check_enabled(True)
    try:
        st = grok.status()
    finally:
        grok.session.available = orig_available
        grok.set_check_enabled(False)
    assert_status_shape("grok no-tmux", st)
    check("grok no-tmux: kind == no-usage-api", st["kind"] == "no-usage-api")


def test_codex_has_no_dead_ratelimit_machinery():
    # Launches are exec'd, never captured, so nothing could ever call these;
    # they were removed rather than kept as dead code.
    check("codex: no record_codex_ratelimit", not hasattr(codex, "record_codex_ratelimit"))
    check("codex: no clear_codex_ratelimit", not hasattr(codex, "clear_codex_ratelimit"))


def _captured_launch(module, yolo, prompt=None, cont=False):
    """Run module.launch() with os.execvp and wrap_launch stubbed; returns
    the argv it would have exec'd."""
    captured = {}

    def fake_execvp(file, argv):
        captured["argv"] = list(argv)

    orig_exec = os.execvp
    orig_wrap = module.session.wrap_launch
    os.execvp = fake_execvp
    module.session.wrap_launch = lambda name, argv: argv
    try:
        module.launch(yolo, prompt, cont)
    finally:
        os.execvp = orig_exec
        module.session.wrap_launch = orig_wrap
    return captured["argv"]


def test_antigravity_launch_default_is_not_a_permission_bypass():
    argv = _captured_launch(antigravity, yolo=False)
    check("antigravity default: uses --mode auto", argv[:3] == ["agy", "--mode", "auto"])
    check("antigravity default: no permission bypass", "--dangerously-skip-permissions" not in argv)


def test_antigravity_launch_yolo_bypasses_permissions():
    argv = _captured_launch(antigravity, yolo=True)
    check("antigravity yolo: permission bypass present", "--dangerously-skip-permissions" in argv)
    check("antigravity yolo: no --mode", "--mode" not in argv)


def test_antigravity_launch_continue_and_prompt():
    argv = _captured_launch(antigravity, yolo=False, prompt="hello", cont=True)
    check("antigravity: --continue passed", "--continue" in argv)
    check("antigravity: prompt passed interactively", argv[-2:] == ["--prompt-interactive", "hello"])


def test_claude_launch_default_vs_yolo():
    default = _captured_launch(claude, yolo=False)
    check("claude default: --permission-mode auto", default[:3] == ["claude", "--permission-mode", "auto"])
    check("claude yolo: bypass", "--dangerously-skip-permissions" in _captured_launch(claude, yolo=True))


def test_grok_last_used_walks_per_cwd_session_dirs():
    # Observed layout: sessions/<encoded cwd>/<session-id>/<files>, with no
    # top-level history.jsonl. A continued session only touches files two
    # levels down, so a shallow stat of sessions/ would miss it.
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        sess = Path(tmp) / ".grok" / "sessions" / "%2Fsome%2Fproject" / "abc123"
        sess.mkdir(parents=True)
        f = sess / "events.jsonl"
        f.write_text("{}")
        os.utime(f, (2_000_000_000, 2_000_000_000))
        for d in (sess, sess.parent, sess.parent.parent):
            os.utime(d, (1_000_000_000, 1_000_000_000))
        orig_home = Path.home
        Path.home = classmethod(lambda cls: Path(tmp))
        try:
            got = grok.last_used_epoch()
        finally:
            Path.home = orig_home
    check("grok last_used: picks up a file two levels below sessions/", got == 2_000_000_000)


def main():
    print("test_status_shapes:")
    fake = _FakeRun({})
    orig_run = subprocess.run

    def install_canned(canned):
        fake.canned = canned
        subprocess.run = fake

    subprocess.run = fake  # blanket install; real CLI calls would raise via _FakeRun

    try:
        test_claude_ok(install_canned)
        test_claude_no_session_bucket_is_not_fabricated(install_canned)
        test_claude_login_expired(install_canned)
        test_antigravity_ok(install_canned)
        test_antigravity_no_usage(install_canned)
        test_grok_ok(install_canned)
        test_grok_no_usage(install_canned)
        test_grok_no_stored_login_never_starts_grok(install_canned)
        test_grok_login_screen_is_auth_needed(install_canned)
    finally:
        subprocess.run = orig_run

    # These don't need the fake at all (antigravity/grok gate off never
    # calls subprocess; grok tmux-missing short-circuits before any
    # subprocess call; codex reads only from disk state).
    test_antigravity_not_checked()
    test_grok_not_checked()
    test_grok_tmux_missing()
    test_grok_login_screen_regex_matches_the_captured_screen()
    test_grok_probe_cannot_open_a_browser()
    test_grok_has_login_reads_no_secrets()
    test_codex_has_no_dead_ratelimit_machinery()
    test_antigravity_launch_default_is_not_a_permission_bypass()
    test_antigravity_launch_yolo_bypasses_permissions()
    test_antigravity_launch_continue_and_prompt()
    test_claude_launch_default_vs_yolo()
    test_grok_last_used_walks_per_cwd_session_dirs()

    print("test_status_shapes: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
