# agent-router

Starts the right model without being asked. One Python file, no dependencies. This page explains how it works; [GUIDE.md](GUIDE.md) explains how to use it.

| What happens | Who does it |
|---|---|
| A message starts with `private:` (or dictated: "Private, ...") | Ajax only, web off, for the whole chat |
| In a private chat, a message starts with the name of the model you picked (`claude:`, `codex:`, `copilot:`, `gemini:`) | That model, for this one message |
| A plain question in a new chat | Ajax, and Claude takes over if Ajax fails |
| A message starts with `claude:` or `ajax:` | The one you name |
| Claude wants to read long text in full | Claude is pointed to `digest`: Ajax up to 40 KB, Gemini above that |
| Claude's first web search after a message | Ajax |
| `git commit` or `gh pr create` with 40 or more changed code lines | Copilot, or Codex for more than two code files |

Once Claude has worked in a chat, questions there stay with Claude. Messages from other agents and scripts always go to Claude.

## Parts

- `agent-router hook`: the hooks in `~/.claude/settings.json`.
- `t3-claude`: a link to the same file, set as the Claude program in T3 Code. T3 does not show a hook's answer, so this shows it. It also names private chats itself, because T3 sends the first message to a model for a title.
- `codex`, `copilot` and `agy` in `~/.local/lib/ithaca/guard`: the same file again, set as the programs for Codex, Copilot and Antigravity in T3. They pass everything through, except a message that belongs to a private chat and does not start with the name of that model.
- `agent-router acp`: Ajax as a model you can pick in T3, with its steps shown while it works and a link to the chat in Odysseus.
- `agent-router digest FILE "question"`: also works by hand.

## One chat in two places

- A T3 chat with Ajax has one chat in Odysseus, named `T3: <title>`. Each answer links to it. T3 has no links to a chat, so Odysseus can only show the name.
- Switch from Ajax to Claude in T3, or start a message with `claude:`, and Claude gets what was said. In a private chat Claude gets only that message, or also Ajax's last answers with `claude with chat:`.
- Switch from another model to Ajax and it gets the last part. The web stays off in that chat, because a search could carry your work out.
- Ajax answers one question at a time. When it is busy for more than a moment, Claude takes over and says so. A private question waits for its turn.
- Ajax does not see pictures. Its picture module does not fit next to the model on an 8 GB card. On the processor it works, but one small picture took 19 seconds. Questions with a picture go to Claude; in a private chat you are told that it was not read.

## Privacy

If anything fails in a private chat, the message is blocked, not sent on. [SECURITY.md](SECURITY.md) says exactly what is promised and what is not. In short: the mark must be there when you send the message, and only Claude, Codex, Copilot, Antigravity and Ajax know it in T3.

Digests, searches and second looks are not private: Gemini, GitHub and OpenAI see what they get. Text with a password or key in it is held back, but other personal data is not recognised. In a private chat they are off: when you ask Claude something there, no second model helps.

## On, off, status

```bash
ithaca --when-idle   # on; waits until no T3 chat is running, because the switch stops them
ithaca --status      # what is wrong?
ithaca --off         # disconnects Claude Code and T3 Code, keeps the rest
ithaca --uninstall   # also removes the programs and the service
```
