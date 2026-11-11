"""pytest support. The tests in this directory are plain scripts that the
runner (tests/run_tests.py) drives with its own subprocess stub; under
pytest the same `monkeypatch_run` argument is provided by this fixture so
`python3 -m pytest -q tests` works too. Optional: nothing here is needed
for `python3 tests/run_tests.py`.
"""
import subprocess

import pytest


@pytest.fixture
def monkeypatch_run():
    """Returns install(canned): replace subprocess.run with a stub that
    answers {tuple(argv): stdout} and raises on any other argv, so a bug
    can never shell out to a real AI CLI. Restored after the test."""
    orig = subprocess.run
    state = {"canned": {}}

    def fake(cmd, *args, **kwargs):
        key = tuple(cmd) if isinstance(cmd, list) else cmd
        if key not in state["canned"]:
            raise AssertionError(f"unexpected subprocess.run call, would hit a real CLI: {cmd!r}")

        class _Result:
            stdout = state["canned"][key]
            returncode = 0

        return _Result()

    def install(canned):
        state["canned"] = canned
        subprocess.run = fake

    yield install
    subprocess.run = orig
