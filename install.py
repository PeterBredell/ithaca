#!/usr/bin/env python3
"""Install Ithaca for this user, or repair it. Safe to run again: it skips what already works.

It puts the programs in ~/.local/lib/ithaca, downloads the model, starts the model server and Odysseus, makes an
API token, and connects Claude Code and T3 Code. Afterwards the command is called `ithaca`.
"""

import argparse
import getpass
import hashlib
import http.cookiejar
import importlib.machinery
import importlib.util
import json
import os
import platform
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
LOADER = importlib.machinery.SourceFileLoader("agent_router", str(HERE / "agent-router"))  # It has no .py in its name.
ROUTER = importlib.util.module_from_spec(importlib.util.spec_from_loader("agent_router", LOADER))
LOADER.exec_module(ROUTER)
HOME = Path.home()
LIB = HOME / ".local/lib/ithaca"
BIN = HOME / ".local/bin"
OWN = HOME / ".local/state/ithaca"  # Backups, and the values that --off puts back.
MODELS = HOME / ".local/share/models/ajax-9b"
ODYSSEUS = HOME / ".local/share/odysseus"
CONFIG = HOME / ".config/ajax-handoff.json"
KEY = HOME / ".config/ajax-model.key"
SERVICE = HOME / ".config/systemd/user/ajax-model.service"
CLAUDE = HOME / ".claude/settings.json"
T3 = HOME / ".t3/userdata/settings.json"
MODEL_URL = "http://127.0.0.1:8093"

PROGRAMS = ["agent-router", "ajax", "install.py", "gemini-settings.json", "ajax-model.service", "skills/ajax/SKILL.md"]
LINKS = {BIN / "agent-router": LIB / "agent-router", BIN / "t3-claude": LIB / "agent-router", BIN / "ajax": LIB / "ajax",
         BIN / "ithaca": LIB / "install.py", HOME / ".claude/skills/ajax": LIB / "skills/ajax"}
# T3's driver, and the program it starts. T3 looks at the file name of the last one.
GUARDED = {"codex": "codex", "githubCopilot": "copilot", "antigravity": "agy"}

LLAMA = "b13893"
LLAMA_FILES = {
    "x86_64": ("x64", "0ba17ab057d63f2b928c21187feef6230904ef82d754e447de207429a7ec3785"),
    "aarch64": ("arm64", "d301948b481a7bd38fd0692c428def87aac864ca4fc2e989e19d634728c189e4"),
}
MODEL_FILES = {
    "ajax-base-Q4_K_M.gguf": "0484bdb9ce47c5ffc3f2bdee86c1a7a6a91ae3b31a1563baf73d707160b63723",
    "ajax-adapter-f32.gguf": "9829109f27c7cd01a9ab11e3e9a1a4d8ed1b000d776d373aad05aec43428184f",
}
MODEL_SOURCE = "https://huggingface.co/pewdsiepie/Ajax-9B-GGUF/resolve/9b5d7f1e836ebf8c3d1061264aedfb482ced73ed/"
ODYSSEUS_VERSION = "1.0.8"
CONTEXT = 24576  # Tokens in one chat. This is what fits in 8 GB of graphics memory.
TITLES = {"instanceId": "claudeAgent", "model": "claude-haiku-5-5"}

COMMAND = f"{BIN}/agent-router hook"
# A hook that runs out of time lets the message through, so these are far above the router's own limits.
HOOKS = [("UserPromptSubmit", None, ROUTER.PROMPT_HOOK, 900), ("PreToolUse", "Read|WebSearch", COMMAND, 600),
         ("PreToolUse", "Bash", COMMAND, 300), ("PreToolUse", ROUTER.THREAD_READ, COMMAND, 30)]


def say(text):
    print(text, flush=True)


def stop(text):
    sys.exit(f"STOP: {text}")


def write(path, text, mode=None):
    """Never leaves half a file behind, and keeps secrets unreadable for others from the first moment."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path = path.resolve()  # A settings file can be a link into someone's dotfiles.
    mode = mode or (path.stat().st_mode & 0o777 if path.exists() else 0o644)
    new = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w") as file:
        file.write(text)
    new.chmod(mode)
    new.replace(path)


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else {}


def edit(path, change):
    """Keep a copy of a settings file, then change it."""
    data = read_json(path)
    change(data)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if path.exists():
        if path.read_text() == text:
            return
        backup(path)
    write(path, text)


def backup(path):
    folder = OWN / "backup"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    copy = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{path.parent.name}-{path.name}"
    write(copy, path.read_text(), 0o600)
    say(f"  copy of {path}: {copy}")


# --- Claude Code and T3 Code ----------------------------------------------------

def hooks(data, on):
    groups = data.setdefault("hooks", {})
    ours = {command for *_, command, _ in HOOKS}
    for event in list(groups):
        # Older versions had another text in the same command.
        groups[event] = [group for group in groups[event] if not any(
            hook.get("command") in ours or "/agent-router" in hook.get("command", "") for hook in group.get("hooks", []))]
    for event, matcher, command, timeout in HOOKS if on else []:
        group = {"hooks": [{"type": "command", "command": command, "timeout": timeout}]}
        groups.setdefault(event, []).append({"matcher": matcher, **group} if matcher else group)
    data["hooks"] = {event: groups for event, groups in groups.items() if groups}


def t3_program(driver, instance):
    """The stand-in for this model, None when there is nothing to guard, or a reason why it cannot be guarded."""
    if driver == "claudeAgent":
        return BIN / "t3-claude"
    if driver not in GUARDED:
        return None
    if instance.get("config", {}).get("setupMode") == "managed":
        return "T3 manages this Codex itself. Choose your own Codex in T3's settings, then run `ithaca` again"
    return LIB / "guard" / GUARDED[driver]


def t3_off(data, before):
    providers = data.get("providerInstances", {})
    for name, instance in list(providers.items()):
        config = instance.get("config", {})
        if Path(config.get("binaryPath", "")).name in ("t3-claude", *GUARDED.values()) and (
                config["binaryPath"] == str(BIN / "t3-claude") or Path(config["binaryPath"]).parent == LIB / "guard"):
            config.pop("binaryPath")
            if before.get("binaryPath", {}).get(name):
                config["binaryPath"] = before["binaryPath"][name]
            if not config:
                instance.pop("config")
    for name in before.get("added", []):
        providers.pop(name, None)
    if before.get("ajax"):
        providers["ajax"] = before["ajax"]
    if "titles" in before and data.get("textGenerationModelSelection") == TITLES:
        data.pop("textGenerationModelSelection")
        if before["titles"]:
            data["textGenerationModelSelection"] = before["titles"]


def t3_on(data, before):
    """Returns what was there before, so that --off can put it back."""
    earlier = before.get("added", [])
    t3_off(data, {**before, "added": [], "ajax": None})  # Keep these on a second run: the user may have changed their settings.
    providers = data.setdefault("providerInstances", {})
    added = [name for name in ("claudeAgent", "codex", "ajax") if name not in providers or name in earlier]
    program = str(BIN / "agent-router")
    theirs, ajax = before.get("ajax"), providers.get("ajax")
    if ajax and ajax.get("config", {}).get("commandPath") != program:
        theirs = theirs or dict(ajax)  # The user has another model with this name.
    before = {"added": added, "ajax": theirs, "titles": data.get("textGenerationModelSelection"),
              "binaryPath": {name: path for name, instance in providers.items()
                             if (path := instance.get("config", {}).get("binaryPath"))}}
    for name in ("claudeAgent", "codex"):
        providers.setdefault(name, {"driver": name})
    providers.setdefault("ajax", {"displayName": "Ajax", "enabled": True}).update(driver="acpRegistry", config={
        "source": "local", "commandPath": program, "commandArgs": ["acp"]})
    for instance in providers.values():
        stand_in = t3_program(instance.get("driver"), instance)
        if isinstance(stand_in, Path):
            instance.setdefault("config", {})["binaryPath"] = str(stand_in)
    # T3 sends the first message to this model for a title. Its default is Codex, which would see private chats.
    data["textGenerationModelSelection"] = dict(TITLES)
    return before


def unguarded(data):
    """(name, reason) of every model in T3 that Ithaca cannot keep out of a private chat."""
    for name, instance in data.get("providerInstances", {}).items():
        program = t3_program(instance.get("driver"), instance)
        if instance.get("enabled") is False or name == "ajax":
            continue
        if not isinstance(program, Path):
            yield name, program or "Ithaca has no stand-in for this one"
        elif instance.get("config", {}).get("binaryPath") != str(program):
            yield name, "added or changed later. Run `ithaca` again"


def wait_until_idle():
    """Three checks in a row, so the switch does not land between two turns."""
    path = f"file:{HOME}/.t3/userdata/statev2.sqlite?mode=ro"
    quiet = 0
    while quiet < 3:
        time.sleep(5)
        database = sqlite3.connect(path, uri=True, timeout=10)
        busy, = database.execute("select count(*) from orchestration_v2_projection_runs "
                                 "where completed_at is null").fetchone()
        database.close()
        quiet = 0 if busy else quiet + 1


def connect(on, when_idle):
    saved = OWN / "before.json"
    before = read_json(saved)
    if T3.exists():
        trial = read_json(T3)
        old = json.dumps(trial, sort_keys=True)
        t3_on(trial, before) if on else t3_off(trial, before)
        if when_idle and json.dumps(trial, sort_keys=True) != old:
            say("Waiting until no chat is running in T3, because the switch stops running turns ...")
            wait_until_idle()

        def change(data):
            if on:
                write(saved, json.dumps(t3_on(data, before)), 0o600)
            else:
                t3_off(data, before)
        edit(T3, change)
        if not on:
            saved.unlink(missing_ok=True)
    elif on:
        say("T3 Code is not here (no ~/.t3/userdata/settings.json). Open it once, then run `ithaca` again.")
    edit(CLAUDE, lambda data: hooks(data, on))


# --- programs, model and Odysseus -------------------------------------------------

def fetch(url, path, digest):
    """Download to a .part file, continue it after a break, and only keep it when the checksum is right."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    request = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
    say(f"  downloading {path.name} ...")
    try:
        with urllib.request.urlopen(request, timeout=60) as source, open(part, "ab" if have else "wb") as target:
            if have and source.status != 206:
                target.truncate(0)
            shutil.copyfileobj(source, target, 1 << 20)
    except urllib.error.HTTPError as error:
        if error.code != 416:  # 416: the part was complete already.
            stop(f"{url}: {error}")
    except OSError as error:
        stop(f"{url}: {error}. Run this again to continue the download")
    if checksum(part) != digest:
        part.unlink()
        stop(f"{path.name} has the wrong checksum, so it was thrown away. Run this again")
    part.replace(path)


def checksum(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def answers(url, headers={}):
    """The HTTP status, or None when nothing listens."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code
    except OSError:
        return None


def programs():
    """Each file is replaced in one step, so a running chat never meets half a program."""
    for name in PROGRAMS:
        if name.startswith("agent-router") or name in ("ajax", "install.py"):
            compile((HERE / name).read_text(), name, "exec")
    for name in PROGRAMS:
        if HERE != LIB:
            write(LIB / name, (HERE / name).read_text(), 0o755 if name in ("agent-router", "ajax", "install.py") else 0o644)
    guards = {LIB / "guard" / name: LIB / "agent-router" for name in GUARDED.values()}
    for link, target in {**LINKS, **guards}.items():
        if link.is_symlink() or not link.exists():
            link.parent.mkdir(parents=True, exist_ok=True)
            new = link.with_name(f".{link.name}.{secrets.token_hex(4)}")
            new.symlink_to(target)
            new.replace(link)
        else:
            stop(f"{link} exists and is not a link, so it may be yours. Move it away first")


def pick_device(listed, wanted):
    """(name for llama.cpp, memory in MiB) of the graphics card to use."""
    found = re.findall(r"^\s*(\w+\d+): (.+) \((\d+) MiB", listed, re.M)
    if wanted:
        found = [device for device in found if device[0] == wanted]
    # A chip inside the processor borrows normal memory and is slow, so it comes last.
    found.sort(key=lambda device: bool(re.search(
        r"llvmpipe|Intel\(R\) (UHD|Iris|Graphics|HD)|Radeon(\(TM\)|™)? (Graphics|Vega|\d{3}M)", device[1])))
    if not found:
        stop("no graphics card for the model. llama.cpp found:\n" + listed.strip())
    return found[0][0], int(found[0][2]), found[0][1]


def model(wanted):
    if answers(MODEL_URL + "/health") == 200 and not wanted:
        return say("Model server: runs already")
    server = HOME / f".local/opt/llama-{LLAMA}/llama-server"
    if not server.exists():
        if platform.machine() not in LLAMA_FILES:
            stop(f"there is no ready-made llama.cpp for {platform.machine()}")
        name, digest = LLAMA_FILES[platform.machine()]
        with tempfile.TemporaryDirectory(dir=make(HOME / ".local/opt")) as folder:
            archive = Path(folder) / "llama.tar.gz"
            fetch(f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA}/"
                  f"llama-{LLAMA}-bin-ubuntu-vulkan-{name}.tar.gz", archive, digest)
            with tarfile.open(archive) as packed:
                packed.extractall(Path(folder) / "out", filter="data")
            next((Path(folder) / "out").rglob("llama-server")).parent.replace(server.parent)
    listed = subprocess.run([server, "--list-devices"], capture_output=True, text=True, timeout=60)
    device, memory, name = pick_device(listed.stdout + listed.stderr, wanted)
    say(f"Graphics card: {name}, {memory} MiB ({device}). Choose another one with --device")
    if memory < 7500:
        say("  The model needs about 6 GB, so part of it will run on the processor, which is slow. Not tested")
    for file, digest in MODEL_FILES.items():
        if not (MODELS / file).exists():
            if shutil.disk_usage(make(MODELS)).free < 7_000_000_000:
                stop("the model needs 7 GB of free disk space")
            fetch(MODEL_SOURCE + file, MODELS / file, digest)
    if not KEY.exists():
        write(KEY, secrets.token_urlsafe(32), 0o600)
    text = (HERE / "ajax-model.service").read_text()
    text = text.replace("@DEVICE@", device).replace("@SERVER@", str(server).replace(str(HOME), "%h"))
    text = text.replace("@CONTEXT@", str(CONTEXT))
    if SERVICE.exists():
        backup(SERVICE)
    write(SERVICE, text if memory >= 7500 else text.replace(" -ngl 99", ""))
    systemctl("daemon-reload")
    systemctl("enable", "ajax-model.service")
    systemctl("restart", "ajax-model.service")
    wait_for(MODEL_URL + "/health", "the model server", "journalctl --user -u ajax-model")


def make(folder):
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def systemctl(*args):
    result = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)
    if result.returncode:
        stop(f"systemctl --user {' '.join(args)}: {result.stderr.strip()}")


def wait_for(url, what, log):
    for _ in range(150):
        if answers(url) == 200:
            return
        time.sleep(2)
    stop(f"{what} did not start. See: {log}")


def odysseus_url():
    return (os.environ.get("AJAX_URL") or read_json(CONFIG).get("url") or "http://127.0.0.1:7011").rstrip("/")


def odysseus():
    """Start a new Odysseus when there is none. Returns (name, password) of a new one."""
    url = odysseus_url()
    if answers(url + "/api/health") == 200:
        return say("Odysseus: runs already")
    if url != "http://127.0.0.1:7011":
        stop(f"no answer from your Odysseus at {url}. Start it first")
    if ODYSSEUS.exists():
        stop(f"{ODYSSEUS} exists, but Odysseus does not run. Start it there with: docker compose up -d")
    if subprocess.run(["docker", "compose", "version"], capture_output=True).returncode:
        stop("Odysseus needs Docker with the compose plugin")
    say("Odysseus: downloading and starting, this takes some minutes ...")
    subprocess.run(["git", "-c", "advice.detachedHead=false", "clone", "-q", "--depth", "1", "--branch", f"v{ODYSSEUS_VERSION}",
                    "https://github.com/odysseus-dev/odysseus", ODYSSEUS], check=True)
    password = secrets.token_urlsafe(18)
    # The host network lets Odysseus reach the model server, which listens on this PC only.
    write(ODYSSEUS / ".env", "COMPOSE_FILE=docker-compose.yml:docker/host-network.yml\n"
          f"ODYSSEUS_IMAGE=ghcr.io/odysseus-dev/odysseus:{ODYSSEUS_VERSION}\nAPP_BIND=127.0.0.1\nAPP_PORT=7011\n"
          f"ODYSSEUS_ADMIN_USER=admin\nODYSSEUS_ADMIN_PASSWORD={password}\nSEARXNG_SECRET={secrets.token_hex(32)}\n", 0o600)
    subprocess.run(["docker", "compose", "up", "-d"], cwd=ODYSSEUS, check=True)
    wait_for(url + "/api/health", "Odysseus", f"cd {ODYSSEUS} && docker compose logs")
    say(f"  your login is `admin`, with the password in {ODYSSEUS}/.env")
    return "admin", password


def token(login):
    """Connect Odysseus to the model, and make a token that can only chat."""
    if read_json(CONFIG).get("token"):
        return say("Token: there is one already")
    url = odysseus_url()
    if not login:
        if not sys.stdin.isatty():
            stop("run this in a terminal: it asks once for your Odysseus login, to make a token that can only chat")
        say(f"Your login for Odysseus at {url}. It is used once, to make a token that can only chat.")
        login = input("  Name: "), getpass.getpass("  Password: "), input("  Two-step code, if you use one: ")
    browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def post(path, data, form=False, method="POST"):
        body = urllib.parse.urlencode(data) if form else json.dumps(data)
        kind = "application/x-www-form-urlencoded" if form else "application/json"
        try:
            with browser.open(urllib.request.Request(url + path, body.encode(), {"Content-Type": kind}, method=method), timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            stop(f"Odysseus refused {path} ({error.code}): {error.read(300).decode(errors='replace')}")

    post("/api/auth/login", {"username": login[0], "password": login[1], "remember": False, "totp_code": "".join(login[2:])})
    if KEY.exists():
        endpoint = post("/api/model-endpoints", {"name": "Ajax", "base_url": MODEL_URL + "/v1", "api_key": KEY.read_text().strip(),
                                                 "container_local": "true", "pinned_models": "ajax-9b"}, form=True)
        default = {"default_endpoint_id": endpoint["id"], "default_model": "ajax-9b"}
        post("/api/auth/settings", default)
        # A token gets the personal default of its user, never the general one.
        post("/api/prefs", {"values": default}, method="PATCH")
        say("New chats in Odysseus now start with Ajax. You can choose another model in each chat")
        # Without the key it cannot ask the server, and would send more than fits.
        post("/api/model-customizations", {"endpoint_id": endpoint["id"], "model": "ajax-9b", "settings": {"num_ctx": CONTEXT}}, method="PUT")
    made = post("/api/tokens", {"name": "Ithaca", "scopes": "chat"}, form=True)
    write(CONFIG, json.dumps({"url": url, "token": made["token"]}) + "\n", 0o600)
    post("/api/auth/logout", {})


# --- what is wrong? ---------------------------------------------------------------

def listeners(port):
    """Addresses that accept connections on this port."""
    found = subprocess.run(["ss", "-Hltn", f"sport = :{port}"], capture_output=True, text=True).stdout
    return [line.split()[3].rsplit(":", 1)[0] for line in found.splitlines()]


def problems():
    """Every check is a real request or a real file, so this also finds what broke after the installation."""
    for link, target in LINKS.items():
        if link.resolve() != target:
            yield f"{link} does not lead to {target}"
    if answers(MODEL_URL + "/health") != 200:
        yield "the model server does not answer. See: systemctl --user status ajax-model"
    elif answers(MODEL_URL + "/v1/chat/completions") not in (401, 403):
        yield f"the model server at {MODEL_URL} takes questions without a key"
    url = odysseus_url()
    address = urllib.parse.urlsplit(url)
    for what, port in (("the model server", 8093), ("Odysseus", address.port or 80)):
        if address.hostname not in ("127.0.0.1", "localhost") and what == "Odysseus":
            yield f"Odysseus is on another PC ({address.hostname}), so private chats leave this one"
        elif open_to := [at for at in listeners(port) if at not in ("127.0.0.1", "[::1]")]:
            yield f"{what} listens on {', '.join(open_to)}, so other devices can reach it. It must be 127.0.0.1"
    bearer = {"Authorization": f"Bearer {read_json(CONFIG).get('token')}"}
    if answers(url + "/api/health") != 200:
        yield f"Odysseus does not answer at {url}"
    elif answers(url + "/api/default-chat") == 200:
        yield "Odysseus takes questions without a login"
    elif answers(url + "/api/default-chat", bearer) != 200:
        yield f"Odysseus refuses the token in {CONFIG}. Delete that file and run `ithaca` again"
    else:
        with urllib.request.urlopen(urllib.request.Request(url + "/api/default-chat", headers=bearer), timeout=10) as response:
            if not json.load(response).get("model"):
                yield "Odysseus has no default model. Choose Ajax in Odysseus, under Settings"
        for what in ("emails", "memory", "calendar/events", "documents", "todos", "cookbook/tasks"):
            if answers(f"{url}/api/codex/{what}", bearer) not in (401, 403, 404):
                yield f"the token can also read {what}. Make a new one in Odysseus with only the scope `chat`"
    for path in (CONFIG, KEY):
        if path.exists() and path.stat().st_mode & 0o077:
            yield f"other users can read {path}. Run: chmod 600 {path}"
    active = [(event, group.get("matcher"), hook.get("command"), hook.get("timeout"))
              for event, groups in read_json(CLAUDE).get("hooks", {}).items() for group in groups for hook in group.get("hooks", [])]
    if not set(HOOKS) <= set(active):
        yield "the hooks in Claude Code are missing or old. Run `ithaca` again"
    if T3.exists():
        data = read_json(T3)
        if data.get("textGenerationModelSelection", {}).get("instanceId") != "claudeAgent":
            yield "T3 lets another model than Claude make titles, and that model sees the first message of private chats"
        if "ajax" not in data.get("providerInstances", {}):
            yield "Ajax is not a model in T3. Run `ithaca` again"
        for name, reason in unguarded(data):
            yield f"{name} in T3 does not know private chats: {reason}"


def status():
    found = list(problems())
    for problem in found:
        say(f"- {problem}")
    say(f"{len(found)} to look at" if found else "Everything works")
    return 1 if found else 0


def uninstall():
    for link, target in LINKS.items():
        if link.is_symlink() and Path(os.readlink(link)) == target:
            link.unlink()
    if SERVICE.exists() and "Ithaca" in SERVICE.read_text():
        subprocess.run(["systemctl", "--user", "disable", "--now", "ajax-model.service"], capture_output=True)
        SERVICE.unlink()
        systemctl("daemon-reload")
    if LIB.exists():
        shutil.rmtree(LIB)
    say("Ithaca is gone. These stay, because they can hold your work. Delete them yourself if you want:")
    for path, what in ((MODELS, "the model, 6 GB"), (ODYSSEUS, "Odysseus with your chats. First: docker compose down"),
                       (HOME / f".local/opt/llama-{LLAMA}", "llama.cpp"), (CONFIG, "the token"), (KEY, "the key of the model"),
                       (ROUTER.STATE, "which chats are private"), (OWN, "copies of your settings")):
        if path.exists():
            say(f"  {path}  ({what})")


def main():
    parser = argparse.ArgumentParser(prog="ithaca", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--status", action="store_true", help="say what is wrong, change nothing")
    what.add_argument("--off", action="store_true", help="disconnect Claude Code and T3 Code, keep the rest")
    what.add_argument("--uninstall", action="store_true", help="--off, and remove the programs and the service")
    parser.add_argument("--when-idle", action="store_true", help="wait until no chat is running in T3, because the switch stops them")
    parser.add_argument("--device", help="graphics card for the model, as llama.cpp names it, such as Vulkan0")
    options = parser.parse_args()
    if options.status:
        return status()
    if options.off or options.uninstall:
        connect(False, options.when_idle)
        return uninstall() if options.uninstall else None
    if sys.platform != "linux" or sys.version_info < (3, 11):
        stop("Ithaca needs Linux and Python 3.11 or newer")
    if os.geteuid() == 0:
        stop("run this as yourself, not as root")
    for name in ("git", "ss", "systemctl", "claude"):
        if not shutil.which(name):
            stop(f"`{name}` is missing. Install it first")
    model(options.device)
    token(odysseus())
    programs()
    connect(True, options.when_idle)
    say("\nReady. What is left to look at:")
    return status()


if __name__ == "__main__":
    sys.exit(main())
