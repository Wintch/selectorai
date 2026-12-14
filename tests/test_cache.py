#!/usr/bin/env python3
"""Plain-python3 test: sai.cache.fetch_all_statuses's cache-freshness
decision — TTL, the gated-provider (Antigravity/Grok) toggle-mismatch
check, and the language-mismatch check (see docs/BEHAVIOR.md's "Fixed bug:
switching --lang mid-cache showed mixed-language reset text").

Points sai.cache.CACHE_FILE at a tempdir (never touches ~/.selectorai,
same convention as tests/test_models.py) and monkeypatches
sai.cache.providers.status to a counting fake — this test is entirely
about whether fetch_all_statuses decides to call that function again, not
about what any real provider's status() returns.
"""
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import sai.cache as cache_mod  # noqa: E402
from sai import i18n  # noqa: E402
from sai.providers import antigravity  # noqa: E402


def check(label, cond):
    status = "ok" if cond else "FAIL"
    print(f"  [{status}] {label}")
    if not cond:
        raise AssertionError(label)


def _fake_status_counter():
    calls = {"n": 0}

    def fake(p):
        calls["n"] += 1
        return {"pct_used": 10, "rows": [("x", 10, "resets soon")], "note": None, "kind": "ok"}

    return calls, fake


def _with_tmp_cache(fn):
    orig_cache_file = cache_mod.CACHE_FILE
    orig_status = cache_mod.providers.status
    orig_lang = i18n.get_lang()
    with tempfile.TemporaryDirectory() as tmp:
        cache_mod.CACHE_FILE = Path(tmp) / "cache.json"
        try:
            fn()
        finally:
            cache_mod.CACHE_FILE = orig_cache_file
            cache_mod.providers.status = orig_status
            i18n.set_lang(orig_lang)


def test_same_lang_within_ttl_reuses_cache_no_requery():
    def run():
        i18n.set_lang("en")
        calls, fake = _fake_status_counter()
        cache_mod.providers.status = fake

        cache_mod.fetch_all_statuses(["claude"], show_progress=False)
        check("first call: queried once", calls["n"] == 1)

        cache_mod.fetch_all_statuses(["claude"], show_progress=False)
        check("second call, same lang, within TTL: not requeried", calls["n"] == 1)

    _with_tmp_cache(run)


def test_lang_switch_within_ttl_forces_requery():
    def run():
        i18n.set_lang("en")
        calls, fake = _fake_status_counter()
        cache_mod.providers.status = fake

        cache_mod.fetch_all_statuses(["claude"], show_progress=False)
        check("first call (en): queried once", calls["n"] == 1)

        i18n.set_lang("ru")
        statuses = cache_mod.fetch_all_statuses(["claude"], show_progress=False)
        check("second call (ru), same TTL window: requeried despite fresh timestamp", calls["n"] == 2)
        check("result still returned", statuses["claude"]["kind"] == "ok")

        i18n.set_lang("ru")
        cache_mod.fetch_all_statuses(["claude"], show_progress=False)
        check("third call, lang unchanged from second (ru): not requeried again", calls["n"] == 2)

    _with_tmp_cache(run)


def test_legacy_entry_missing_lang_field_forces_requery():
    """A cache entry written before this field existed (entry.get("lang")
    is None) must self-heal by refetching once, not compare None == None
    and wrongly count as a match."""
    def run():
        i18n.set_lang("en")
        cache = {"statuses": {"claude": {
            "timestamp": int(__import__("time").time()),
            "status": {"pct_used": 5, "rows": [], "note": None, "kind": "ok"},
            # no "lang" key at all
        }}}
        cache_mod.save_cache(cache)

        calls, fake = _fake_status_counter()
        cache_mod.providers.status = fake
        cache_mod.fetch_all_statuses(["claude"], show_progress=False)
        check("legacy entry with no lang field: requeried, not silently reused", calls["n"] == 1)

    _with_tmp_cache(run)


def test_gated_provider_toggle_mismatch_still_forces_requery():
    """Regression guard: the language check must not short-circuit past
    the existing gated-provider (antigravity/grok) toggle check — both
    conditions have to independently gate reuse."""
    def run():
        i18n.set_lang("en")
        cache = {"statuses": {"antigravity": {
            "timestamp": int(__import__("time").time()),
            "status": {"pct_used": None, "rows": [], "note": None, "kind": "not-checked"},
            "lang": "en",
        }}}
        cache_mod.save_cache(cache)

        calls, fake = _fake_status_counter()
        cache_mod.providers.status = fake
        antigravity.set_check_enabled(True)
        try:
            cache_mod.fetch_all_statuses(["antigravity"], show_progress=False)
        finally:
            antigravity.set_check_enabled(False)
        check("same lang, but gate flipped on over a not-checked entry: still requeried", calls["n"] == 1)

    _with_tmp_cache(run)


def test_state_change_invalidates_status_and_own_writes_do_not_loop():
    # Regression 2026-12-09: Grok's "session expired" result stayed on
    # screen for 30 min after the user logged in again, next to an
    # "update available" for a binary that had already auto-updated.
    def run():
        i18n.set_lang("en")
        calls, fake = _fake_status_counter()
        cache_mod.providers.status = fake
        state = {"v": [100, 200]}
        orig_snap = cache_mod._state_snapshot
        cache_mod._state_snapshot = lambda p: list(state["v"])
        try:
            cache_mod.fetch_all_statuses(["claude"], show_progress=False)
            check("first call queries once", calls["n"] == 1)
            cache_mod.fetch_all_statuses(["claude"], show_progress=False)
            check("unchanged state within TTL: no requery (a probe that touches its own "
                  "auth file must not retrigger itself)", calls["n"] == 1)
            state["v"] = [100, 999]  # e.g. auth.json rewritten by a re-login
            cache_mod.fetch_all_statuses(["claude"], show_progress=False)
            check("changed state within TTL: requeried", calls["n"] == 2)
            cache_mod.fetch_all_statuses(["claude"], show_progress=False)
            check("snapshot re-stored after the requery: stable again", calls["n"] == 2)
        finally:
            cache_mod._state_snapshot = orig_snap

    _with_tmp_cache(run)


def test_entry_without_snapshot_is_not_requeried_for_status():
    # An entry written before snapshots existed must not trigger a live
    # probe just to add one (for a gated provider that is a real session).
    def run():
        i18n.set_lang("en")
        calls, fake = _fake_status_counter()
        cache_mod.providers.status = fake
        cache_mod.save_cache({"statuses": {"claude": {
            "timestamp": int(cache_mod.time.time()), "lang": "en",
            "status": {"pct_used": 1, "rows": [], "note": None, "kind": "ok"}}}})
        cache_mod.fetch_all_statuses(["claude"], show_progress=False)
        check("legacy status entry (no snapshot) reused", calls["n"] == 0)

    _with_tmp_cache(run)


def test_update_info_refetches_when_binary_changed_or_snapshot_missing():
    def run():
        n = {"c": 0}
        orig_cu = cache_mod.providers.check_update
        orig_snap = cache_mod._state_snapshot

        def fake_cu(p):
            n["c"] += 1
            return {"installed": "1", "latest": "1", "update_available": False}

        state = {"v": [1]}
        cache_mod.providers.check_update = fake_cu
        cache_mod._state_snapshot = lambda p: list(state["v"])
        try:
            now = int(cache_mod.time.time())
            cache_mod.save_cache({"update_info": {"grok": {
                "timestamp": now, "info": {"installed": "1.0.62", "latest": "1.0.106", "update_available": True}}}})
            r = cache_mod.fetch_update_info_cached(["grok"])
            check("legacy update entry (no snapshot) is refetched", n["c"] == 1 and r["grok"]["update_available"] is False)
            cache_mod.fetch_update_info_cached(["grok"])
            check("same binary: cached", n["c"] == 1)
            state["v"] = [2]  # the CLI updated itself
            cache_mod.fetch_update_info_cached(["grok"])
            check("binary changed: refetched", n["c"] == 2)
        finally:
            cache_mod.providers.check_update = orig_cu
            cache_mod._state_snapshot = orig_snap

    _with_tmp_cache(run)


def test_state_snapshot_follows_symlink_and_state_files():
    import os
    from sai.providers import grok
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        real = tmp / "bin-real"
        real.write_text("x")
        os.utime(real, (1000, 1000))
        link = tmp / "grok"
        link.symlink_to(real)
        auth = tmp / "auth.json"
        auth.write_text("{}")
        os.utime(auth, (2000, 2000))
        orig_which, orig_sf = cache_mod.shutil.which, getattr(grok, "state_files")
        cache_mod.shutil.which = lambda b: str(link)
        grok.state_files = lambda: [auth]
        try:
            check("snapshot = [resolved binary mtime, state file mtime]", cache_mod._state_snapshot("grok") == [1000, 2000])
            os.utime(real, (3000, 3000))
            check("binary replaced behind the symlink changes the snapshot", cache_mod._state_snapshot("grok") == [3000, 2000])
        finally:
            cache_mod.shutil.which, grok.state_files = orig_which, orig_sf
    check("grok lists its auth.json", grok.state_files()[0].name == "auth.json")


def main():
    print("test_cache:")
    test_same_lang_within_ttl_reuses_cache_no_requery()
    test_lang_switch_within_ttl_forces_requery()
    test_legacy_entry_missing_lang_field_forces_requery()
    test_gated_provider_toggle_mismatch_still_forces_requery()
    test_state_change_invalidates_status_and_own_writes_do_not_loop()
    test_entry_without_snapshot_is_not_requeried_for_status()
    test_update_info_refetches_when_binary_changed_or_snapshot_missing()
    test_state_snapshot_follows_symlink_and_state_files()
    print("test_cache: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
