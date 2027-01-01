# agent-router

Starts the right model without being asked. One Python file, no dependencies.

| What happens | Who does it |
|---|---|
| A message starts with `private:` (or dictated: "Private, ...") | Ajax only, web off, for the whole chat |
| A plain question in a new chat | Ajax, and Claude takes over if Ajax fails |
| A message starts with `claude:` or `ajax:` | The one you name |
| Claude wants to read long text in full | Claude is pointed to `digest`: Ajax up to 40 KB, Gemini above that |
| Claude's first web search after a message | Ajax |
| `git commit` or `gh pr create` with 40 or more changed code lines | Copilot, or Codex for more than two code files |

Once Claude has worked in a chat, questions there stay with Claude. Messages from other agents and scripts always go to Claude.

## Parts

- `agent-router hook`: the hooks in `~/.claude/settings.json`.
- `t3-claude`: a link to the same file, set as the Claude program in T3 Code. T3 does not show a hook's answer, so this shows it. It also names private chats itself, because T3 sends the first message to a model for a title.
- `agent-router digest FILE "question"`: also works by hand.

## Privacy

If anything fails in a private chat, the message is blocked, not sent on. These limits remain:

- The mark must be there when you send the message, and only Claude chats have it. In T3, a Codex, Copilot or Gemini chat does not know it.
- Choosing another model inside a private chat hands it the history.
- Attachments are not read, and not sent either.
- The chat stays readable on this PC, in T3, Claude Code and Odysseus.

Digests, searches and second looks are not private: Gemini, GitHub and OpenAI see what they get. Text with a password or key in it is held back, but other personal data is not recognised.

## On, off, test

```bash
python install.py --when-idle   # on; waits until no Claude chat is running, because the switch stops running turns
python install.py --off --when-idle
python test_router.py
```
