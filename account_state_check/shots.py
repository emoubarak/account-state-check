"""Screenshots for a ticket: take them on the agent's tab, publish them where issues show them.

    account-state-check ask … --shot after.png --shot-selector "[role=dialog]"
    account-state-check publish-shots 42 before=before.png after=after.png
    → prints a "Before | After" markdown table to paste into issue #42

Published to an orphan branch (default `account-state-check-assets`, `issues/<n>/`) through the GitHub
API (`gh api`), never through your working tree. Orphan, so it carries none of your code
history; if your CI only runs on your main branches, pushing there starts nothing. In a
private repo the images render for signed-in members only, which is the point.
"""

import base64
import json
import subprocess
import sys
import time
from pathlib import Path


def save_shot(cdp_session, path, selector=""):
    """A PNG of what the account sees now, cropped to `selector` (plus a margin) if given.

    jev opens its tab in the BACKGROUND, and a background tab composites no frames: a capture
    there waits forever. It is brought to the front first (our own Chrome, not yours), and
    given 30 s instead of browser-harness's 5 s default, which a software rasteriser misses.
    """
    from browser_harness.helpers import cdp

    params = {"format": "png"}
    if selector:
        rect = cdp(
            "Runtime.evaluate", session_id=cdp_session, returnByValue=True,
            expression=(
                "(() => { const e = document.querySelector(" + json.dumps(selector) + ");"
                " if (!e) return null; e.scrollIntoView({block: 'center'});"
                " const r = e.getBoundingClientRect();"
                " return {x: r.x + scrollX, y: r.y + scrollY, w: r.width, h: r.height}; })()"
            ),
        ).get("result", {}).get("value")
        if rect and rect["w"] and rect["h"]:
            pad = 16
            params["clip"] = {
                "x": max(0, rect["x"] - pad), "y": max(0, rect["y"] - pad),
                "width": rect["w"] + 2 * pad, "height": rect["h"] + 2 * pad, "scale": 1,
            }
        else:
            print(f"  (shot: {selector!r} is not on the page: full page instead)")
    cdp("Page.bringToFront", session_id=cdp_session)
    time.sleep(0.4)
    data = cdp("Page.captureScreenshot", session_id=cdp_session, _response_timeout=30, **params)["data"]
    out = Path(path).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(base64.b64decode(data))
    cropped = f", cropped to {selector}" if "clip" in params else ""
    print(f"shot    : {out} ({out.stat().st_size // 1024} KB{cropped})")


# ───────────────────────────────────────────────────────────── publishing ──

class GhError(RuntimeError):
    """A GitHub API call failed for good (after the retries a transient failure deserves)."""


# What a flaky link or a busy GitHub throws mid-run (measured 04/12/2026 while publishing four
# images: "TLS handshake timeout", HTTP 400 "malformed request", HTTP 401 "Bad credentials" on
# requests that succeeded a second later with the same token and body).
_TRANSIENT = ("timeout", "timed out", "connection reset", "connection refused", "eof", "temporary failure",
              "no such host", "tls", "malformed request", "bad credentials", "secondary rate limit",
              "abuse detection", "http 429", "http 500", "http 502", "http 503", "http 504", "http 408")
_BACKOFF = (1, 2, 4, 8)


def _gh(repo, method, path, payload=None, ok_404=False):
    """One `gh api` call, retried on transient failures. ok_404: a missing ref/file returns None
    instead of raising."""
    args = ["gh", "api", "-X", method, f"repos/{repo}/{path}".rstrip("/")]
    if payload is not None:
        args += ["--input", "-"]
    body = json.dumps(payload) if payload is not None else None
    for attempt in range(len(_BACKOFF) + 1):
        try:
            run = subprocess.run(args, input=body, capture_output=True, text=True, timeout=120)
            out, code = run.stdout, run.returncode
            err = run.stderr
        except subprocess.TimeoutExpired:
            out, code, err = "", 1, "gh api timed out after 120 s"
        except FileNotFoundError:
            raise GhError("the `gh` CLI is not installed or not on PATH") from None
        if code == 0:
            return json.loads(out) if out.strip() else {}
        text = (err + out).strip()
        low = text.lower()
        if ok_404 and "http 404" in low:
            return None
        if attempt < len(_BACKOFF) and any(t in low for t in _TRANSIENT):
            time.sleep(_BACKOFF[attempt])
            continue
        raise GhError(f"gh api {method} {path or repo} failed: {text[:400]}")


def _ref(repo, branch):
    """The branch's ref, or None if it does not exist (a repo with no commit yet answers 409)."""
    try:
        return _gh(repo, "GET", f"git/ref/heads/{branch}", ok_404=True)
    except GhError as exc:
        if "repository is empty" in str(exc).lower():
            return None
        raise


def current_repo():
    run = subprocess.run(["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"],
                         capture_output=True, text=True)
    if run.returncode != 0 or not run.stdout.strip():
        raise SystemExit("could not tell which GitHub repo this is: pass --repo owner/name (and check `gh auth status`)")
    return run.stdout.strip()


def ensure_branch(repo, branch):
    """Create the orphan branch once: a README, a root commit with no parent, a ref."""
    if _ref(repo, branch):
        return
    _gh(repo, "GET", "")   # a repo that does not exist (or that this token cannot see) stops here, plainly
    readme = (f"# {branch}\n\nScreenshots referenced from issues (before / after a fix), one folder "
              "per issue: `issues/<number>/`. Written by account-state-check. Orphan branch: no code, no CI.\n")
    message = f"chore: {branch} (screenshots for issues)"
    try:
        _gh(repo, "GET", "git/matching-refs/heads/")
        empty = False
    except GhError as exc:
        if "repository is empty" not in str(exc).lower():
            raise
        empty = True
    if empty:
        # A repo with no commit at all refuses the git data API (409): the contents API creates
        # its first commit, and this branch with it.
        _gh(repo, "PUT", "contents/README.md", {"message": message, "branch": branch,
            "content": base64.b64encode(readme.encode()).decode()})
        print(f"created orphan branch {branch} in {repo} (first commit of an empty repo)", file=sys.stderr)
        return
    blob = _gh(repo, "POST", "git/blobs", {"content": readme, "encoding": "utf-8"})["sha"]
    tree = _gh(repo, "POST", "git/trees", {"tree": [
        {"path": "README.md", "mode": "100644", "type": "blob", "sha": blob}]})["sha"]
    commit = _gh(repo, "POST", "git/commits", {"message": message, "tree": tree, "parents": []})["sha"]
    _gh(repo, "POST", "git/refs", {"ref": f"refs/heads/{branch}", "sha": commit})
    print(f"created orphan branch {branch} in {repo}", file=sys.stderr)


def upload_all(repo, branch, issue, files):
    """Every file in ONE commit on `branch` (git data API): `files` is [(name, Path)].

    All or nothing, a handful of requests whatever the number of images, and no contents-API
    PUT per file (those are serial commits that each need the branch tip the previous one moved).
    A blob is content-addressed and the ref only moves forward, so each step is safe to retry;
    if someone else moved the branch meanwhile (422), start again from the new tip.
    Returns {name: blob URL}.
    """
    entries = []
    for name, path in files:
        blob = _gh(repo, "POST", "git/blobs", {"content": base64.b64encode(Path(path).read_bytes()).decode(),
                                              "encoding": "base64"})["sha"]
        entries.append({"path": f"issues/{issue}/{name}", "mode": "100644", "type": "blob", "sha": blob})
    names = ", ".join(n for n, _ in files)
    for attempt in range(4):
        tip = _gh(repo, "GET", f"git/ref/heads/{branch}")["object"]["sha"]
        base = _gh(repo, "GET", f"git/commits/{tip}")["tree"]["sha"]
        tree = _gh(repo, "POST", "git/trees", {"base_tree": base, "tree": entries})["sha"]
        commit = _gh(repo, "POST", "git/commits", {"message": f"issue #{issue}: {names}",
                                                  "tree": tree, "parents": [tip]})["sha"]
        try:
            _gh(repo, "PATCH", f"git/refs/heads/{branch}", {"sha": commit, "force": False})
            break
        except GhError as exc:
            if attempt == 3 or "422" not in str(exc):
                raise
            time.sleep(1 + attempt)   # the branch moved under us: rebuild on the new tip
    # The blob URL with ?raw=true: for a signed-in member, GitHub redirects it to the raw file,
    # the same way images in a private README render.
    return {name: f"https://github.com/{repo}/blob/{branch}/issues/{issue}/{name}?raw=true" for name, _ in files}


def markdown(urls):
    """Before/after side by side when both exist; otherwise one image per line."""
    if set(urls) == {"before", "after"}:
        return ("| Before | After |\n|---|---|\n"
                f"| ![before]({urls['before']}) | ![after]({urls['after']}) |")
    return "\n\n".join(f"**{k}**\n\n![{k}]({u})" for k, u in urls.items())


DEFAULT_BRANCH = "account-state-check-assets"
LEGACY_BRANCH = "jevcheck-assets"   # what versions before the rename (jev-check) created


def pick_branch(repo, branch=None):
    """An explicit --branch wins. Otherwise keep feeding the pre-rename branch if this repo
    already has it, so earlier and later screenshots live together."""
    if branch:
        return branch
    legacy = _ref(repo, LEGACY_BRANCH)
    new = _ref(repo, DEFAULT_BRANCH)
    return LEGACY_BRANCH if legacy and not new else DEFAULT_BRANCH


def publish(issue, pairs, repo=None, branch=None):
    """Publish `name=path` images for issue #`issue` and print the markdown (stdout, only when
    everything went up). Any failure: one clear line on stderr, exit code 1, nothing on stdout."""
    files, keys = [], []
    for pair in pairs:
        name, _, path = pair.partition("=")
        if not name or not path or not Path(path).expanduser().is_file():
            print(f"publish-shots: not a file: {pair!r} (expected name=path.png)", file=sys.stderr)
            return 1
        path = Path(path).expanduser()
        files.append((f"{name}{path.suffix or '.png'}", path))
        keys.append(name)
    try:
        repo = repo or current_repo()
        branch = pick_branch(repo, branch)
        ensure_branch(repo, branch)
        urls = upload_all(repo, branch, issue, files)
    except GhError as exc:
        print(f"publish-shots: {exc}\nno image was added to the branch by this run "
              "(all files go in one commit); re-running the same command is safe", file=sys.stderr)
        return 1
    for name, _ in files:
        print(f"uploaded {name}: {urls[name]}", file=sys.stderr)
    print(markdown({key: urls[n] for key, (n, _) in zip(keys, files)}))
    return 0
