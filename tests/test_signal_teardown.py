"""A SIGTERM sent to a run must still run its finally blocks (the browser teardown)."""
import os
import signal
import subprocess
import sys
import textwrap
import time


def test_sigterm_runs_finally(tmp_path):
    flag = tmp_path / "torn-down"
    script = textwrap.dedent(f"""
        import time
        from account_state_check import cli
        def fake(args):
            try:
                print("ready", flush=True)
                time.sleep(30)
            finally:
                open({str(flag)!r}, "w").write("ok")
        cli.parse_args = lambda argv: type("A", (), {{"command": "doctor"}})()
        cli.cmd_doctor = fake
        cli.main([])
    """)
    p = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True,
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert p.stdout.readline().strip() == "ready"
    p.send_signal(signal.SIGTERM)
    p.wait(timeout=10)
    assert flag.read_text() == "ok"
