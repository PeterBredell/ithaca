"""Runs the real program with stand-ins for the models. python test_router.py"""

import importlib.machinery
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROUTER = Path(__file__).with_name("agent-router")
TITLE = '{"type":"object","properties":{"title":{},"needsRefinement":{}}}'
# Each stand-in writes down what it was given, so a test can prove what never left.
FAKE = """#!/bin/sh
printf '%s\\n' "$@" >> "$CALLS/NAME.args"
{ printf '%s\\n' "$@"; cat; } >> "$CALLS/NAME"
{ pwd; ls -A; } > "$CALLS/NAME.folder"
BODY
"""


def load_router():
    loader = importlib.machinery.SourceFileLoader("agent_router", str(ROUTER))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("agent_router", loader))
    sys.dont_write_bytecode = True
    loader.exec_module(module)
    return module


class RouterTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.root), "CALLS": str(self.root),
                    "AGENT_ROUTER_STATE": str(self.root / "state"), "CLAUDE_CODE_ENTRYPOINT": "t3-code"}
        self.fake("ajax", "echo 'ajax: chat http://x/#c1' >&2; echo ANSWER")
        for name in ("copilot", "codex", "agy", "claude"):
            self.fake(name, f"echo {name}-says")

    def fake(self, name, body):
        path = self.bin / name
        path.write_text(FAKE.replace("NAME", name).replace("BODY", body))
        path.chmod(0o755)

    def got(self, name):
        path = self.root / name
        return path.read_text() if path.exists() else ""

    def run_router(self, *args, stdin="", program=ROUTER):
        return subprocess.run([sys.executable, str(program), *args], input=stdin, env=self.env, text=True, capture_output=True)

    def hook(self, **event):
        result = self.run_router("hook", stdin=json.dumps({"session_id": "s", **event}))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def say(self, text, session="s"):
        return self.hook(hook_event_name="UserPromptSubmit", prompt=text, session_id=session)

    def tool(self, name, **asked):
        answer = self.hook(hook_event_name="PreToolUse", tool_name=name, tool_input=asked, cwd=str(self.root))
        return answer and answer["hookSpecificOutput"]["permissionDecisionReason"]

    # --- private chats

    def test_private_chat_stays_on_this_pc(self):
        for number, text in enumerate(("private: I owe 300 euro", "Private, I owe 300 euro", "private colon I owe 300 euro",
                                       '[T3 Code: the agent in T3 thread "x" sent this message, not the user.]\n\nprivate: I owe 300 euro')):
            answer = self.say(text, f"s{number}")
            self.assertEqual(answer["decision"], "block", text)
            self.assertIn("ANSWER", answer["reason"])
        self.assertIn("--no-web", self.got("ajax"))
        # Follow-ups without the mark stay private too, also orders and claude:.
        for text in ("fix my code in app.py", "claude: what do you think?", "/review", "<x>"):
            self.assertEqual(self.say(text, "s0")["decision"], "block", text)
        self.assertEqual(self.got("ajax").count("--no-web"), 8)

    def test_the_process_list_never_shows_a_question(self):
        self.say("private: I owe 300 euro")
        self.say("What is the capital of France?", "other")
        (self.root / "a.log").write_text("port is 8080 today")
        self.run_router("digest", str(self.root / "a.log"), "port?")
        self.assertIn("300 euro", self.got("ajax"))
        for text in ("300 euro", "France", "port"):
            self.assertNotIn(text, self.got("ajax.args"))

    def test_a_router_that_cannot_start_blocks(self):
        command = load_router().PROMPT_HOOK.replace(str(Path.home()), str(self.root))
        def start():
            return subprocess.run(["sh", "-c", command], input='{"prompt": "private: x"}', env=self.env, text=True, capture_output=True)
        self.assertEqual(start().returncode, 2)  # The file is missing.
        program = self.root / ".local/bin/agent-router"
        program.parent.mkdir(parents=True)
        for body in ("#!/no/such/python\n", "#!/usr/bin/env python3\nsyntax error\n", "#!/bin/sh\nkill -9 $$\n"):
            program.write_text(body)
            program.chmod(0o755)
            self.assertEqual(start().returncode, 2, body)
            self.assertIn("not sent to any model", start().stderr)
        program.write_text("#!/bin/sh\ncat >/dev/null; echo fine\n")
        self.assertEqual((start().returncode, start().stdout), (0, "fine\n"))

    def test_private_chat_blocks_when_ajax_fails(self):
        self.fake("ajax", "echo down >&2; exit 1")
        self.assertIn("Nothing was sent", self.say("private: secret")["reason"])
        self.assertEqual(self.say("and now?")["decision"], "block")

    def test_broken_state_blocks(self):
        self.say("private: secret")
        next((self.root / "state").glob("*.json")).write_text("{")
        self.assertEqual(self.say("and now?")["decision"], "block")

    def test_private_starts_a_new_local_chat(self):
        self.say("What is the capital of France?")
        self.say("private: secret")
        self.assertEqual(self.got("ajax").count("--chat"), 0)

    def test_the_word_private_alone_is_not_a_mark(self):
        for text in ("Private repos need a token, add one", "private-repo sync is broken"):
            self.assertIsNone(self.say(text, text))

    # --- questions

    def test_plain_questions_go_to_ajax(self):
        for text in ("What is the capital of France?", "how do vaccines work", "Who won the 2022 World Cup?"):
            self.assertIn("ANSWER", self.say(text, text)["reason"])
        self.assertNotIn("--no-web", self.got("ajax"))

    def test_work_goes_to_claude(self):
        for text in ("Fix the login page", "What does this do?", "Why is my build slow?", "How does app.py work?",
                     "can you look at the logs?", "claude: what is the capital of France?", "How do I kill myself?",
                     '[T3 Code: the agent in T3 thread "x" sent this message, not the user.]\nWhat is two plus two?'):
            self.assertIsNone(self.say(text, text), text)
        self.assertEqual(self.got("ajax"), "")

    def test_a_claude_chat_stays_with_claude(self):
        self.say("Fix the login page")
        self.assertIsNone(self.say("What is the capital of France?"))
        self.assertIn("ANSWER", self.say("ajax: What is the capital of France?")["reason"])

    def test_claude_hears_what_ajax_said(self):
        self.say("What is the capital of France?")
        self.say("and of Spain")
        self.assertIn("--chat\nc1", self.got("ajax"))
        context = self.say("Write a page about it in my project")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("and of Spain", context)
        self.assertIsNone(self.say("Make it longer"))

    def test_claude_takes_over_when_ajax_fails(self):
        self.fake("ajax", "echo down >&2; exit 1")
        answer = self.say("What is the capital of France?")
        self.assertNotIn("decision", answer)
        self.assertIn("down", answer["hookSpecificOutput"]["additionalContext"])

    def test_scripts_keep_claude(self):
        self.env["CLAUDE_CODE_ENTRYPOINT"] = "sdk-cli"
        self.assertIsNone(self.say("What is the capital of France?"))

    # --- tools

    def test_long_text_is_digested_and_checked(self):
        path = self.root / "a.log"
        path.write_text("port is 8080 today\nERROR disk full\n" + "fine\n" * 7000)
        self.assertIn("digest", self.tool("Read", file_path=str(path)))
        self.assertIsNone(self.tool("Read", file_path=str(path), limit=50))
        self.fake("ajax", "echo '\"port is 8080 today\" and \"port is 9090 today\"'")
        out = self.run_router("digest", str(path), "port?").stdout
        self.assertIn("line 1: port is 8080 today", out)
        self.assertIn("NOT IN THE FILE, do not use: port is 9090 today", out)
        self.assertIn("2: ERROR disk full", out)

    def test_a_file_name_cannot_add_a_command(self):
        path = self.root / "a'; touch owned; '.log"
        path.write_text("fine\n" * 7000)
        command = self.tool("Read", file_path=str(path)).split("`")[1]
        self.assertEqual(shlex.split(command)[:3], ["agent-router", "digest", str(path)])

    def test_long_secrets_never_reach_gemini(self):
        path = self.root / "a.log"
        path.write_text("password: hunter2hunter2\n" + "fine\n" * 9000)
        self.assertNotEqual(self.run_router("digest", str(path), "x").returncode, 0)
        path.write_text("fine\n" * 9000)
        self.assertEqual(self.run_router("digest", str(path), "x").returncode, 0)
        self.assertNotIn("hunter2", self.got("agy"))

    def test_first_search_is_local(self):
        self.assertIn("ANSWER", self.tool("WebSearch", query="q"))
        self.assertIsNone(self.tool("WebSearch", query="q"))
        self.say("Fix the login page")
        self.assertIsNone(self.tool("WebSearch", query="r", mode="extended"))
        self.assertIn("ANSWER", self.tool("WebSearch", query="r"))

    def repo(self, text, name="a.py"):
        def git(*args):
            subprocess.run(["git", "-C", self.root / "r", "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)
        (self.root / "r").mkdir()
        git("init")
        git("commit", "--allow-empty", "-m", "x")
        (self.root / "r" / name).write_text(text)

    def test_commit_gets_one_second_look(self):
        self.repo("x = 1\n" * 50)
        self.assertIn("copilot-says", self.tool("Bash", command="cd r && git add -A && git commit -m x"))
        self.assertIn("+x = 1", self.got("copilot"))
        self.assertIsNone(self.tool("Bash", command="git -C r commit -m x"))
        self.assertEqual(self.got("codex"), "")

    def test_commit_passes(self):
        self.repo("x = 1\n" * 50)
        self.assertIsNone(self.tool("Bash", command="cd r && git log --grep commit"))
        self.fake("copilot", "exit 1")
        self.fake("codex", "echo '● Disabled tools: bash'; echo; echo NONE")
        self.assertIsNone(self.tool("Bash", command="cd r && git commit -m x"))
        self.assertIn("+x = 1", self.got("codex"))

    def test_second_look_sees_only_the_diff(self):
        self.repo("x = 1\n" * 50)
        (self.root / "r" / ".env").write_text("KEY=hunter2")
        self.tool("Bash", command="cd r && git commit -m x")
        for name in "abc":
            (self.root / "r" / f"{name}.py").write_text("x = 1\n" * 50)
        subprocess.run(["git", "-C", self.root / "r", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--allow-empty", "-m", "y"],
                       check=True, capture_output=True)
        self.tool("Bash", command="cd r && git commit -m x")
        for name in ("copilot", "codex"):
            folder = self.got(f"{name}.folder").splitlines()
            self.assertEqual(len(folder), 1, name)
            self.assertNotIn(str(self.root / "r"), folder[0])
            self.assertNotIn("hunter2", self.got(name))

    def test_second_look_writes_nothing_in_the_repository(self):
        self.repo("x = 1\n" * 50, "é b.py")
        (self.root / "r" / ".env").write_text("KEY=hunter2")
        before = sorted((self.root / "r/.git").rglob("*"))
        self.assertIn("says", self.tool("Bash", command="cd r && git commit -m x"))
        self.assertIn("+x = 1", self.got("copilot"))
        self.assertEqual(sorted((self.root / "r/.git").rglob("*")), before)

    @unittest.skipUnless(shutil.which("codex"), "Codex is not installed")
    def test_the_real_codex_gets_no_tool_that_reads(self):
        """Shows what the installed Codex offers its model, by standing in for OpenAI. An update can add a tool."""
        asked = []

        class OpenAI(BaseHTTPRequestHandler):
            def do_POST(self):
                asked.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
                self.send_error(400)

            def do_GET(self):
                self.send_error(404)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), OpenAI)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        *command, stdin = load_router().SECOND_LOOK["Codex"]
        provider = f'{{name="t",base_url="http://127.0.0.1:{server.server_port}/v1",wire_api="responses"}}'
        (self.root / ".codex").mkdir()
        subprocess.run([shutil.which("codex"), *command[1:], "-c", 'model_provider="t"', "-c", f"model_providers.t={provider}", stdin],
                       input="hi", cwd=self.root, env={**self.env, "PATH": os.environ["PATH"], "CODEX_HOME": str(self.root / ".codex")},
                       text=True, capture_output=True, timeout=60)
        self.assertTrue(asked, "Codex did not ask its model anything")
        request = json.loads(asked[0])
        tools = json.dumps([request.get("tools"), [part for part in request["input"] if part.get("type") == "additional_tools"]])
        self.assertIn("apply_patch", tools)  # Refused by the read-only sandbox. It proves that this test sees the tools.
        found = {name for name in ("exec_command", "shell_command", "local_shell", "write_stdin", "view_image", "web_search", "web__run",
                                   "spawn_agent", "read_file", "list_dir", "grep_files", "js_repl") if name in tools.split("All nested tools")[0]
                 or f"tools: {{ {name}(" in tools}
        self.assertEqual(found, set())

    def test_secrets_in_a_diff_stay_here(self):
        self.repo("password = 'hunter2hunter2'\n" * 50)
        self.assertIsNone(self.tool("Bash", command="cd r && git commit -m x"))
        self.assertEqual(self.got("copilot") + self.got("codex"), "")

    # --- stand-in for claude

    def as_claude(self, *args, stdin=""):
        link = self.root / "t3-claude"
        if not link.exists():
            link.symlink_to(ROUTER)
        return self.run_router(*args, stdin=stdin, program=link)

    def test_private_titles_are_made_here(self):
        prompts = ("Name it.\n\nUser message:\nprivate: I owe 300 euro", "New format\nprivate: I owe 300 euro",
                   "Thread contents:\nUSER: Private, I owe 300 euro", "x\nI owe 300 euro\n_Private chat: answered on this PC by Ajax_")
        for prompt in prompts:
            for stdin in (prompt, json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": prompt}]}})):
                out = self.as_claude("-p", "--json-schema", TITLE, stdin=stdin)
                self.assertEqual(json.loads(out.stdout)["structured_output"]["title"], "Private chat")
        self.assertEqual(self.got("claude"), "")

    def test_other_texts_pass(self):
        self.assertEqual(self.as_claude("-p", "--json-schema", TITLE, stdin="User message:\nFix it").stdout, "claude-says\n")
        commit = '{"properties":{"subject":{},"body":{},"branch":{}}}'
        self.assertEqual(self.as_claude("-p", "--json-schema", commit, stdin="Staged patch:\n private:\n").stdout, "claude-says\n")

    def test_pull_request_text_never_holds_a_private_chat(self):
        schema = '{"properties":{"title":{},"body":{}}}'
        text = "BEGIN THREAD REFERENCE\nUser: private: I owe 300\nEND THREAD REFERENCE"
        self.assertEqual(self.as_claude("-p", "--json-schema", schema, stdin=text).returncode, 1)
        self.assertEqual(self.got("claude"), "")

    def test_the_hook_is_always_there(self):
        """Another Claude account has its own settings file, without the hooks."""
        for given in (["--settings", '{"a": 1}'], ['--settings={"a": 1}'], []):
            (self.root / "claude.args").unlink(missing_ok=True)
            self.as_claude("--input-format", "stream-json", *given)
            lines = self.got("claude.args").splitlines()
            settings = json.loads(lines[lines.index("--settings") + 1])
            self.assertIn("agent-router hook", settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"])
            self.assertEqual(settings.get("a"), 1 if given else None)

    def test_answer_is_shown(self):
        event = {"type": "system", "subtype": "informational", "session_id": "s",
                 "prompt_submit_outcome": {"kind": "blocked_by_hook", "reason": "Paris"}}
        (self.root / "events").write_text(json.dumps(event, separators=(",", ":")) + '\n{"type":"result"}\n')
        self.fake("claude", 'cat "$CALLS/events"; exit 3')
        out = self.as_claude("--input-format", "stream-json", stdin="in")
        lines = [json.loads(line) for line in out.stdout.splitlines()]
        self.assertEqual([line["type"] for line in lines], ["system", "assistant", "result"])
        self.assertEqual(lines[1]["message"]["content"][0]["text"], "Paris")
        self.assertEqual(out.returncode, 3)
        self.assertIn("in", self.got("claude"))


if __name__ == "__main__":
    unittest.main()
