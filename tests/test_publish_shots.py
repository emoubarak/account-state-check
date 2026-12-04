"""publish-shots: transient GitHub failures are retried, a hard failure is a clean stderr message."""

import subprocess

import pytest

from account_state_check import shots


class Run:
    def __init__(self, code=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = code, out, err


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(shots.time, "sleep", lambda s: None)


def script(monkeypatch, runs):
    calls = []

    def fake(args, **kw):
        calls.append(args)
        return runs.pop(0)

    monkeypatch.setattr(subprocess, "run", fake)
    return calls


@pytest.mark.parametrize("err", [
    "gh: We received a malformed request from your client. (HTTP 400)",
    "gh: Bad credentials (HTTP 401)",
    'Get "https://api.github.com/x": net/http: TLS handshake timeout',
    "gh: Server Error (HTTP 502)",
])
def test_transient_failure_is_retried(monkeypatch, err):
    calls = script(monkeypatch, [Run(1, err=err), Run(1, err=err), Run(0, out='{"sha": "abc"}')])
    assert shots._gh("o/r", "POST", "git/blobs", {"content": "x"}) == {"sha": "abc"}
    assert len(calls) == 3


def test_hard_failure_is_not_retried(monkeypatch):
    calls = script(monkeypatch, [Run(1, err="gh: Not Found (HTTP 404)")])
    with pytest.raises(shots.GhError):
        shots._gh("o/r", "GET", "")
    assert len(calls) == 1


def test_gives_up_after_the_backoff_and_says_why(monkeypatch):
    calls = script(monkeypatch, [Run(1, err="gh: Bad credentials (HTTP 401)")] * 10)
    with pytest.raises(shots.GhError, match="Bad credentials"):
        shots._gh("o/r", "GET", "x")
    assert len(calls) == len(shots._BACKOFF) + 1


def test_publish_failure_is_stderr_only(monkeypatch, tmp_path, capsys):
    img = tmp_path / "a.png"
    img.write_bytes(b"png")

    def boom(*a, **k):
        raise shots.GhError("gh api POST git/blobs failed: gh: Not Found (HTTP 404)")

    monkeypatch.setattr(shots, "pick_branch", lambda repo, branch=None: "b")
    monkeypatch.setattr(shots, "ensure_branch", lambda repo, branch: None)
    monkeypatch.setattr(shots, "upload_all", boom)
    assert shots.publish("9", [f"a={img}"], repo="o/r") == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "publish-shots:" in err and "Not Found" in err and "Traceback" not in err


def test_all_files_go_in_one_commit(monkeypatch, tmp_path):
    files = []
    for n in "abcd":
        p = tmp_path / f"{n}.png"
        p.write_bytes(n.encode())
        files.append((f"{n}.png", p))
    seen = []

    def fake_gh(repo, method, path, payload=None, ok_404=False):
        seen.append((method, path))
        if path == "git/blobs":
            return {"sha": "blob"}
        if path.startswith("git/ref/heads/"):
            return {"object": {"sha": "tip"}}
        if path.startswith("git/commits/"):
            return {"tree": {"sha": "base"}}
        if path == "git/trees":
            assert [e["path"] for e in payload["tree"]] == [f"issues/9/{n}.png" for n in "abcd"]
            return {"sha": "tree"}
        if path == "git/commits":
            assert payload["parents"] == ["tip"]
            return {"sha": "commit"}
        return {}

    monkeypatch.setattr(shots, "_gh", fake_gh)
    urls = shots.upload_all("o/r", "br", "9", files)
    assert set(urls) == {f"{n}.png" for n in "abcd"}
    assert seen.count(("PATCH", "git/refs/heads/br")) == 1
    assert [m for m, p in seen if p == "git/commits"] == ["POST"]
