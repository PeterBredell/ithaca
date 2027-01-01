# Ithaca (Beta)

One workflow for [T3 Code](https://github.com/pingdotgg/t3code) and [Odysseus](https://github.com/odysseus-dev/odysseus). You type in one place and the right model answers: a local one (Ajax) for plain questions and private chats, Claude for the real work, and Gemini, Copilot or Codex for long text and second looks.

[![Demo: a plain question and a private chat in T3 Code are answered by the local model](docs/demo.gif)](docs/ithaca-beta.mp4)

- **Ask in T3, answered on your PC.** A plain question in a new chat goes to Ajax. If Ajax fails, Claude takes over and says so.
- **`private:` keeps a chat on your PC.** Start a message with it, and every later message in that chat is answered by Ajax or blocked. Claude, Codex, Copilot and Antigravity refuse that chat, unless you start one message with their name: `claude: ...` sends that message and nothing else.
- **Ajax is a model in T3.** Pick it like any other, watch its steps, and open the same chat in Odysseus.
- **Cheap helpers for Claude.** Long files are read by Ajax or Gemini, and every quote is checked against the file. A larger diff gets a second look from Copilot or Codex before the commit.

**Beta:** built and used by one person on one Linux PC. Things will change and break.

## Install

You need:

- Linux with systemd, Python 3.11 or newer, git, and Docker with the compose plugin.
- [Claude Code](https://claude.com/claude-code), logged in. T3 Code is optional, but most of Ithaca is made for it.
- About 7 GB of free disk space for the model, and some for Odysseus. A graphics card with 8 GB makes Ajax fast. Without one it runs on the processor, slowly.

```sh
git clone https://github.com/PeterBredell/ithaca && cd ithaca
python3 install.py
```

It downloads llama.cpp and the [Ajax 9B model](https://huggingface.co/pewdsiepie/Ajax-9B-GGUF) (both checked with SHA-256), starts Odysseus if you have none, makes a token that can only chat, and connects Claude Code and T3 Code. It first copies every settings file it changes. Switching it on stops running T3 chats: use `--when-idle` to wait for a quiet moment.

```sh
ithaca --status      # what is wrong?
ithaca --off         # disconnect Claude Code and T3 Code
ithaca --uninstall   # also remove the programs and the service
```

Then read [GUIDE.md](GUIDE.md): what to type, and what happens by itself.

Gemini, Copilot and Codex are optional. Without them, Claude does that work itself.

## Measured: cheaper, but slower

Each case with Claude Opus 5.6 alone, and with Ithaca in front. One laptop with an 8 GB graphics card, 1 January 2027. The cost is what Claude Code reports at API prices, also when you have a subscription.

| | Claude alone | With Ithaca |
|---|---|---|
| 4 plain questions | $0.06 each, 2.5 to 3.6 s | $0 for Claude, 13 to 50 s |
| Cause of a failed build in a 36 KB log, 2 runs | $0.21 and $0.24, 4 s | $0.08 and $0.11, 56 and 58 s |
| The same in a 150 KB log, 2 runs | $0.06 and $0.82, 6 and 14 s | $0.09 and $0.10, 5 and 6 s |

All answers were right. On the long log, Claude alone once searched cleverly and once read everything. This is a small test, not a benchmark. Ajax takes most of its time to search the web.

## Limits

- Ajax is a 9B model. It can be wrong, it is slower than Claude, and it does not see pictures.
- It answers one question at a time.
- Plain questions are recognised by simple rules, made for English. Start with `ajax:` or `claude:` to choose yourself.
- Private means that the chat does not leave your PC. It is not encrypted there. Read [SECURITY.md](SECURITY.md) before you rely on it.
- Everything else can go to the cloud: Claude, Gemini, GitHub Copilot and OpenAI Codex see what they get.

## Documentation

- [GUIDE.md](GUIDE.md): daily use, what you type and what happens.
- [ROUTER.md](ROUTER.md): how it works inside.
- [SECURITY.md](SECURITY.md): what is private, what is not, and how to report a problem.
- [TODO.md](TODO.md): what was tested, with the results.

## Tests

```sh
python3 -m unittest
```

They use throwaway folders and no network.

MIT licensed. This is an unofficial project. It is not connected to or endorsed by T3 Code, Odysseus, PewDiePie, Anthropic, Google, GitHub or OpenAI.
