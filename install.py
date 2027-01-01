"""Turn the router on in Claude Code and T3 Code, or off with --off. Safe to run again.

--when-idle waits until no Claude chat is running in T3, because the switch stops running turns.
"""

import json
import sqlite3
import sys
import time
from pathlib import Path

HOME = Path.home()
COMMAND = str(HOME / ".local/bin/agent-router") + " hook"
# A hook that runs out of time lets the message through, so these are far above the router's own limits.
HOOKS = [("UserPromptSubmit", None, 900), ("PreToolUse", "Read|WebSearch", 600), ("PreToolUse", "Bash", 300)]
on = "--off" not in sys.argv


def edit(path, change):
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def claude(data):
    hooks = data.setdefault("hooks", {})
    for event in {name for name, _, _ in HOOKS}:
        hooks[event] = [g for g in hooks.get(event, []) if all(h.get("command") != COMMAND for h in g["hooks"])]
    for event, matcher, timeout in HOOKS if on else []:
        group = {"hooks": [{"type": "command", "command": COMMAND, "timeout": timeout}]}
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


if "--when-idle" in sys.argv:
    wait_until_idle()
edit(HOME / ".claude/settings.json", claude)
edit(HOME / ".t3/userdata/settings.json", t3)
