#!/usr/bin/env python3
"""Plain-python3 test: sai.health's service-status parsers, fed captured/
fake JSON bodies including malformed ones, plus fetch_one/fetch_service_states
exercised through a monkeypatched urllib.request.urlopen (never a real
network call — same "_FakeRun refuses anything unrecognized" shape as
test_status_shapes.py's subprocess stub, just for urlopen instead), plus
classify()'s service_state fold-in end-to-end through render_health_line().
"""
import io
import sys
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from sai import health  # noqa: E402


def check(label, cond):
    status = "ok" if cond else "FAIL"
    print(f"  [{status}] {label}")
    if not cond:
        raise AssertionError(label)


class _FakeUrlopen:
    """Drop-in for urllib.request.urlopen: returns canned bytes for a
    known URL (or raises a canned exception, simulating a timeout/HTTP
    error), and raises loudly on anything else — so a bug that would
    otherwise reach the real network fails the test instead of silently
    making a live call. Mirrors test_status_shapes.py's _FakeRun for
    subprocess.run, same idea applied to urlopen."""

    def __init__(self, canned):
        self.canned = canned  # {url: bytes|str|Exception}
        self.calls = []

    def __call__(self, req, *args, **kwargs):
        url = req.full_url if hasattr(req, "full_url") else req
        self.calls.append(url)
        if url not in self.canned:
            raise AssertionError(f"unexpected urlopen call, would hit real network: {url!r}")
        body = self.canned[url]
        if isinstance(body, Exception):
            raise body
        data = body.encode("utf-8") if isinstance(body, str) else body
        return io.BytesIO(data)


# --- Statuspage-style components.json parsing (claude, codex) --------------


def _comp(name, status="operational", group=False):
    return {"name": name, "status": status, "group": group}


def test_codex_components_ignore_unrelated_full_outage():
    # Shape observed live 2026-11-11 on status.openai.com (incident.io's
    # Statuspage-compatible API): the page-wide indicator was "critical"
    # because the unrelated "Agent" component was in full_outage, while
    # every Codex component was operational. Codex must stay operational.
    data = {"components": [
        _comp("Agent", "full_outage"),
        _comp("Chat Completions", "major_outage"),
        _comp("Codex Web"), _comp("Codex API"), _comp("Codex in ChatGPT Desktop"),
        _comp("CLI"), _comp("VS Code extension"),
    ]}
    check("unrelated full_outage -> codex operational", health._parse_codex_components(data) == health.SERVICE_OPERATIONAL)


def test_codex_components_relevant_states():
    full = {"components": [_comp("Codex API", "full_outage"), _comp("Codex Web")]}
    check("Codex API full_outage -> outage", health._parse_codex_components(full) == health.SERVICE_OUTAGE)
    cli = {"components": [_comp("CLI", "major_outage")]}
    check("CLI major_outage -> outage", health._parse_codex_components(cli) == health.SERVICE_OUTAGE)
    partial = {"components": [_comp("Codex Web", "partial_outage"), _comp("Codex API")]}
    check("partial_outage -> degraded, not outage", health._parse_codex_components(partial) == health.SERVICE_DEGRADED)
    perf = {"components": [_comp("Codex API", "degraded_performance")]}
    check("degraded_performance -> degraded", health._parse_codex_components(perf) == health.SERVICE_DEGRADED)
    maint = {"components": [_comp("Codex API", "under_maintenance")]}
    check("under_maintenance -> degraded", health._parse_codex_components(maint) == health.SERVICE_DEGRADED)


def test_claude_components_only_claude_code_and_api_count():
    data = {"components": [
        _comp("claude.ai", "major_outage"),
        _comp("Claude Console (platform.claude.com)", "major_outage"),
        _comp("Claude Cowork", "partial_outage"),
        _comp("Claude Code"),
        _comp("Claude API (api.anthropic.com)"),
    ]}
    check("other Claude products down -> claude code operational", health._parse_claude_components(data) == health.SERVICE_OPERATIONAL)
    data["components"][3] = _comp("Claude Code", "major_outage")
    check("Claude Code major_outage -> outage", health._parse_claude_components(data) == health.SERVICE_OUTAGE)
    data["components"][3] = _comp("Claude Code")
    data["components"][4] = _comp("Claude API (api.anthropic.com)", "partial_outage")
    check("Claude API partial_outage -> degraded", health._parse_claude_components(data) == health.SERVICE_DEGRADED)


def test_components_worst_state_wins():
    data = {"components": [_comp("Codex Web", "degraded_performance"), _comp("Codex API", "full_outage")]}
    check("worst relevant state wins", health._parse_codex_components(data) == health.SERVICE_OUTAGE)


def test_components_unknown_and_malformed_shapes_are_none():
    check("no matching component -> None", health._parse_codex_components({"components": [_comp("Images")]}) is None)
    check("empty list -> None", health._parse_codex_components({"components": []}) is None)
    check("unrecognized status only -> None", health._parse_codex_components({"components": [_comp("Codex API", "weird")]}) is None)
    check("group header ignored -> None", health._parse_claude_components({"components": [_comp("Claude Code", "major_outage", group=True)]}) is None)
    check("missing 'components' key -> None", health._parse_codex_components({}) is None)
    check("components not a list -> None", health._parse_codex_components({"components": "x"}) is None)
    check("body not a dict -> None", health._parse_codex_components([]) is None)
    check("component without a name -> ignored", health._parse_codex_components({"components": [{"status": "full_outage"}, None, 3]}) is None)


# --- Google Cloud incidents.json parsing (antigravity) ----------------------


def _incident(end=None, status_impact="SERVICE_DISRUPTION", products=("Vertex Gemini API",)):
    return {
        "status_impact": status_impact,
        "end": end,
        "affected_products": [{"title": p, "id": "x"} for p in products],
    }


def test_google_incidents_unrelated_active_incident_is_unknown():
    # Live 2026-11-11: active entries were Cloud Storage / AlloyDB / Cloud
    # Run style incidents, even a SERVICE_OUTAGE — none involve Antigravity.
    data = [
        _incident(products=("Google Cloud Storage",)),
        _incident(status_impact="SERVICE_OUTAGE", products=("AlloyDB for PostgreSQL", "Cloud Run")),
    ]
    check("unrelated GCP incidents (even an outage) -> None, never degraded/outage", health._parse_google_incidents(data) is None)


def test_google_incidents_resolved_or_empty_is_unknown():
    check("resolved Gemini incident -> None", health._parse_google_incidents([_incident(end="2026-07-16T12:25:00+00:00")]) is None)
    check("empty array -> None", health._parse_google_incidents([]) is None)


def test_google_incidents_active_gemini_incident_is_degraded_at_most():
    check("active Gemini incident -> degraded", health._parse_google_incidents([_incident()]) == health.SERVICE_DEGRADED)
    outage = [_incident(status_impact="SERVICE_OUTAGE", products=("Cloud Run", "Vertex Gemini API"))]
    check("active Gemini SERVICE_OUTAGE is capped at degraded", health._parse_google_incidents(outage) == health.SERVICE_DEGRADED)


def test_google_incidents_missing_end_key_counts_as_active():
    data = [{"status_impact": "SERVICE_INFORMATION", "affected_products": [{"title": "Gemini on Agent Platform"}]}]
    check("active Gemini incident with no 'end' key -> degraded", health._parse_google_incidents(data) == health.SERVICE_DEGRADED)


def test_google_incidents_malformed_shapes_are_none():
    check("dict instead of list -> None", health._parse_google_incidents({"not": "a list"}) is None)
    check("entries without affected_products -> None", health._parse_google_incidents([{"end": None}, None, 3]) is None)
    check("affected_products not a list -> None", health._parse_google_incidents([{"end": None, "affected_products": "gemini"}]) is None)


# --- fetch_service_states: grok always None, never touches the network -----


def test_fetch_service_states_grok_always_none_no_url_entry():
    check("grok has no entry in _SERVICE_URLS", "grok" not in health._SERVICE_URLS)
    check("grok not in SERVICE_PROBED_PROVIDERS", "grok" not in health.SERVICE_PROBED_PROVIDERS)


def test_fetch_service_states_happy_path_via_fake_urlopen():
    # Shapes per health.py's parser docstrings (live-curled 2026-11-11):
    # the three probed providers reporting "all clear" through the *actual*
    # fetch_service_states path (urlopen -> json.loads -> parser), not just
    # the pure parser functions tested above.
    canned = {
        "https://status.claude.com/api/v2/components.json": '{"components":[{"name":"Claude Code","status":"operational"}]}',
        "https://status.openai.com/api/v2/components.json": '{"components":[{"name":"Codex API","status":"operational"}]}',
        "https://status.cloud.google.com/incidents.json": "[]",
    }
    fake = _FakeUrlopen(canned)
    orig_urlopen = urllib.request.urlopen
    urllib.request.urlopen = fake
    try:
        result = health.fetch_service_states(["claude", "codex", "antigravity", "grok"])
    finally:
        urllib.request.urlopen = orig_urlopen
    check("claude -> operational via the real fetch path", result["claude"] == health.SERVICE_OPERATIONAL)
    check("codex -> operational via the real fetch path", result["codex"] == health.SERVICE_OPERATIONAL)
    check("antigravity -> None (no Gemini incident; feed has no Antigravity component)", result["antigravity"] is None)
    check("grok -> None, no urlopen call made for it at all", result["grok"] is None)
    check("exactly the 3 probed URLs were called, nothing else", set(fake.calls) == set(canned))


def test_fetch_service_states_malformed_body_is_none_not_raise():
    canned = {
        "https://status.claude.com/api/v2/components.json": "not json at all {{{",
        "https://status.openai.com/api/v2/components.json": '{"unexpected": "shape"}',
        "https://status.cloud.google.com/incidents.json": '{"not": "a list"}',
    }
    fake = _FakeUrlopen(canned)
    orig_urlopen = urllib.request.urlopen
    urllib.request.urlopen = fake
    try:
        result = health.fetch_service_states(["claude", "codex", "antigravity"])
    finally:
        urllib.request.urlopen = orig_urlopen
    check("invalid JSON body -> None, no raise", result["claude"] is None)
    check("valid JSON but wrong shape (statuspage) -> None", result["codex"] is None)
    check("valid JSON but wrong shape (google, dict not list) -> None", result["antigravity"] is None)


def test_fetch_service_states_timeout_or_http_error_is_none():
    canned = {
        "https://status.claude.com/api/v2/components.json": TimeoutError("simulated timeout"),
        "https://status.openai.com/api/v2/components.json": OSError("simulated connection error"),
    }
    fake = _FakeUrlopen(canned)
    orig_urlopen = urllib.request.urlopen
    urllib.request.urlopen = fake
    try:
        result = health.fetch_service_states(["claude", "codex"])
    finally:
        urllib.request.urlopen = orig_urlopen
    check("simulated timeout -> None, no raise", result["claude"] is None)
    check("simulated connection error -> None, no raise", result["codex"] is None)


def test_fetch_service_states_runs_in_parallel_not_serial():
    # Each canned entry sleeps 0.3s before returning — if fetch_service_states
    # queried providers serially this would take ~0.9s (3x0.3s); run in
    # parallel threads (as documented) it should take roughly one sleep's
    # worth, not three.
    class _SlowUrlopen(_FakeUrlopen):
        def __call__(self, req, *args, **kwargs):
            time.sleep(0.3)
            return super().__call__(req, *args, **kwargs)

    canned = {
        "https://status.claude.com/api/v2/components.json": '{"components":[{"name":"Claude Code","status":"operational"}]}',
        "https://status.openai.com/api/v2/components.json": '{"components":[{"name":"Codex API","status":"operational"}]}',
        "https://status.cloud.google.com/incidents.json": "[]",
    }
    fake = _SlowUrlopen(canned)
    orig_urlopen = urllib.request.urlopen
    urllib.request.urlopen = fake
    try:
        start = time.time()
        health.fetch_service_states(["claude", "codex", "antigravity"])
        elapsed = time.time() - start
    finally:
        urllib.request.urlopen = orig_urlopen
    check(f"3 providers x 0.3s each finished in parallel ({elapsed:.2f}s, well under 0.9s serial)", elapsed < 0.7)


def test_fetch_service_states_returns_entry_for_every_requested_name():
    # Even a name with no probe at all (unknown, or "grok") must still get
    # a key in the result dict, per fetch_service_states' documented
    # contract — callers shouldn't need a .get() with a default.
    result = health.fetch_service_states(["grok", "not-a-real-provider"])
    check("'grok' key present", "grok" in result and result["grok"] is None)
    check(
        "unrecognized name still gets a key (None)",
        "not-a-real-provider" in result and result["not-a-real-provider"] is None,
    )


# --- classify() + render_health_line() end-to-end with service_state -------


def _st(kind="ok", pct=None):
    return {"pct_used": pct, "rows": [], "note": None, "kind": kind}


def test_classify_service_outage_end_to_end():
    from sai.i18n import t

    state, reason_key = health.classify("claude", _st(pct=10), service_state=health.SERVICE_OUTAGE)
    check("outage -> OFFLINE", state == health.OFFLINE)
    check("outage -> health_reason_service", reason_key == "health_reason_service")
    line = health.render_health_line(state, reason_key)
    check("render_health_line includes the OFFLINE state word", t("health_state_offline") in line)
    check("render_health_line includes the service-outage reason text", t("health_reason_service") in line)


def test_classify_service_degraded_end_to_end():
    state, reason_key = health.classify("codex", _st(pct=10), service_state=health.SERVICE_DEGRADED)
    check("degraded -> WARNING", state == health.WARNING)
    check("degraded -> health_reason_degraded", reason_key == "health_reason_degraded")


def test_render_health_line_no_reason():
    line = health.render_health_line(health.ONLINE, None)
    check("no reason -> line has no ' — ' glue", " — " not in line)
    check("no reason -> line is just the state word, non-empty", bool(line))


def test_render_health_line_with_reason():
    line = health.render_health_line(health.WARNING, "health_reason_low_quota")
    check("with a reason -> line joins state + reason with ' — '", " — " in line)


def main():
    print("test_health_service:")

    test_codex_components_ignore_unrelated_full_outage()
    test_codex_components_relevant_states()
    test_claude_components_only_claude_code_and_api_count()
    test_components_worst_state_wins()
    test_components_unknown_and_malformed_shapes_are_none()

    test_google_incidents_unrelated_active_incident_is_unknown()
    test_google_incidents_resolved_or_empty_is_unknown()
    test_google_incidents_active_gemini_incident_is_degraded_at_most()
    test_google_incidents_missing_end_key_counts_as_active()
    test_google_incidents_malformed_shapes_are_none()

    test_fetch_service_states_grok_always_none_no_url_entry()
    test_fetch_service_states_happy_path_via_fake_urlopen()
    test_fetch_service_states_malformed_body_is_none_not_raise()
    test_fetch_service_states_timeout_or_http_error_is_none()
    test_fetch_service_states_runs_in_parallel_not_serial()
    test_fetch_service_states_returns_entry_for_every_requested_name()

    test_classify_service_outage_end_to_end()
    test_classify_service_degraded_end_to_end()
    test_render_health_line_no_reason()
    test_render_health_line_with_reason()

    print("test_health_service: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
