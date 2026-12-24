"""The owner's settings, outside any project: which model decides, and the verbs every tool has.

~/.config/account-state-check/config.toml ([engine], [decision]), secrets.env beside it. ACCOUNT_STATE_CHECK_HOME moves
the folder, ACCOUNT_STATE_CHECK_CONFIG names the file. A project's account-state-check.toml may carry the same two
tables, which win.
"""

import os
import tomllib
from pathlib import Path

from .config import load_env_file

NAME = "account-state-check"
TEMPLATE = """# account-state-check: your settings, for every project. A project's account-state-check.toml may override them.

# Which model picks the browser agent's next action.
#   "typesafe": jev's own decision model (TYPESAFE_API_KEY). This is what happens when that key is set and no type is.
#   "engine":   the model of [engine] below.
# [decision]
# type = "engine"

# A command line agent (prompt on stdin), or any OpenAI-compatible endpoint. No default.
# [engine]
# type = "openai"
# base_url = "http://127.0.0.1:8080/v1"
# model = "my-model"
# api_key_env = "MY_API_KEY"
"""


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    home = os.environ.get("ACCOUNT_STATE_CHECK_HOME") or os.path.join(base, NAME)
    named = os.environ.get("ACCOUNT_STATE_CHECK_CONFIG")
    return Path(named or os.path.join(os.path.expanduser(home), "config.toml"))


def load() -> dict:
    """The user file, or {} without one. Its secrets.env is read into the environment (the shell wins)."""
    path = config_path()
    load_env_file(path.with_name("secrets.env"))
    if not path.exists():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise SystemExit(f"{NAME}: cannot read {path}: {error}") from error


def effective(project: dict | None = None) -> dict:
    user, project = load(), project or {}
    return {table: dict(project.get(table) or user.get(table) or {}) for table in ("engine", "decision")}


def decision_type(settings: dict) -> str:
    """ "typesafe", "engine", or "" when nothing can decide."""
    kind = settings["decision"].get("type")
    if kind:
        if kind not in ("typesafe", "engine"):
            raise SystemExit(f'[decision] type = {kind!r}: use "typesafe" or "engine"')
        return kind
    if (os.environ.get("TYPESAFE_API_KEY") or "").strip():
        return "typesafe"
    return "engine" if settings["engine"] else ""


def problem(settings: dict) -> str:
    """Why no decision can be made, or ""."""
    kind = decision_type(settings)
    if not kind:
        return ("nothing can pick the agent's actions: set TYPESAFE_API_KEY (jev's decision model, "
                "https://docs.typesafe.ai) or an [engine] table in " + str(config_path()))
    if kind == "typesafe" and not (os.environ.get("TYPESAFE_API_KEY") or "").strip():
        return "[decision] type = \"typesafe\" needs TYPESAFE_API_KEY"
    if kind == "engine" and settings["engine"].get("type") not in ("command", "openai"):
        return 'the engine backend needs [engine] type = "command" or "openai"'
    return ""


def install(enable: bool) -> int:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8") as handle:
            handle.write(TEMPLATE)
        print(f"config written: {path}")
    except FileExistsError:
        print(f"config kept: {path}")
    print("Nothing runs on its own: no unit to write.")
    if enable:
        print("--enable does nothing here.")
    return 0


def uninstall(purge: bool) -> int:
    for path in (config_path(), config_path().with_name("secrets.env")):
        if not path.exists():
            continue
        if purge:
            path.unlink()
            print(f"removed: {path}")
        else:
            print(f"kept: {path} (--purge removes it)")
    return 0


def show() -> str:
    """The user settings; keys are named by variable, never printed."""
    settings = effective()
    engine = settings["engine"]
    if "api_key" in engine:
        engine["api_key"] = "(set)"
    return "\n".join([f"file: {config_path()}{'' if config_path().exists() else ' (absent)'}",
                      f"decision: {decision_type(settings) or 'none configured'}",
                      f"engine: {engine or 'none configured'}"])
