# To do

Status: Beta. The repository stays private until every item under "Security" is done.

## 1. Security (blocks going public)

Found in the first pass on 1 January 2027, not fixed yet:

- [ ] A private question is passed to `ajax` as a command line argument, so other local users can read it in the process list. Pass it through stdin.
- [ ] The prompt hook lets a message through when the router itself cannot start (missing file, no Python). A private message would then reach Claude. Make that case block, for `UserPromptSubmit` only.
- [ ] `on_read` puts a file name between single quotes in a suggested shell command. A name with a quote in it breaks out. Use `shlex.quote`.
- [ ] Codex runs with a read-only sandbox, which can still read files outside the project. A diff with planted instructions could make it read secrets and send them to OpenAI. Limit what it can read, or drop it.
- [ ] `.env*` is only looked for in the top folder of a project before Codex is chosen.
- [ ] `pending_diff` writes untracked files, secrets included, as objects into the real `.git`. Use a temporary object folder.

Three separate checks, each with its result written down here:

- [ ] Check 1, code: go through every place where text from a user, file, web page or model reaches a command, a file path, a log or another model.
- [ ] Check 2, attack it: planted instructions in a web page, a file, a diff and a file name; a private chat with Ajax stopped, Odysseus stopped, the hook killed and the disk state broken. Prove with stand-in models that nothing left the PC.
- [ ] Check 3, independent: a reviewer that did not write the code, on the final commit.

Also:

- [ ] Scan all files and the whole git history for keys, tokens, email addresses and personal paths.
- [ ] Odysseus and the model server listen on 127.0.0.1 only, need a token, and the token has only the `chat` scope. Let the installer verify it.
- [ ] Write `SECURITY.md`: what is protected, what is not, and how to report a problem.

## 2. Full integration of T3 Code and Odysseus

- [ ] Find out which extension points T3 Code really has, and choose the smallest one that makes Ajax a model you can pick in T3.
- [ ] `private:` works in every T3 chat, not only in Claude chats. Where that is impossible, warn before anything is sent.
- [ ] One conversation: a T3 chat and its Odysseus chat have the same name and link to each other.
- [ ] Carry a chat on from Ajax to Claude, and start Claude work from something Ajax found, without copying text. Private chats never move by themselves.
- [ ] Show in T3 who answered and what Ajax is doing while it works.
- [ ] Images: test the picture module of Ajax on 8 GB. Until it fits, questions with an image go to Claude, except in private chats.
- [ ] Ajax gets busy or is asleep: queue or hand over quickly, with a clear message.

## 3. Setup

- [ ] One `install` command: checks, model download with checksum, service, Odysseus, token, hooks, T3 settings. Backs up what it changes.
- [ ] `--off` and uninstall that restore everything, and a `status` command that says what is wrong.
- [ ] No fixed choices of the author's PC (`Vulkan1`, llama.cpp path, 8 GB).
- [ ] Test on a clean account.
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
