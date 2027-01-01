"""Turn the router on in Claude Code and T3 Code, or off with --off. Safe to run again.

--when-idle waits until no Claude chat is running in T3, because the switch stops running turns.
"""

import argparse
import importlib.machinery
import json
import sqlite3
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
PROMPT_HOOK = importlib.machinery.SourceFileLoader(
    "agent_router", str(Path(__file__).resolve().with_name("agent-router"))).load_module().PROMPT_HOOK

HOME = Path.home()
COMMAND = str(HOME / ".local/bin/agent-router") + " hook"
# A hook that runs out of time lets the message through, so these are far above the router's own limits.
HOOKS = [("UserPromptSubmit", None, PROMPT_HOOK, 900), ("PreToolUse", "Read|WebSearch", COMMAND, 600),
         ("PreToolUse", "Bash", COMMAND, 300)]
parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("--off", action="store_true")
parser.add_argument("--when-idle", action="store_true")
options = parser.parse_args()
on = not options.off


def edit(path, change):
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def claude(data):
    hooks = data.setdefault("hooks", {})
    for event in {name for name, *_ in HOOKS}:
        hooks[event] = [g for g in hooks.get(event, []) if all(h.get("command") not in (COMMAND, PROMPT_HOOK) for h in g["hooks"])]
    for event, matcher, command, timeout in HOOKS if on else []:
        group = {"hooks": [{"type": "command", "command": command, "timeout": timeout}]}
        hooks[event].append({"matcher": matcher, **group} if matcher else group)
    data["hooks"] = {event: groups for event, groups in hooks.items() if groups}


def t3(data):
    config = data["providerInstances"].setdefault("claudeAgent", {"driver": "claudeAgent"}).setdefault("config", {})
    config.pop("binaryPath", None)
    if on:
        config["binaryPath"] = str(HOME / ".local/bin/t3-claude")
        # T3 sends the first message to this model for a title. Its default is Codex, which would see private chats.
        data["textGenerationModelSelection"] = {"instanceId": "claudeAgent", "model": "claude-haiku-5-5"}


def wait_until_idle():
    """Three checks in a row, so the switch does not land between two turns."""
    path = f"file:{HOME}/.t3/userdata/statev2.sqlite?mode=ro"
    quiet = 0
    while quiet < 3:
        time.sleep(5)
        database = sqlite3.connect(path, uri=True, timeout=10)
        busy, = database.execute("select count(*) from orchestration_v2_projection_runs "
                                 "where completed_at is null and provider_instance_id = 'claudeAgent'").fetchone()
        database.close()
        quiet = 0 if busy else quiet + 1


if options.when_idle:
    wait_until_idle()
edit(HOME / ".claude/settings.json", claude)
edit(HOME / ".t3/userdata/settings.json", t3)
