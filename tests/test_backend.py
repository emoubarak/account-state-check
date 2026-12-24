"""The decision backend: who picks the actions, and what an answer outside the page does."""
import subprocess
import os
import json
import sys

from pathlib import Path

import pytest

from account_state_check import backend, settings

PAGE = {"url": "http://x/", "title": "t", "text": "hello", "actions": [
    {"id": "a1", "kind": "click", "node": 7, "label": "Publish"}]}


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setenv("ACCOUNT_STATE_CHECK_HOME", str(tmp_path))
    for name in ("TYPESAFE_API_KEY", "TEXT_MODEL_API_KEY", "ACCOUNT_STATE_CHECK_CONFIG"):
        monkeypatch.delenv(name, raising=False)


def engine_saying(answer):
    return {"type": "command", "command": [sys.executable, "-c", f"print({json.dumps(json.dumps(answer))})"]}


def test_the_key_alone_still_means_typesafe_and_nothing_is_refused(monkeypatch):
    assert settings.problem(settings.effective())
    monkeypatch.setenv("TYPESAFE_API_KEY", "k")
    assert settings.decision_type(settings.effective()) == "typesafe" and not settings.problem(settings.effective())


def test_a_project_engine_wins_and_is_used_without_any_key():
    current = settings.effective({"engine": engine_saying({})})
    assert settings.decision_type(current) == "engine" and not settings.problem(current)


def test_an_offered_action_is_chosen():
    pytest.importorskip("jev_ultrafast")
    decision = backend.engine_choose(engine_saying({"operation": "CLICK", "target": "1"}))(PAGE, "publish", [])
    assert decision["choice"] == "a1" and decision["probabilities"] == {"a1": None}


@pytest.mark.parametrize("answer", [{"operation": "CLICK", "target": "9"}, {"operation": "DELETE"}, "no"])
def test_anything_else_executes_nothing(answer):
    pytest.importorskip("jev_ultrafast")
    with pytest.raises(ValueError, match="no action executed"):
        backend.engine_choose(engine_saying(answer))(PAGE, "publish", [])


def test_jev_is_restored_after_the_run():
    agent = pytest.importorskip("jev_ultrafast.agent")
    before = agent.choose
    with backend.installed({"engine": engine_saying({})}):
        assert agent.choose is not before
    assert agent.choose is before


def test_doctor_json_stays_json_when_the_hooks_are_missing(tmp_path):
    (tmp_path / "account-state-check.toml").write_text(
        '[target]\nbase = "http://127.0.0.1:9"\nallowed_hosts = ["127.0.0.1"]\n[login]\npath = "/login"\n[personas.new]\n')
    run = subprocess.run([sys.executable, "-m", "account_state_check.cli", "doctor", "--json", "--login", "new"],
                         capture_output=True, text=True, cwd=tmp_path,
                         env={**os.environ, "HOME": str(tmp_path), "PYTHONPATH": str(Path(__file__).parents[1])})
    rows = json.loads(run.stdout)
    assert [r["status"] for r in rows if r["name"] == "hooks"] == ["failure"]
