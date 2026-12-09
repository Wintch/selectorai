#!/usr/bin/env python3
"""Hermes provider: offline shape tests. subprocess and os.execvp are
stubbed and HERMES_HOME points at a temp dir, so no real `hermes` runs and
the real ~/.hermes is never read."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from sai import providers  # noqa: E402
from sai.providers import hermes  # noqa: E402


def check(label, cond):
    print(f"  [{'ok' if cond else 'FAIL'}] {label}")
    if not cond:
        raise AssertionError(label)


def test_registry_and_contract():
    check("registered last in ORDER", providers.ORDER[-1] == "hermes")
    check("registry maps to module", providers.registry["hermes"] is hermes)
    for sym in ("NAME", "LABEL", "BIN", "INSTALL_CMD", "UPDATE_CMD", "LOGIN_CMD", "LOGIN_STATUS_CMD",
                "status", "last_used_epoch", "launch", "list_models", "check_update"):
        check(f"exposes {sym}", hasattr(hermes, sym))
    check("login is the interactive `hermes model` picker (not deprecated `login`, not provider-less `auth add`)", hermes.LOGIN_CMD == ["hermes", "model"])


def test_status_is_quota_free_and_never_shells_out():
    real = subprocess.run
    subprocess.run = lambda *a, **k: (_ for _ in ()).throw(AssertionError("status() must not subprocess"))
    try:
        s = hermes.status()
    finally:
        subprocess.run = real
    check("no-usage-api, no rows, no pct", s["kind"] == "no-usage-api" and s["rows"] == [] and s["pct_used"] is None)
    check("has a note", bool(s["note"]))


def test_last_used():
    old = os.environ.get("HERMES_HOME")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["HERMES_HOME"] = tmp
        try:
            check("empty home -> 0", hermes.last_used_epoch() == 0)
            (Path(tmp) / "sessions").mkdir()
            f = Path(tmp) / "sessions" / "a.json"
            f.write_text("{}")
            os.utime(f, (1000, 1000))
            db = Path(tmp) / "state.db"
            db.write_text("")
            now = int(time.time())
            os.utime(db, (now, now))
            check("newest of state.db and sessions wins", hermes.last_used_epoch() == now)
        finally:
            if old is None:
                os.environ.pop("HERMES_HOME", None)
            else:
                os.environ["HERMES_HOME"] = old


def test_check_update():
    class R:
        def __init__(self, out):
            self.stdout = out
    VER = "Hermes Agent v1.0.0 (2026.9.24) · stable · local 2e0157dd9307\nInstall directory: /x\n"
    real = subprocess.run
    try:
        def fake(argv, **k):
            if argv == ["hermes", "--version"]:
                return R(VER)
            return R("→ Update channel: stable\n✓ Up to date with the latest release (stable v1.0.0).\n")
        subprocess.run = fake
        check("up to date", hermes.check_update() == {"installed": "1.0.0", "latest": "1.0.0", "update_available": False})
        subprocess.run = lambda argv, **k: R(VER) if "--version" in argv else R("something new we never saw")
        check("unknown --check wording -> latest unknown",
              hermes.check_update() == {"installed": "1.0.0", "latest": None, "update_available": None})
        subprocess.run = lambda argv, **k: R("garbage")
        check("unparseable version -> None", hermes.check_update() is None)

        def boom(*a, **k):
            raise FileNotFoundError
        subprocess.run = boom
        check("missing binary -> None", hermes.check_update() is None)
    finally:
        subprocess.run = real


def test_launch_argv():
    got = {}
    real_exec = os.execvp
    from sai import session
    real_wrap = session.wrap_launch
    os.execvp = lambda f, a: got.update(argv=list(a))
    session.wrap_launch = lambda name, argv: argv
    try:
        hermes.launch(False, None, False)
        check("plain launch is bare hermes", got["argv"] == ["hermes"])
        hermes.launch(True, None, True)
        check("yolo + continue", got["argv"] == ["hermes", "--yolo", "--continue"])
        hermes.launch(False, "hola", False)
        check("prompt goes through `chat -q`", got["argv"] == ["hermes", "chat", "-q", "hola"])
        hermes.launch(True, "hola", True)
        check("flags sit after `chat`, before -q",
              got["argv"] == ["hermes", "chat", "--yolo", "--continue", "-q", "hola"])
    finally:
        os.execvp = real_exec
        session.wrap_launch = real_wrap


if __name__ == "__main__":
    test_registry_and_contract()
    test_status_is_quota_free_and_never_shells_out()
    test_last_used()
    test_check_update()
    test_launch_argv()
    print("hermes: all ok")
