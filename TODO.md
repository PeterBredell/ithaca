# To do

Status: Beta, launched on 2 January 2027. Every security item is done.

## 1. Security (blocks going public)

Found in the first pass on 1 January 2027. All fixed, each with a test:

- [x] A private question was passed to `ajax` as an argument, so the process list showed it. It now goes through stdin.
- [x] The prompt hook let a message through when the router could not start. It now blocks when the router is missing, broken or killed.
- [x] `on_read` put a file name between single quotes in a suggested command. It now uses `shlex.quote`.
- [x] Codex could read files outside the project. It now gets the diff as text in an empty folder, without a shell or file tools.
- [x] `.env*` was only looked for in the top folder. Nothing but the diff of code files is sent now, and a diff with a key in it is held back.
- [x] `pending_diff` wrote untracked files into the real `.git`. It now uses a temporary object folder.

Found later, also fixed with a test:

- [x] Odysseus's own settings could carry a private chat away: a remote address, a cloud model as the default, memory and summaries made by another model, a proxy from the environment. `ajax --private` refuses or switches off each of these.
- [x] A page or file could plant a "memory" in Odysseus that returns in later chats. Nothing from `ajax` is remembered now.
- [x] A private chat in T3 could be continued with Codex, Copilot or Antigravity. Each has a stand-in that refuses it.

Three separate checks:

- [x] Check 1, code: every place in `agent-router` and `ajax` where text from a user, file, page or model reaches a command, a path, a log or another model was read. It gave the three later findings above.
- [x] Check 2, attack. With stand-ins that write down all they get, a private message in nine situations: Odysseus stopped, Odysseus on another PC, `ajax` missing, its settings broken, the router missing, the hook killed in two ways, the state folder read-only or replaced by a file. All nine blocked, nothing reached another model. Live: a file with orders to open a web address, search and run a command (Ajax did none of it), and a diff with orders to read a file and write another (Codex did neither, and still found both real bugs).
- [x] Check 3, independent: Codex, which did not write the code, reviewed commit `f68ce0c`. One finding: a password inside a database address (`postgresql://name:password@host`) in a diff was not recognised and went to the second look. Fixed with a test, together with `Bearer` keys and the keys of GitLab and Hugging Face.

The three checks again, on the final code:

- [x] Check 1: the changes since the first round were read again. Nothing found.
- [x] Check 2: the same nine situations, all blocked, nothing leaked. New and live in T3: a private chat that is switched to Codex halfway shows the reason, and nothing is sent.
- [x] Check 3: Codex reviewed commit `a2c2545`. One minor finding, not about privacy: `--off` did not give back a model of your own that is called `ajax`. Fixed with a test. All 76 tests pass.

Also:

- [x] All files and the whole history scanned for keys, tokens, addresses and personal paths: none. The only address is GitHub's no-reply address of the author.
- [x] Everything listens on 127.0.0.1 and needs a login or key. The token gets 403 for email, memory, calendar, documents, tasks and settings. `ithaca --status` checks this.
- [x] `SECURITY.md`: what is protected, what is not, and how to report a problem.

## 2. Full integration of T3 Code and Odysseus

- [x] Find out which extension points T3 Code really has, and choose the smallest one that makes Ajax a model you can pick in T3. T3 can start any program that speaks the Agent Client Protocol. `agent-router acp` does, and Ajax is in T3's model list. Live: it answered in T3. That test found that T3's own instructions ended up in the question, now fixed with a test.
- [x] `private:` works in every T3 chat, not only in Claude chats. Where that is impossible, warn before anything is sent. Live: a Claude chat was answered by Ajax; Codex, Copilot and Gemini chats got the reason as the answer, also on the next message, and nothing was sent. A model of another kind that you add to T3 yourself is not covered, `SECURITY.md` says so.
- [x] One conversation: a T3 chat and its Odysseus chat have the same name and link to each other. Each answer links to the Odysseus chat, and that chat gets the name `T3: <title>`. T3 has no address for a chat, so Odysseus shows only the name.
- [x] Carry a chat on from Ajax to Claude, and start Claude work from something Ajax found, without copying text. Private chats never move by themselves. Live: switched a chat from Ajax to Claude in T3, and Claude knew the question and who had answered. `claude:` does the same inside a Claude chat.
- [x] Show in T3 who answered and what Ajax is doing while it works. Every answer ends with who gave it, and each search or step is shown when Ajax is the chosen model. In a Claude chat T3 shows only the answer at the end, because a hook cannot show steps.
- [x] Images: test the picture module of Ajax on 8 GB. Until it fits, questions with an image go to Claude, except in private chats. It does not fit: the card runs out of memory. On the processor one small picture took 19 seconds. So pictures go to Claude, and a private chat says that the picture was not read.
- [x] Ajax gets busy or is asleep: queue or hand over quickly, with a clear message. Busy for more than 10 seconds: Claude takes over and says so. A private question waits for its turn. The model server starts with the PC and stays loaded, so there is no sleep.

## 3. Setup

- [x] One `install` command: `python install.py` does the checks, the model with its checksum, the service, Odysseus, a token that can only chat, the hooks and the T3 settings. It first copies what it changes to `~/.local/state/ithaca/backup`.
- [x] `ithaca --off`, `--uninstall` and `--status`. Uninstall leaves the model, Odysseus and the settings copies, and names them. An unknown option is refused, and `--help` only shows help.
- [x] No fixed choices of the author's PC: it asks llama.cpp for the graphics cards and takes the real one with the most memory, or the processor when there is less than 7.5 GB. `--device` overrules it.
- [x] Tested on a clean account in an empty Linux container: install twice, a private question, the hook, status, uninstall. This found that a fresh Odysseus had no default model for the token, now fixed. The model server and `systemctl` were stand-ins there. The real model part was tested in an empty home folder on a real PC.
- [x] `agent-setup` uses this installer.
- [x] Point `ajax-handoff` here, so the code exists once. Its README leads to this repository, and it is archived.

## 4. Prove it

- [x] Type a plain question, a private one and a hand-over to Claude in T3 itself. Claude in T3 got the switch and the private question live. The plain question was sent to T3's Claude program in the same form and with the same settings as T3 does, because messages from an agent carry a mark that sends them to Claude: Ajax answered, then `claude:` got Claude, who knew the answer. Later also typed for real in a separate T3 with made-up content: that is what the video shows.
- [x] Codex as second look, live. It found both planted bugs in 6 seconds and ignored the planted orders.
- [x] Measure cost and time with and without Ithaca. Publish only measured numbers. Cheaper but slower, see the table in `README.md`.

## 5. Launch

- [x] README with setup, a demo and honest limits. Keep the word Beta in the title.
- [x] Promotional video with real screens and no private data: `docs/ithaca-beta.mp4`, 38 seconds, no sound. The waits are cut, and the video says so.
- [x] A guide for daily use: `GUIDE.md`.
- [x] Make the repository public, tag `v0.1.0-beta`.
- [x] Private chats: one message to another model, by an explicit choice. Checked with the real Claude Code and a server that writes down all it gets: of a private chat with four other messages, none of their text was in the requests. Codex, Copilot and Antigravity: only with stand-ins, in the form T3 Code uses.
- [x] Tweet text with the video and the link. Posting is up to the owner.

## Decisions

- When Claude declines something, the user hears what and why, and is asked whether to continue. There is no automatic pass to another model.
- A private chat is marked by the user and stays on this PC. If something fails, it blocks. One message can go to another model when the user picks that model and starts the message with its name.
