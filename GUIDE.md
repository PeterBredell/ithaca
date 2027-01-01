# Daily use

You keep working in T3 Code as before. Ithaca decides who answers, and every answer that did not come from Claude says so at the end.

## What you type

| You type | Who answers | Goes to the cloud? |
|---|---|---|
| `Why is the sky blue?` in a new chat | Ajax, on your PC | Only its web search |
| `Fix the login bug in this project` | Claude | Yes |
| `ajax: ...` | Ajax, whatever the question is | Only its web search |
| `claude: ...` | Claude, whatever the question is | Yes |
| `private: ...` | Ajax, for the whole chat | No, and the web is off |
| `claude: ...` in a private chat | Claude, for this one message | Only this message |
| `claude with chat: ...` in a private chat | Claude, for this one message | This message and the last 10 answers of Ajax, with your questions |
| A question with a picture | Claude | Yes. With `ajax:` or in a private chat the picture is not read |

A comma works too (`private, ...`), and so does a dictated "private colon". Only the names that send something out of a private chat need a real colon, typed or dictated.

## When is a question plain?

All of these must be true. If you are not sure, start with `ajax:` or `claude:`.

- It starts with a question word or ends with `?`, has at least three words and at most 400 characters.
- It does not point at your own work: no "my", "this project", "file", "branch", "bug", "can you", "should I", no path and no code.
- In a new chat it has no "this", "these", "it" or "here", because a local model cannot know what you mean.
- Claude has not answered in this chat yet. After that, questions stay with Claude.
- It is not about suicide or self-harm. Those go to Claude.

In a chat where Ajax answered, a short follow-up such as "and at noon?" stays with Ajax.

Not happy with an answer of Ajax? Type `claude: check this`. Claude gets the question and the answer, marked as unchecked.

## A private chat

1. Start a **new** chat and begin the first message with `private:`. What you sent before the mark is gone already.
2. Go on without the mark. The whole chat stays private.
3. Picking another model is not enough. Without its name in front of your message you get the reason instead of an answer, and nothing is sent.

### Ask another model in a private chat

Pick the model in T3 and start the message with its name: `claude:`, `codex:`, `copilot:` or `gemini:` (for Antigravity).

- Only that message goes, with the pictures you add to it. The model does not get what you said before, so write down what it needs to know.
- `claude with chat: ...` also sends the last 10 questions that Ajax answered, with the answers. This works for the other names too.
- The model remembers what you sent it, and it can use its tools for that message.
- The next message without a name stays on this PC again.
- After a switch T3 can put the whole chat in front of your first message. Ithaca then sends nothing and asks you to send the message once more.

If Ajax is down, a private message is blocked. It is never passed on. Read [SECURITY.md](SECURITY.md) for what is not covered.

## Ajax as a model

Pick **Ajax** in T3's model list when you want a whole chat with it and want to see its steps. The link under an answer opens the same chat in Odysseus, where it is called `T3: <title>`. You can go on there, but messages you type in Odysseus do not come back to T3, and Odysseus's own settings apply.

Switch from Ajax to Claude in the same chat and Claude gets what was said, unless the chat is private.

## What happens by itself while Claude works

- **Long text.** Claude wants to read a text file of 30 KB or more in full. It is told to ask a cheaper model instead: Ajax up to 40 KB, Gemini above that. Quotes are checked against the file.
- **Web.** The first search after each of your messages goes to Ajax.
- **Commit or pull request.** With 40 or more changed lines of code, Copilot looks at the diff first, or Codex when more than two code files changed. Claude gets the remarks and decides.

If a helper is missing or at its limit, Claude does the work itself.

## By hand

```sh
ajax "question"                          # ask from the terminal
ajax -f notes.txt "What was decided?"    # with a text
agent-router digest build.log "Why did it fail?"
ithaca --status                          # start here when something is wrong
ithaca --off                             # Claude Code and T3 as they were
ithaca --when-idle                       # on again, when no T3 chat is running
```

`ithaca --off` also takes the guard away from private chats. Do not go on in an old private chat while it is off.

## When something is wrong

| You see | Do this |
|---|---|
| An answer takes 15 to 50 seconds | Normal for Ajax: it searches the web first. Use `claude:` if you are in a hurry. |
| "Ajax is busy" | It answers one question at a time. Claude took over. |
| A private message is blocked | Run `ithaca --status`. It names the part that is down. |
| Claude answers a plain question | It did not match the rules above. Use `ajax:`. |
