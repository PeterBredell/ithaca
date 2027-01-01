# Security

Ithaca is a Beta by one person. Please report a problem privately: on GitHub, open **Security → Report a vulnerability**. Do not put it in a public issue.

## What a private chat promises

A chat is private when a message starts with `private:`. From then on:

- Every message goes to Ajax on this PC. The web is off.
- Claude, Codex, Copilot and Antigravity refuse the chat in T3 Code, also when you switch the model halfway, copy the thread, or open it in Claude Code outside T3.
- If anything fails (Ajax or Odysseus is down, the hook is killed, its files are broken), the message is blocked. It is never passed on.
- `ajax --private` refuses when Odysseus is on another computer, when the chat's model is, or when the chat is so long that Odysseus would summarise it with a model of its own choice. It switches off Odysseus's learning for that chat.

## What it does not promise

- **The mark has to be there when you send the message.** What you sent before it is gone already.
- **Models without a stand-in** in T3 (Cursor, Pi, OpenCode and others) do not know private chats. `ithaca --status` names the ones you have.
- **Other tools of a model.** Claude may not open a private T3 thread, but T3's thread list and search still show titles and short pieces of text. A model with a shell can read any file you can, so also T3's own database.
- **Ithaca switched off.** After `ithaca --off` or `--uninstall` nothing guards your old private chats any more. The next message there goes to the model you picked, with the conversation.
- **Typing in Odysseus itself.** There its own settings apply: the model you choose, webhooks, memory.
- **Fallback models in Odysseus.** They are off by default. If you switch them on and the local model fails, Odysseus may ask a cloud model. Ithaca sees that only afterwards, and then says so instead of giving the answer.
- **Your PC.** Chats stay readable in T3, Claude Code and Odysseus for anyone who can read your files. They are not encrypted.
- Pictures in a private chat are not read, and not sent.

Everything that is not private can leave this PC: long texts go to Gemini, diffs to GitHub Copilot or OpenAI Codex, web searches to search engines. Text with something that looks like a key or password is held back, but names, addresses and other personal data are not recognised.

## Planted instructions

A web page, file or diff can contain orders for the model that reads it.

- Ajax has no shell, files, email, calendar or memory when Ithaca asks it something. With a file, the web is off too, unless you add `--web`. Nothing it reads is stored as a memory.
- Copilot and Codex get the diff as text, in an empty folder, without a shell or file tools. Gemini may use no tools.
- A planted order can still make an answer wrong, or make a reviewer say that all is fine. Treat these answers as hints.

## Keys and ports

- Odysseus (7011), its search engine and database (8080, 8100) and the model (8093) listen on `127.0.0.1` only. Odysseus and the model ask for a key.
- Ithaca's token for Odysseus has only the `chat` scope. It cannot read email, memory, calendar or documents, or change settings. It can read, rename and delete your Odysseus chats.
- The token and the model key are in `~/.config`, readable for you only. The installer checks all this, and `ithaca --status` checks it again.
- llama.cpp and the model are pinned to one version and checked with SHA-256. Odysseus is pinned to a version tag.

## How it was checked

See [TODO.md](TODO.md) for the three checks and their results. None of them was a professional audit.
