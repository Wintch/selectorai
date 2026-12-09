"""Terminal progress bar & status cache (per-provider TTLs), plus
fetch_all_statuses — the one place that decides whether a cached status is
still good enough or needs a live re-probe.
"""
import json
import os
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from sai import health, providers
from sai.i18n import get_lang, t
from sai.paths import CACHE_FILE
from sai.providers import antigravity, grok

DEFAULT_CACHE_TTL = 60  # seconds


class TerminalProgress:
    """Thread-safe terminal progress bar with animated spinner.
    Automatically erases itself upon finish when output is a tty,
    providing clean feedback without leaving terminal clutter."""

    def __init__(self, total, title="", enabled=True):
        self.total = max(1, total)
        self.current = 0
        self.enabled = enabled and sys.stdout.isatty()
        self.spinner_frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        self.frame_idx = 0
        self.current_action = title
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._thread = None
        if self.enabled:
            self._thread = threading.Thread(target=self._animate, daemon=True)
            self._thread.start()

    def _animate(self):
        while not self._stop_event.is_set():
            with self._lock:
                self._render()
            time.sleep(0.08)

    def update(self, advance=1, text=None):
        with self._lock:
            self.current = min(self.total, self.current + advance)
            if text is not None:
                self.current_action = text
            self._render()

    def set_text(self, text):
        with self._lock:
            self.current_action = text
            self._render()

    def _render(self):
        if not self.enabled:
            return
        pct = int(self.current / self.total * 100)
        bar_len = 20
        filled = int(bar_len * self.current / self.total)
        bar = "█" * filled + "░" * (bar_len - filled)
        spinner = self.spinner_frames[self.frame_idx % len(self.spinner_frames)]
        self.frame_idx += 1
        msg = f"\r\033[K{spinner} [{bar}] {pct:3d}%  {self.current_action}"
        sys.stdout.write(msg)
        sys.stdout.flush()

    def finish(self, clear=True):
        if not self.enabled:
            return
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.2)
        if clear:
            sys.stdout.write("\r\033[K")
        else:
            sys.stdout.write("\n")
        sys.stdout.flush()


def load_cache():
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_cache(cache):
    try:
        CACHE_FILE.write_text(json.dumps(cache, indent=2), encoding="utf-8")
    except Exception:
        pass


# cache.json holds multiple independent top-level sections ("statuses",
# "service", "update_info", "models", ...) written by different functions that
# sai.cli._fetch_provider_data runs concurrently in threads.
# Each function's own load_cache() call earlier (used only to decide what's
# still fresh) can be stale by the time it's ready to write: if it just did
# save_cache(cache) with that stale in-memory dict, it would silently wipe
# out whatever section the other thread wrote in the meantime — same file,
# last writer wins, whole-file overwrite. merge_save_section closes that window:
# the lock serializes the concurrent writes, and reloading the file
# *inside* the lock (not reusing the caller's earlier snapshot) means each
# writer only ever replaces its own section, never the other's.
_CACHE_WRITE_LOCK = threading.Lock()


def merge_save_section(section, data):
    """Thread-safe section update for cache.json."""
    with _CACHE_WRITE_LOCK:
        cache = load_cache()
        cache[section] = data
        save_cache(cache)


# Antigravity and Grok both get a much longer cache window than everything
# else — not for freshness (a weekly quota doesn't need per-minute
# updates), but as a backoff, for two different reasons:
#   - Antigravity: its own session handling has been unreliable
#     upstream, so a live check can trigger a
#     fresh Google OAuth popup even right after a prior success.
#   - Grok: its live check (sai.providers.grok._live_usage_limit) opens a
#     real interactive session in a throwaway tmux window just to read one
#     screen — several seconds every time, more on a cold start.
# With the default 60s TTL, every picker launch more than a minute apart
# would re-attempt either risky/slow call — this stretches that to once
# per half hour at most (still forced sooner if the relevant toggle itself
# just changed — see the was_skipped check in fetch_all_statuses, which
# bypasses this TTL entirely for that specific case).
_CACHE_TTL_OVERRIDES = {"antigravity": 1800, "grok": 1800}

# Providers whose status() is gated behind a persisted opt-in toggle (see
# sai.cli.cmd_check_antigravity/cmd_check_grok) — mapped to the module
# that owns get_check_enabled() for that provider, so fetch_all_statuses
# below can detect "the toggle flipped since this cache entry was
# written" generically instead of hardcoding one provider's name.
_CHECK_GATED_PROVIDERS = {"antigravity": antigravity, "grok": grok}


def _cache_ttl(p):
    return _CACHE_TTL_OVERRIDES.get(p, DEFAULT_CACHE_TTL)


def _state_snapshot(p):
    """mtimes (ints, 0 = missing) of what a cached result for provider p
    depends on: its binary (after resolving symlinks, so an auto-update
    shows) plus any files the provider lists in state_files() (Grok's
    auth.json). A cached entry stores this snapshot taken AFTER its query,
    and is thrown away when the snapshot later differs. That is what stops
    a 30-minute-old "session expired" or "update available" from outliving
    a re-login or an update. Taking it after the query matters: a probe
    that itself rewrites auth.json must not invalidate its own result, or
    every `status` would launch a real session again."""
    mod = providers.registry.get(p)
    if mod is None:
        return []
    paths = []
    try:
        b = shutil.which(mod.BIN)
        if b:
            paths.append(os.path.realpath(b))
        paths += [str(f) for f in getattr(mod, "state_files", lambda: [])()]
    except Exception:
        return []
    snap = []
    for path in paths:
        try:
            snap.append(int(os.stat(path).st_mtime))
        except OSError:
            snap.append(0)
    return snap


def fetch_all_statuses(provider_list, force_refresh=False, show_progress=True):
    now = time.time()
    cache = load_cache() if not force_refresh else {}
    cached_map = cache.get("statuses", {})

    statuses = {}
    to_query = []

    lang = get_lang()
    for p in provider_list:
        if not force_refresh and p in cached_map:
            entry = cached_map[p]
            ts = entry.get("timestamp", 0)
            st = entry.get("status")
            # entry.get("lang") is None for any entry written before this
            # field existed — never equal to a real lang code, so those
            # entries count as a mismatch and get refetched once, same
            # self-healing shape as the `kind`-missing case in the gated-
            # provider check below, not a migration that needs writing.
            lang_matches = entry.get("lang") == lang
            # Entries from before this field have no snapshot: left alone
            # (re-probing a gated provider just to add one could itself
            # start a live session). Only a snapshot that exists and
            # differs from now invalidates.
            state_same = entry.get("state") is None or entry.get("state") == _state_snapshot(p)
            if now - ts < _cache_ttl(p) and st is not None and lang_matches and state_same:
                if p in _CHECK_GATED_PROVIDERS:
                    # Compare the structured `kind` field, not the
                    # rendered `note` string (which is localized and
                    # would never match once LANG != the language the
                    # cache entry was written under). Entries from before
                    # `kind` existed have no such key, so .get() returns
                    # None here — never equal to "not-checked", so those
                    # entries count as "not skipped" and fall through to
                    # whatever the toggle comparison below decides, which
                    # self-heals old caches into the new shape on next
                    # write instead of needing a migration.
                    was_skipped = st.get("kind") == "not-checked"
                    check_enabled = _CHECK_GATED_PROVIDERS[p].get_check_enabled()
                    if (check_enabled and was_skipped) or (not check_enabled and not was_skipped):
                        to_query.append(p)
                        continue
                statuses[p] = st
                continue
        to_query.append(p)

    if not to_query:
        return statuses

    progress = None
    if show_progress and sys.stdout.isatty():
        initial_title = t("progress_connecting")
        progress = TerminalProgress(len(to_query), title=initial_title)

    # Built from cached_map (this function's own earlier read), then only
    # ever handed to merge_save_section — never to save_cache(cache) directly,
    # since `cache` itself may be stale by the time we're done querying
    # (see merge_save_section's comment above).
    section = dict(cached_map)
    with ThreadPoolExecutor(max_workers=len(to_query)) as ex:
        fut_to_p = {ex.submit(providers.status, p): p for p in to_query}
        for fut in as_completed(fut_to_p):
            p = fut_to_p[fut]
            try:
                st = fut.result()
            except Exception as e:
                st = {"pct_used": None, "rows": [], "note": str(e), "kind": "no-usage-api"}
            statuses[p] = st
            # "lang" records which language's t() calls are baked into
            # st's rendered text (reset countdowns via
            # sai.timeutil._format_countdown, gated-provider notes) — read
            # back above to invalidate a cache entry written under a
            # different language instead of showing stale mixed-language
            # text after a `lang`/`--lang` switch.
            section[p] = {"timestamp": int(now), "status": st, "lang": lang, "state": _state_snapshot(p)}
            if progress:
                progress.update(1, text=t("progress_checking", provider=providers.label(p)))

    if progress:
        progress.finish(clear=True)

    merge_save_section("statuses", section)
    return statuses


# Service-status probes (sai.health.fetch_service_states) are a different
# cadence than quota statuses: a status.io/incident.io outage doesn't flap
# minute to minute, and hitting three external status pages on every menu
# open for no reason is just needless network traffic and startup latency.
# 300s isn't in _CACHE_TTL_OVERRIDES above because that dict is keyed by
# provider name under the "statuses" cache key — this is a wholly separate
# "service" key with its own single TTL for every probed provider, not a
# per-provider override of the quota-status cache.
SERVICE_CACHE_TTL = 300


def fetch_service_states_cached(provider_list, force_refresh=False):
    """Same cache-then-probe shape as fetch_all_statuses above, applied to
    sai.health.fetch_service_states instead of providers.status. Returns
    {p: state} for every p in provider_list — providers with no real probe
    (see health.SERVICE_PROBED_PROVIDERS; currently just "grok") short-
    circuit straight to None without a cache read/write, since there's
    nothing to cache."""
    now = time.time()
    cache = load_cache() if not force_refresh else {}
    cached_map = cache.get("service", {})

    states = {}
    to_query = []
    for p in provider_list:
        if p not in health.SERVICE_PROBED_PROVIDERS:
            states[p] = None
            continue
        if not force_refresh and p in cached_map:
            entry = cached_map[p]
            ts = entry.get("timestamp", 0)
            if now - ts < SERVICE_CACHE_TTL:
                states[p] = entry.get("state")
                continue
        to_query.append(p)

    if not to_query:
        return states

    fresh = health.fetch_service_states(to_query)
    section = dict(cached_map)
    for p, state in fresh.items():
        states[p] = state
        section[p] = {"timestamp": int(now), "state": state}
    merge_save_section("service", section)
    return states


# Version/update checks change far less often than quota or service status
# — a few hours of staleness costs nothing — so this gets its own long TTL
# rather than reusing DEFAULT_CACHE_TTL/SERVICE_CACHE_TTL above. Unlike
# Antigravity/Grok's quota-check overrides (a backoff against a risky/slow
# call), there's nothing to gate here: each provider's own check_update()
# already decides whether it's safe to call at all (Antigravity's returns
# None unconditionally — see sai/providers/antigravity.py), so this cache
# just holds whatever comes back, real result or None, at the same TTL.
UPDATE_CACHE_TTL = 6 * 3600


def fetch_update_info_cached(provider_list, force_refresh=False):
    """Same cache-then-probe shape as fetch_service_states_cached above,
    applied to providers.check_update instead of health.fetch_service_states.
    Returns {p: check_update() result | None} for every p in
    provider_list."""
    now = time.time()
    cache = load_cache() if not force_refresh else {}
    cached_map = cache.get("update_info", {})

    info = {}
    to_query = []
    for p in provider_list:
        if not force_refresh and p in cached_map:
            entry = cached_map[p]
            # Unlike statuses, a missing snapshot also refetches here:
            # check_update() is a pure read by contract, and an entry from
            # before snapshots existed may describe a binary that has since
            # updated (Grok auto-updates itself).
            if now - entry.get("timestamp", 0) < UPDATE_CACHE_TTL and entry.get("state") == _state_snapshot(p):
                info[p] = entry.get("info")
                continue
        to_query.append(p)

    if not to_query:
        return info

    section = dict(cached_map)
    with ThreadPoolExecutor(max_workers=len(to_query)) as ex:
        fut_to_p = {ex.submit(providers.check_update, p): p for p in to_query}
        for fut in as_completed(fut_to_p):
            p = fut_to_p[fut]
            try:
                result = fut.result()
            except Exception:
                result = None
            info[p] = result
            section[p] = {"timestamp": int(now), "info": result, "state": _state_snapshot(p)}

    merge_save_section("update_info", section)
    return info
