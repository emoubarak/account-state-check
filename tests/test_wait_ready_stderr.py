"""Issue #9: a wait_ready timeout must quote Chrome's stderr, so a back-to-back failure says why."""

import pytest

from account_state_check import chrome


def test_timeout_error_quotes_chrome_stderr(tmp_path, monkeypatch):
    fake = tmp_path / "fake-chrome"
    fake.write_text("#!/bin/sh\necho 'boom: cannot create the profile' >&2\nsleep 30\n")
    fake.chmod(0o755)
    monkeypatch.setattr(chrome, "find_chrome", lambda: str(fake))
    profile = tmp_path / "chrome-profile"
    proc = chrome.launch(profile, 0, log_path=tmp_path / "chrome.log")
    try:
        with pytest.raises(RuntimeError) as exc:
            chrome.wait_ready(0, proc, timeout=1, profile_dir=profile)
    finally:
        chrome.stop(proc)
    assert "boom: cannot create the profile" in str(exc.value)
