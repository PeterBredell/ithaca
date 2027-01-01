"""Run with: python -m unittest. Everything happens in a throwaway home folder, without downloads."""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
DEVICES = """Available devices:
  Vulkan0: Intel(R) Graphics (RPL-S) (23737 MiB, 20000 MiB free)
  Vulkan1: NVIDIA GeForce RTX 4060 Laptop GPU (8188 MiB, 7000 MiB free)
"""
OTHER_HOOK = {"hooks": [{"type": "command", "command": "mine"}]}


class InstallTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        with mock.patch.dict(os.environ, HOME=folder.name):
            spec = importlib.util.spec_from_file_location("ithaca_install", HERE / "install.py")
            self.install = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.install)
        for place in (self.install.T3, self.install.CLAUDE):
            place.parent.mkdir(parents=True)
        self.t3 = {"theme": "x", "textGenerationModelSelection": {"instanceId": "codex", "model": "mini"}, "providerInstances": {
            "claudeAgent": {"driver": "claudeAgent", "config": {"autoCompactWindow": 5}},
            "codex": {"driver": "codex", "config": {"binaryPath": "/opt/codex"}},
            "githubCopilot": {"driver": "githubCopilot"}, "pi": {"driver": "pi"}}}
        self.install.T3.write_text(json.dumps(self.t3))
        self.install.CLAUDE.write_text(json.dumps({"hooks": {"PreToolUse": [OTHER_HOOK]}}))

    def run_quietly(self, do, *args):
        with contextlib.redirect_stdout(io.StringIO()) as shown:
            do(*args)
        return shown.getvalue()

    def connect(self, on=True):
        self.run_quietly(self.install.connect, on, False)
        return json.loads(self.install.T3.read_text()), json.loads(self.install.CLAUDE.read_text())

    def test_off_puts_everything_back_also_after_two_installs(self):
        claude = self.install.CLAUDE.read_text()
        self.connect()
        t3, _ = self.connect()
        self.assertEqual(t3["providerInstances"]["codex"]["config"]["binaryPath"], str(self.install.LIB / "guard/codex"))
        self.assertEqual(t3["textGenerationModelSelection"]["instanceId"], "claudeAgent")
        self.assertIn("ajax", t3["providerInstances"])
        t3, hooks = self.connect(False)
        self.assertEqual(t3, self.t3)
        self.assertEqual(hooks, json.loads(claude))

    def test_a_second_install_keeps_what_the_user_changed(self):
        t3, _ = self.connect()
        t3["providerInstances"]["ajax"]["displayName"] = "My Ajax"
        t3["providerInstances"]["pi"]["enabled"] = False
        self.install.T3.write_text(json.dumps(t3))
        t3, claude = self.connect()
        self.assertEqual(t3["providerInstances"]["ajax"]["displayName"], "My Ajax")
        self.assertIs(t3["providerInstances"]["pi"]["enabled"], False)
        self.assertEqual(len(claude["hooks"]["PreToolUse"]), 4)
        t3["textGenerationModelSelection"] = {"instanceId": "pi", "model": "own choice"}
        self.install.T3.write_text(json.dumps(t3))
        self.assertEqual(self.connect(False)[0]["textGenerationModelSelection"]["model"], "own choice")

    def test_a_model_of_the_user_called_ajax_comes_back(self):
        t3 = json.loads(self.install.T3.read_text())
        theirs = {"displayName": "Theirs", "driver": "acpRegistry", "config": {"source": "local", "commandPath": "/opt/theirs"}}
        t3["providerInstances"]["ajax"] = theirs
        self.install.T3.write_text(json.dumps(t3))
        self.connect()
        ours = self.connect()[0]["providerInstances"]["ajax"]
        self.assertEqual(ours["config"]["commandPath"], str(self.install.BIN / "agent-router"))
        self.assertEqual(self.connect(False)[0], t3)

    def test_it_names_models_that_cannot_keep_a_private_chat(self):
        t3, _ = self.connect()
        self.assertEqual([name for name, _ in self.install.unguarded(t3)], ["pi"])
        t3["providerInstances"]["codex"]["config"] = {"setupMode": "managed"}
        t3["providerInstances"]["copilot2"] = {"driver": "githubCopilot"}
        self.assertEqual({name for name, _ in self.install.unguarded(t3)}, {"pi", "codex", "copilot2"})

    def test_a_hook_of_someone_else_is_no_problem(self):
        _, claude = self.connect()
        def hook_problem():
            return any("hooks" in problem for problem in self.install.problems())
        with mock.patch.object(self.install, "answers", return_value=None):
            claude["hooks"]["UserPromptSubmit"].append(OTHER_HOOK)
            self.install.CLAUDE.write_text(json.dumps(claude))
            self.assertFalse(hook_problem())
            claude["hooks"]["UserPromptSubmit"].pop(0)
            self.install.CLAUDE.write_text(json.dumps(claude))
            self.assertTrue(hook_problem())

    def test_programs_are_installed_and_removed_again(self):
        self.run_quietly(self.install.programs)
        self.run_quietly(self.install.programs)
        for link in (*self.install.LINKS, self.install.LIB / "guard/codex"):
            self.assertTrue(link.exists(), link)
        result = subprocess.run([self.install.BIN / "ithaca", "--help"], env={**os.environ, "HOME": str(self.home)},
                                capture_output=True, text=True)
        self.assertIn("--uninstall", result.stdout, result.stderr)
        self.run_quietly(self.install.uninstall)
        self.assertFalse(any(os.path.lexists(link) for link in self.install.LINKS) or self.install.LIB.exists())

    def test_a_program_of_the_user_is_not_replaced(self):
        mine = self.install.BIN / "ajax"
        mine.parent.mkdir(parents=True)
        mine.write_text("mine")
        with self.assertRaises(SystemExit):
            self.run_quietly(self.install.programs)
        self.assertEqual(mine.read_text(), "mine")

    def test_it_prefers_a_real_graphics_card(self):
        self.assertEqual(self.install.pick_device(DEVICES, None)[:2], ("Vulkan1", 8188))
        self.assertEqual(self.install.pick_device(DEVICES, "Vulkan0")[0], "Vulkan0")
        with self.assertRaises(SystemExit):
            self.install.pick_device("Available devices:\n", None)

    def test_a_download_continues_and_a_wrong_one_is_thrown_away(self):
        content = b"0123456789" * 1000

        class Files(BaseHTTPRequestHandler):
            def do_GET(self):
                start = int((self.headers.get("Range") or "bytes=0-")[6:-1])
                self.send_response(206 if start else 200)
                self.end_headers()
                self.wfile.write(content[start:])

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Files)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url, target = f"http://127.0.0.1:{server.server_port}/x", self.home / "model"
        (self.home / "model.part").write_bytes(content[:77])
        self.run_quietly(self.install.fetch, url, target, hashlib.sha256(content).hexdigest())
        self.assertEqual(target.read_bytes(), content)
        target.unlink()
        with self.assertRaises(SystemExit):
            self.run_quietly(self.install.fetch, url, target, "0" * 64)
        self.assertEqual(list(self.home.glob("model*")), [])

    def test_the_token_finds_ajax_as_the_model_of_its_user(self):
        seen = {}

        class Odysseus(BaseHTTPRequestHandler):
            def do_POST(self):
                seen[f"{self.command} {self.path}"] = self.rfile.read(int(self.headers["Content-Length"])).decode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"id": "e1", "token": "t1"}')

            do_PUT = do_PATCH = do_POST

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Odysseus)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.install.write(self.install.KEY, "key")
        with mock.patch.dict(os.environ, AJAX_URL=f"http://127.0.0.1:{server.server_port}"):
            self.run_quietly(self.install.token, ("admin", "password"))
        self.assertEqual(json.loads(seen["PATCH /api/prefs"])["values"], {"default_endpoint_id": "e1", "default_model": "ajax-9b"})
        self.assertIn("scopes=chat", seen["POST /api/tokens"])
        self.assertIn("POST /api/auth/logout", seen)
        self.assertEqual(json.loads(self.install.CONFIG.read_text())["token"], "t1")

    def test_secrets_are_never_readable_for_others(self):
        self.install.write(self.home / "key", "x", 0o600)
        self.assertEqual((self.home / "key").stat().st_mode & 0o777, 0o600)
        self.connect()
        self.assertEqual({copy.stat().st_mode & 0o77 for copy in self.install.OWN.rglob("*.json")}, {0})


if __name__ == "__main__":
    unittest.main()
