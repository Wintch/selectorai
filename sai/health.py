"""Provider health classification: ONLINE / WARNING / OFFLINE, derived from
a status dict's `kind` + `pct_used` (see sai/providers/base.py's contract
docstring for the status shape), plus external service-status probes
(fetch_service_states below) that classify() can factor in via its
service_state param. sai/ui/picker.py and sai/ui/plain.py both call
classify() to decide which section a provider belongs in; sai/cache.py's
fetch_all_statuses/fetch_service_states_cached are the only places that
decide whether to re-query a provider or trust the cache.
"""
import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from sai.i18n import t

ONLINE = "online"
WARNING = "warning"
OFFLINE = "offline"

SERVICE_OPERATIONAL = "operational"
SERVICE_DEGRADED = "degraded"
SERVICE_OUTAGE = "outage"

_SERVICE_TIMEOUT = 3  # seconds — fetch_service_states runs all probes in
# parallel threads specifically so this is the wall-clock budget for the
# *whole* call, not per-provider serial time.
_SERVICE_USER_AGENT = "selectorai"


# Statuspage-style component statuses (Atlassian Statuspage and the
# Statuspage-compatible API incident.io serves) -> our three service states.
# Statuspage's own enum is operational / degraded_performance /
# partial_outage / major_outage / under_maintenance; incident.io's
# compatibility layer was observed live (2026-11-11, status.openai.com)
# using "full_outage" where Statuspage says "major_outage". Only a FULL
# outage of a relevant component maps to OUTAGE (which forces OFFLINE in
# classify()); a partial outage is DEGRADED — some users/regions work.
# Maintenance counts as DEGRADED so the user is warned, never as OFFLINE.
_COMPONENT_STATES = {
    "operational": SERVICE_OPERATIONAL,
    "degraded_performance": SERVICE_DEGRADED,
    "partial_outage": SERVICE_DEGRADED,
    "under_maintenance": SERVICE_DEGRADED,
    "major_outage": SERVICE_OUTAGE,
    "full_outage": SERVICE_OUTAGE,
}
_SEVERITY = {SERVICE_OPERATIONAL: 0, SERVICE_DEGRADED: 1, SERVICE_OUTAGE: 2}


def _parse_components(data, relevant):
    """Worst state across the components of a Statuspage-style
    `/api/v2/components.json` body whose name `relevant(name)` accepts.

    Deliberately NOT the page-wide `status.indicator`: that field reflects
    every product on the page. Verified live 2026-11-11: status.openai.com
    reported indicator "critical" ("Major System Outage") because its
    unrelated "Agent" component was in full_outage, while every Codex
    component was operational — the page-wide value would have marked
    Codex OFFLINE. Components that are group headers, have an unrecognized
    status, or don't match are ignored; no matching component at all ->
    None (unknown, never a guess)."""
    components = data.get("components") if isinstance(data, dict) else None
    if not isinstance(components, list):
        return None
    worst = None
    for comp in components:
        if not isinstance(comp, dict) or comp.get("group") is True:
            continue
        name = comp.get("name")
        if not isinstance(name, str) or not relevant(name.lower()):
            continue
        state = _COMPONENT_STATES.get(comp.get("status"))
        if state is None:
            continue
        if worst is None or _SEVERITY[state] > _SEVERITY[worst]:
            worst = state
    return worst


def _parse_claude_components(data):
    # status.claude.com components (live 2026-11-11): "Claude Code",
    # "Claude API (api.anthropic.com)", "claude.ai", ... Claude Code calls
    # the API, so both matter; claude.ai / Console / Cowork / cloud-platform
    # components don't.
    return _parse_components(data, lambda n: n == "claude code" or n.startswith("claude api"))


def _parse_codex_components(data):
    # status.openai.com components (live 2026-11-11): "Codex Web",
    # "Codex API", "Codex in ChatGPT Desktop", plus the bare "CLI" and
    # "VS Code extension" entries that sit alongside them. Everything else
    # on that page (Agent, Images, Batch, ...) is unrelated to the Codex CLI.
    return _parse_components(data, lambda n: "codex" in n or n == "cli")


def _parse_google_incidents(data):
    """Google Cloud's incidents.json is a flat JSON array covering EVERY
    Google Cloud product and region (live 2026-11-11: Cloud Storage, AlloyDB,
    Cloud Run, VMware Engine, ...) — none of which is Antigravity. So only
    ACTIVE incidents (`end` null or absent) whose `affected_products`
    include a Gemini product (e.g. "Vertex Gemini API", the closest public
    proxy for the models Antigravity serves) are considered, and they
    report DEGRADED at most: a proxy product's outage is a warning, never
    proof Antigravity itself is down. No relevant active incident returns
    None, not "operational" — the feed has no Antigravity component, so
    silence in it says nothing either way."""
    if not isinstance(data, list):
        return None
    for incident in data:
        if not isinstance(incident, dict) or incident.get("end") is not None:
            continue
        products = incident.get("affected_products")
        if not isinstance(products, list):
            continue
        for prod in products:
            title = prod.get("title") if isinstance(prod, dict) else None
            if isinstance(title, str) and "gemini" in title.lower():
                return SERVICE_DEGRADED
    return None


# provider -> (url, parser). Deliberately no "hermes" entry either: it is
# model-agnostic, so there is no single service to probe.
# Deliberately no "grok" entry: status.x.ai
# serves its real status page fine to a browser (200) but 403s a
# non-browser client on anything that looks like its status API (verified
# 2026-08-17: `curl -A Mozilla/5.0 https://status.x.ai/api/v2/status.json`
# -> 403, Cloudflare bot protection; a plain/no-UA request even 404s,
# meaning that path isn't real to begin with) and otherwise only exposes
# an RSS feed of free-text statuses, nothing structured enough to map to
# operational/degraded/outage without guessing. fetch_service_states below
# returns None for any provider missing here, so grok always gets None —
# honestly "unsupported", not a disguised guess.
_SERVICE_URLS = {
    "claude": ("https://status.claude.com/api/v2/components.json", _parse_claude_components),
    "codex": ("https://status.openai.com/api/v2/components.json", _parse_codex_components),
    "antigravity": ("https://status.cloud.google.com/incidents.json", _parse_google_incidents),
}

# Read by sai/cache.py's fetch_service_states_cached to decide which
# providers are even worth a cache slot — grok (and any future provider
# with no entry above) never gets probed, so caching a permanent None for
# it would just be a no-op cache write repeated forever.
SERVICE_PROBED_PROVIDERS = frozenset(_SERVICE_URLS)


def _fetch_one(url, parser):
    """Never raises: any network error, non-200, timeout, or JSON/shape
    parse failure -> None, same "unknown, not unhealthy" contract as
    everything else in this module. This is also why the _parse_*
    functions above are written without broad try/except — this is
    the one place that needs to catch everything, so they don't have to."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _SERVICE_USER_AGENT})
        with urllib.request.urlopen(req, timeout=_SERVICE_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parser(data)
    except Exception:
        return None


def fetch_service_states(provider_names):
    """provider_names: any iterable of provider keys (extras or unknown
    ones are fine, see below). Returns {name: "operational"|"degraded"|
    "outage"|None} for every name in provider_names — never raises, never
    blocks longer than ~_SERVICE_TIMEOUT wall-clock total (each probe runs
    in its own thread, so N providers cost the same ~3s as one, not N×3s).
    A provider with no entry in _SERVICE_URLS (currently "grok" and "hermes") is
    never queried at all and comes back None."""
    names = list(provider_names)
    to_query = [p for p in names if p in _SERVICE_URLS]
    results = {}
    if to_query:
        with ThreadPoolExecutor(max_workers=len(to_query)) as ex:
            fut_to_p = {ex.submit(_fetch_one, *_SERVICE_URLS[p]): p for p in to_query}
            for fut in as_completed(fut_to_p):
                p = fut_to_p[fut]
                try:
                    results[p] = fut.result()
                except Exception:
                    # Defensive only: _fetch_one already catches everything
                    # itself, so fut.result() re-raising would mean a bug
                    # in the executor plumbing, not the probe — still
                    # honors the "never raises" contract either way.
                    results[p] = None
    for p in names:
        results.setdefault(p, None)
    return results


def render_health_line(state, reason_key):
    """The one health line rendered wherever a provider's health is shown
    (Textual detail panel, plain `status` command) — state word alone, or
    state word + reason when classify() gave one. Kept here, next to
    classify() and the reason_key contract, so the two call sites (sai/
    ui/picker.py, sai/cli.py) can't drift out of sync with each other."""
    state_word = t(f"health_state_{state}")
    return state_word if reason_key is None else f"{state_word} — {t(reason_key)}"


def classify(provider_name, status, service_state=None):
    """Classify provider health as ONLINE, WARNING, or OFFLINE.

    provider_name: provider identifier (e.g. "claude", "codex", "antigravity", "grok").
    status: status dict as returned by a provider's status() (see sai/providers/base.py).
    service_state: None | "operational" | "degraded" | "outage" — external service-status
    probe verdict fetched in parallel by sai.cache.fetch_service_states_cached and
    supplied by callers (sai.cli, sai.ui.picker, sai.ui.plain).

    Returns (state, reason_key | None). reason_key is an i18n key (health_reason_*)
    for sai.i18n.t(), never rendered text — callers render it themselves so this
    module stays language-agnostic.
    """
    # "outage" wins outright: a confirmed service-wide outage is a more
    # decisive signal than anything the CLI's own (possibly stale, possibly
    # locally-cached) status() call could say about one account.
    if service_state == "outage":
        return OFFLINE, "health_reason_service"

    kind = status.get("kind")
    pct = status.get("pct_used")

    if kind == "auth-needed":
        state, reason = OFFLINE, "health_reason_auth"
    elif pct is not None and pct >= 100:
        state, reason = OFFLINE, "health_reason_quota"
    elif pct is not None and pct >= 80:
        state, reason = WARNING, "health_reason_low_quota"
    else:
        # kind in ("not-checked", "no-usage-api"), or "ok" with pct still
        # unparseable — unknown is not the same as unhealthy, so both land
        # here as ONLINE with no reason to show.
        state, reason = ONLINE, None

    if service_state == "degraded" and state == ONLINE:
        # "At-least-WARNING": bump a clean ONLINE verdict up, but never
        # downgrade an existing WARNING/OFFLINE verdict, and never clobber
        # its (more specific) reason — a degraded service on top of an
        # already-known problem doesn't need a second reason string.
        state, reason = WARNING, "health_reason_degraded"

    return state, reason
