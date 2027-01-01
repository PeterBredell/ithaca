# To do

Status: Beta. The repository stays private until every item under "Security" is done.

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

Also:

- [x] All files and the whole history scanned for keys, tokens, addresses and personal paths: none. The only address is GitHub's no-reply address of the author.
- [x] Everything listens on 127.0.0.1 and needs a login or key. The token gets 403 for email, memory, calendar, documents, tasks and settings. `ithaca --status` checks this.
- [x] `SECURITY.md`: what is protected, what is not, and how to report a problem.

## 2. Full integration of T3 Code and Odysseus

- [ ] Find out which extension points T3 Code really has, and choose the smallest one that makes Ajax a model you can pick in T3.
- [ ] `private:` works in every T3 chat, not only in Claude chats. Where that is impossible, warn before anything is sent.
- [ ] One conversation: a T3 chat and its Odysseus chat have the same name and link to each other.
- [ ] Carry a chat on from Ajax to Claude, and start Claude work from something Ajax found, without copying text. Private chats never move by themselves.
- [ ] Show in T3 who answered and what Ajax is doing while it works.
- [ ] Images: test the picture module of Ajax on 8 GB. Until it fits, questions with an image go to Claude, except in private chats.
- [ ] Ajax gets busy or is asleep: queue or hand over quickly, with a clear message.

## 3. Setup

- [x] One `install` command: `python install.py` does the checks, the model with its checksum, the service, Odysseus, a token that can only chat, the hooks and the T3 settings. It first copies what it changes to `~/.local/state/ithaca/backup`.
- [x] `ithaca --off`, `--uninstall` and `--status`. Uninstall leaves the model, Odysseus and the settings copies, and names them. An unknown option is refused, and `--help` only shows help.
- [x] No fixed choices of the author's PC: it asks llama.cpp for the graphics cards and takes the real one with the most memory, or the processor when there is less than 7.5 GB. `--device` overrules it.
- [x] Tested on a clean account in an empty Linux container: install twice, a private question, the hook, status, uninstall. This found that a fresh Odysseus had no default model for the token, now fixed. The model server and `systemctl` were stand-ins there. The real model part was tested in an empty home folder on a real PC.
- [ ] Point `agent-setup` and `ajax-handoff` here, so the code exists once.

## 4. Prove it

- [ ] Type a plain question, a private one and a hand-over to Claude in T3 itself.
- [ ] Codex as second look, live.
- [ ] Measure cost and time with and without Ithaca. Publish only measured numbers.

## 5. Launch

- [ ] README with setup, a demo and honest limits. Keep the word Beta in the title.
- [ ] Promotional video with real screens and no private data.
- [ ] Make the repository public, tag `v0.1.0-beta`.
- [ ] Tweet text with the video and the link. Posting is up to the owner.

## Decisions

- When Claude declines something, the user hears what and why, and is asked whether to continue. There is no automatic pass to another model.
- A private chat is marked by the user and stays on this PC. If something fails, it blocks.
