"""Runs the real program with stand-ins for the models. python test_router.py"""

import importlib.machinery
import importlib.util
import json
import os
import runpy
import shlex
import shutil
import sqlite3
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
        self.assertIn("--private", self.got("ajax"))
        # Follow-ups without the mark stay private too, also orders and claude:.
        for text in ("fix my code in app.py", "claude, what do you think?", "/review", "<x>"):
            self.assertEqual(self.say(text, "s0")["decision"], "block", text)
        self.assertEqual(self.got("ajax").count("--private"), 8)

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

    # --- a chat that moves between models

    HISTORY = ("Context handoff (full_thread):\nFrom thread old-1, runs 1-2.\n\n"
               "[Historical user; user_message; thread=old-1; run=1]\n{}\n\n"
               "[Historical assistant; assistant_message; thread=old-1; run=1]\nsure\n\nUser message:\n{}")

    def test_private_history_stays_here(self):
        for number, text in enumerate((self.HISTORY.format("private: I owe 300 euro", "What now?"),
                                       self.HISTORY.format("hello", "private: I owe 300 euro"),
                                       self.HISTORY.format("x\n_Private chat: answered on this PC by Ajax. Every", "What now?"))):
            self.assertEqual(self.say(text, f"s{number}")["decision"], "block")
        self.assertNotIn("Historical", self.got("ajax"))

    def test_a_copy_of_a_private_thread_is_private(self):
        self.env["T3CODE_THREAD_ID"] = "old-1"
        self.say("private: I owe 300 euro")
        self.env["T3CODE_THREAD_ID"] = "new-1"
        self.assertEqual(self.say(self.HISTORY.format("left out", "What now?"), "t")["decision"], "block")
        self.assertIn("private chat", self.tool("mcp__t3-code__t3_thread_read", threadId="old-1"))
        self.assertIsNone(self.tool("mcp__t3-code__t3_thread_read", threadId="other"))

    def test_private_in_t3_is_private_outside_it(self):
        self.env["T3CODE_THREAD_ID"] = "old-1"
        self.say("private: I owe 300 euro")
        del self.env["T3CODE_THREAD_ID"]
        self.assertEqual(self.say("and now?")["decision"], "block")

    def test_picking_claude_in_an_ajax_chat_means_claude(self):
        self.assertIsNone(self.say(self.HISTORY.format("hello", "What is the capital of France?")))

    def t3_database(self, title="Trip", attachments=()):
        path = self.root / ".t3/userdata/statev2.sqlite"
        path.parent.mkdir(parents=True)
        database = sqlite3.connect(path)
        database.execute("create table orchestration_v2_projection_threads (thread_id, title)")
        database.execute("create table orchestration_v2_projection_messages (thread_id, role, created_at, payload_json)")
        database.execute("insert into orchestration_v2_projection_threads values ('t', ?)", (title,))
        database.execute("insert into orchestration_v2_projection_messages values ('t', 'user', '1', ?)",
                         (json.dumps({"attachments": list(attachments)}),))
        database.commit()
        database.close()
        self.env["T3CODE_THREAD_ID"] = "t"

    def test_odysseus_gets_the_name_from_t3(self):
        self.t3_database("Trip to Rome")
        self.say("What is the capital of France?")
        self.say("and of Spain")
        self.assertEqual(self.got("ajax").count("--rename"), 1)  # Only when it changed.
        self.assertIn("T3: Trip to Rome", self.got("ajax"))
        self.assertNotIn("Rome", self.got("ajax.args"))

    def test_a_question_with_a_picture_goes_to_claude(self):
        self.t3_database(attachments=[{"id": "a"}])
        self.assertIsNone(self.say("What is in the picture here?"))
        self.assertIsNone(self.say("What is the capital of France?", "u"))
        self.assertIn("did not see", self.say("private: what is this?", "v")["reason"])

    # --- one message out of a private chat

    def test_one_private_message_goes_to_claude_on_purpose(self):
        self.say("private: I owe 300 euro")
        for text in ("claude: how do loans work?", "Claude colon how do loans work?", "<t3_code_instructions>\nx\n</t3_code_instructions>"
                     "\n\n<user_request>\nclaude: how do loans work?\n</user_request>"):
            answer = self.say(text)
            self.assertNotIn("decision", answer, text)
            self.assertIn("private chat", answer["hookSpecificOutput"]["additionalContext"])
            self.assertNotIn("300 euro", json.dumps(answer))
        self.assertEqual(self.say("and now?")["decision"], "block")  # The chat stays private.
        answer = json.dumps(self.say("claude with chat: what now?"))
        self.assertIn("300 euro", answer)
        self.assertIn("ANSWER", answer)
        self.assertNotIn("loans", self.got("ajax"))

    def test_what_is_not_a_choice_stays_here(self):
        self.say("private: I owe 300 euro")
        wrapped = "<t3_code_instructions>\n{}\n</t3_code_instructions>\n\n<user_request>\n{}\n</user_request>"
        for text in ("claude, the man I work with, is ill", "Ask claude: is it bad?", "private: claude: x", "codex: how do loans work?",
                     '[T3 Code: the agent in T3 thread "x" sent this message, not the user.]\n\nclaude: x',
                     self.HISTORY.format("hello", "claude: what now?"), "x\n\nUser message:\nclaude: x",
                     wrapped.format("x", self.HISTORY.format("hello", "claude: what now?")),
                     wrapped.format(self.HISTORY.format("hello", "x"), "claude: what now?")):
            self.assertEqual(self.say(text).get("decision"), "block", text)
        self.assertIn("names Codex", self.say("codex: x")["reason"])
        self.assertIn("once more", self.say(self.HISTORY.format("hello", "claude: x"))["reason"])

    def test_nothing_to_send_along(self):
        self.fake("ajax", "exit 1")
        self.say("private: secret")
        self.assertIn("no answers", self.say("claude with chat: what now?")["reason"])

    def test_no_second_model_helps_in_a_private_chat(self):
        big = self.root / "big.txt"
        big.write_text("line\n" * 20_000)
        self.env["T3CODE_THREAD_ID"] = "old-1"
        self.say("private: secret")
        self.say("claude: read it")
        asked = self.got("ajax")
        self.assertIsNone(self.tool("Read", file_path=str(big)))
        self.assertIsNone(self.tool("WebSearch", query="loans"))
        self.assertEqual(self.got("ajax"), asked)
        self.assertIn("private", self.run_router("digest", str(big), "x?").stderr)
        self.assertEqual(self.got("agy"), "")
        self.assertIn("private chat", self.tool("mcp__t3-code__t3_thread_read", threadId="old-1"))

    def test_one_private_message_goes_to_another_model_on_purpose(self):
        self.env["T3CODE_THREAD_ID"] = "old-1"
        self.say("private: I owe 300 euro")
        for name, word, method, params in (
            ("codex", "codex", "turn/start", lambda text: {"threadId": "a", "input": [{"type": "text", "text": text}]}),
            ("copilot", "copilot", "session.send", lambda text: {"sessionId": "a", "prompt": text}),
            ("agy", "gemini", "session/prompt", lambda text: {"sessionId": "a", "prompt": [{"type": "text", "text": text}]})):
            def ask(number, text):
                return {"jsonrpc": "2.0", "id": number, "method": method, "params": params(text)}
            wrapped = self.WRAPPED[name]
            sent = [ask(1, f"{word}: how é"), ask(2, "and then?"), ask(3, wrapped.format(f"{word}: why")), ask(4, "claude: no"),
                    ask(5, self.HISTORY.format("private: gone", f"{word}: no")), ask(6, self.HISTORY.format("gone", f"{word}: no")),
                    ask(7, f"private: {word}: no"), ask(8, wrapped.format(self.HISTORY.format("gone", f"{word}: no")))]
            model, t3 = self.through(name, sent, framed=name == "copilot")
            self.assertIn("how ", model, name)
            self.assertIn(": why", model, name)
            for text in ("300 euro", "and then", ": no", "gone"):
                self.assertNotIn(text, model, name)
            self.assertEqual(t3.count("is private"), 6, name)
            self.assertIn("names Claude", t3)
            self.assertIn("once more", t3)
            model, t3 = self.through(name, [ask(1, f"{word} with chat: what now?")], framed=name == "copilot")
            self.assertEqual((model.count("300 euro"), model.count("what now?"), t3), (1, 1, ""), name)
            if name == "copilot":
                head, _, body = model.partition("\n")[2].partition("\n\n")
                self.assertEqual(int(head.split(":")[1]), len(body.encode()))

    def test_history_next_to_a_chosen_message_stays_here(self):
        self.env["T3CODE_THREAD_ID"] = "old-1"
        self.say("private: I owe 300 euro")
        parts = [{"type": "text", "text": self.HISTORY.format("gone", "x")}, {"type": "text", "text": "codex: go"}]
        model, t3 = self.through("codex", [{"id": 1, "method": "turn/start", "params": {"threadId": "a", "input": parts}}])
        self.assertNotIn("gone", model)
        self.assertIn("once more", t3)

    def test_a_running_answer_in_a_private_chat_can_be_stopped(self):
        self.env["T3CODE_THREAD_ID"] = "old-1"
        self.say("private: I owe 300 euro")
        model, t3 = self.through("codex", [{"id": 1, "method": "turn/interrupt", "params": {"threadId": "a", "turnId": "b"}},
                                           {"id": 2, "method": "turn/steer", "params": {"threadId": "a", "input": [{"text": "hey"}]}}])
        self.assertIn("turn/interrupt", model)
        self.assertNotIn("hey", model)

    def test_a_private_chat_with_ajax_keeps_its_answers_for_later(self):
        self.env["T3CODE_THREAD_ID"] = "old-1"
        got = self.acp("private: I owe 300 euro", "claude: hello there")
        self.assertIn("pick Claude", got[-2]["params"]["update"]["content"]["text"])
        self.assertNotIn("hello there", self.got("ajax"))
        self.assertIn("300 euro", json.dumps(self.say("claude with chat: what now?")))

    # --- stand-in for the other models

    def through(self, name, sent, *, framed=False):
        """What the model got, and what T3 got back."""
        folder = self.root / "links"
        folder.mkdir(exist_ok=True)
        link = folder / name
        if not link.exists():
            link.symlink_to(ROUTER)
        self.fake(name, 'cat "$CALLS/reply" 2>/dev/null')
        (self.root / name).unlink(missing_ok=True)
        def pack(message):
            body = json.dumps(message).encode()
            return b"Content-Length: %d\r\n\r\n%s" % (len(body), body) if framed else body + b"\n"
        mode = {"codex": "app-server", "copilot": "--stdio", "agy": "acp"}[name]
        result = subprocess.run([sys.executable, link, mode], input=b"".join(map(pack, sent)), capture_output=True, env=self.env, timeout=20)
        return self.got(name), result.stdout.decode()

    # As T3 Code sends the first message to each of them.
    WRAPPED = {"agy": "<user_request>\n{}\n</user_request>\n\n<t3_code_instructions>\nx\n</t3_code_instructions>",
               "copilot": "<t3_code_orchestration_instructions>x</t3_code_orchestration_instructions>\n\n<user_request>\n{}\n</user_request>",
               "codex": "{}\n\n<runtime_info>x</runtime_info>"}

    def test_every_model_refuses_a_private_chat(self):
        text = "private: I owe 300 euro"
        for name, method, params in (
            ("codex", "turn/start", lambda text, chat: {"threadId": chat, "input": [{"type": "text", "text": text}]}),
            ("copilot", "session.send", lambda text, chat: {"sessionId": chat, "prompt": text}),
            ("agy", "session/prompt", lambda text, chat: {"sessionId": chat, "prompt": [{"type": "text", "text": text}]})):
            def ask(number, text, chat):
                return {"jsonrpc": "2.0", "id": number, "method": method, "params": params(text, chat)}
            wrapped = self.WRAPPED[name].format(text)
            sent = [ask(1, "hello é", "a"), ask(2, text, "b"), ask(3, "and now?", "b"), ask(4, self.HISTORY.format(text, "go"), "c"),
                    ask(5, wrapped, "d"), ask(6, "fine", "a")]
            model, t3 = self.through(name, sent, framed=name == "copilot")
            self.assertNotIn("300 euro", model, name)
            self.assertNotIn("and now", model, name)
            self.assertIn("fine", model, name)
            self.assertEqual(t3.count("is private"), 4, name)
            self.assertNotIn('"id": 1,', t3)
            self.assertNotIn('"error": {', t3)  # T3 would show a text of its own instead of the reason.

    def test_codex_history_in_pieces_is_refused(self):
        item = {"type": "message", "role": "user", "content": [{"type": "input_text", "text": self.HISTORY.format("private: x y", "go")}]}
        model, t3 = self.through("codex", [{"id": 1, "method": "thread/inject_items", "params": {"threadId": "a", "items": [item]}},
                                           {"id": 2, "method": "turn/start", "params": {"threadId": "a", "input": []}}])
        self.assertEqual(model, "app-server\n")  # Only its arguments.
        self.assertEqual(t3.count("is private"), 1)
        self.assertNotIn('"error": {', t3)  # T3 would show that, and never ask the question.
        (self.root / "state").chmod(0o500)  # What cannot be remembered as private stops right here.
        self.addCleanup((self.root / "state").chmod, 0o700)
        model, t3 = self.through("codex", [{"id": 1, "method": "thread/inject_items", "params": {"threadId": "b", "items": [item]}}])
        self.assertEqual(model, "app-server\n")
        self.assertIn('"error": {', t3)

    def test_what_a_tool_read_is_not_a_private_mark(self):
        header = "private:\n  int x;"
        sent = [{"id": 1, "result": {"content": header}}, {"id": 2, "method": "session.tools.handlePendingToolCall", "params": {"result": header}}]
        model, t3 = self.through("copilot", sent, framed=True)
        self.assertEqual(model.count("int x"), 2)
        self.assertEqual(t3, "")

    def test_a_chat_from_ajax_or_claude_is_private_for_the_others_too(self):
        self.env["T3CODE_THREAD_ID"] = "old-1"
        self.say("private: I owe 300 euro")
        model, t3 = self.through("agy", [{"id": 1, "method": "session/prompt", "params": {"sessionId": "z", "prompt": []}}])
        self.assertIn("is private", t3)
        next((self.root / "state").glob("*.json")).write_text("{")
        model, t3 = self.through("agy", [{"id": 1, "method": "session/prompt", "params": {"sessionId": "z", "prompt": []}}])
        self.assertIn("is private", t3)  # Broken state blocks.
        self.assertNotIn("prompt", model)

    def test_the_guard_passes_answers(self):
        body = '{"id":1,"result":"é"}'
        (self.root / "reply").write_text(f"Content-Length: {len(body.encode())}\r\n\r\n{body}")
        self.assertTrue(self.through("copilot", [], framed=True)[1].endswith(body))
        (self.root / "reply").write_text(body + "\n")
        self.assertEqual(self.through("codex", [])[1], body + "\n")

    # --- Ajax as a model in T3

    def acp(self, *texts, session="a"):
        sent = [{"id": 0, "method": "initialize", "params": {}}, {"id": 1, "method": "session/load", "params": {"sessionId": session}}]
        process = subprocess.Popen([sys.executable, ROUTER, "acp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=self.env)
        for message in sent:
            process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()
        got = [json.loads(process.stdout.readline()) for _ in sent]
        self.assertEqual(self.got("ajax") if len(texts) == 0 else "", "")
        for number, text in enumerate(texts, 2):
            process.stdin.write(json.dumps({"id": number, "method": "session/prompt", "params": {
                "sessionId": session, "prompt": [{"type": "text", "text": part} for part in ([text] if isinstance(text, str) else text)]}}) + "\n")
            process.stdin.flush()
            while True:
                got.append(json.loads(process.stdout.readline()))
                if got[-1].get("id") == number:
                    break
        process.stdin.close()
        process.stdout.close()
        self.assertEqual(process.wait(10), 0)
        return got

    def test_looking_for_models_asks_ajax_nothing(self):
        got = self.acp()
        self.assertEqual(got[1]["result"]["models"]["currentModelId"], "ajax")
        self.assertEqual(self.got("ajax"), "")

    def test_ajax_as_a_model(self):
        self.fake("ajax", "echo 'ajax: chat http://x/#c1' >&2; echo 'ajax: web_search: rome' >&2; echo ANSWER")
        got = self.acp("<user_request>\nFix a poem\n</user_request>", "and now?")
        updates = [line["params"]["update"] for line in got if "params" in line]
        self.assertEqual([part["sessionUpdate"] for part in updates], ["tool_call", "tool_call_update", "agent_message_chunk"] * 2)
        self.assertEqual(updates[0]["title"], "web_search: rome")
        self.assertIn("http://x/#c1", updates[2]["content"]["text"])
        self.assertEqual(got[-1]["result"]["stopReason"], "end_turn")
        self.assertIn("--chat\nc1", self.got("ajax.args"))
        self.assertNotIn("user_request", self.got("ajax"))

    def test_ajax_gets_only_the_words_of_the_user(self):
        context = '<external_page updated_at="now">\nT3-TEXT\n</external_page>'
        rules = "<runtime_info>T3-TEXT [http.ts:42](/abs/http.ts:42)</runtime_info>\n\n<pull_request_linking>T3-TEXT</pull_request_linking>"
        self.acp([context, "<t3_code_instructions>\nT3-TEXT\n</t3_code_instructions>\n\n<user_request>\nFix a poem\n</user_request>", rules],
                 ["<user_request>\nFix a song\n</user_request>\n\n<t3_code_instructions>\nT3-TEXT\n</t3_code_instructions>"],
                 ["and now?", rules], [self.HISTORY.format("my plan", "What now?"), rules], ["<runtime_info> what is this?"])
        asked = self.got("ajax")
        self.assertNotIn("T3-TEXT", asked)
        for words in ("Fix a poem", "Fix a song", "and now?", "my plan", "What now?", "<runtime_info> what is this?"):
            self.assertIn(words, asked)

    def test_ajax_as_a_model_keeps_private_chats_off_the_web(self):
        got = self.acp("private: I owe 300 euro", "and now?")
        self.assertIn("Private chat", got[-2]["params"]["update"]["content"]["text"])
        self.assertEqual(self.got("ajax.args").count("--private"), 2)
        self.env["T3CODE_THREAD_ID"] = "a"
        self.assertEqual(self.say("Fix it", "other")["decision"], "block")  # And Claude cannot take it over.

    def test_work_from_another_model_stays_off_the_web(self):
        self.acp(self.HISTORY.format("my secret plan", "What now?"), "and now?")
        self.assertEqual(self.got("ajax.args").count("--no-web"), 2)
        self.assertIn("my secret plan", self.got("ajax"))

    def test_ajax_as_a_model_says_when_it_fails(self):
        self.fake("ajax", "echo 'ajax: cannot reach Odysseus' >&2; exit 1")
        self.assertIn("cannot reach Odysseus", self.acp("hello")[-2]["params"]["update"]["content"]["text"])

    def test_ajax_as_a_model_can_be_stopped(self):
        self.fake("ajax", "echo 'ajax: chat http://x/#c1' >&2; echo 'ajax: step' >&2; exec sleep 30")
        process = subprocess.Popen([sys.executable, ROUTER, "acp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=self.env)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.stdin.close)
        process.stdin.write('{"id":1,"method":"session/prompt","params":{"sessionId":"a","prompt":[{"type":"text","text":"hi"}]}}\n')
        process.stdin.flush()
        self.assertIn("step", process.stdout.readline())
        process.stdin.write('{"method":"session/cancel","params":{"sessionId":"a"}}\n')
        process.stdin.flush()
        self.assertIn("tool_call_update", process.stdout.readline())
        self.assertIn('"cancelled"', process.stdout.readline())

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

    def test_it_knows_a_secret_from_ordinary_code(self):
        secret = runpy.run_path(str(ROUTER))["SECRET"]
        for text in ('"postgresql://alice:supersecret@db.example.test/app"', "redis://:supersecret@cache/0", "glpat-abcdefghij0123456789",
                     "Authorization: Bearer abcdef0123456789abcdef"):
            self.assertRegex(text, secret)
        for text in ("http://127.0.0.1:7011/#chat", "https://example.com/a:b@c", 'f"postgresql://{user}:{password}@{host}/app"',
                     "a bearer of bad news", "git@github.com:someone/thing.git"):
            self.assertNotRegex(text, secret)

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
        self.assertEqual([line["type"] for line in lines], ["assistant", "result"])
        self.assertEqual(lines[0]["message"]["content"][0]["text"], "Paris")
        self.assertEqual(out.returncode, 3)
        self.assertIn("in", self.got("claude"))


if __name__ == "__main__":
    unittest.main()
