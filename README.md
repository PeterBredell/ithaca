# Ithaca (Beta)

One workflow for [T3 Code](https://github.com/pingdotgg/t3code) and [Odysseus](https://github.com/odysseus-dev/odysseus). Ask in one place, and the right model answers: a local one for plain questions and private chats, Claude for the real work, and Gemini, Copilot or Codex for long text and second looks.

**Beta:** it works on the author's own Linux PC. Setup still takes manual steps, and things will change. See [TODO.md](TODO.md).

- [ROUTER.md](ROUTER.md): what goes where, privacy and its limits, on and off.
- [skills/ajax/SKILL.md](skills/ajax/SKILL.md): the `ajax` command that sends one errand to Odysseus.

This is an unofficial project. It is not connected to T3 Code, Odysseus, PewDiePie or Anthropic.

## Tests

```sh
python test_router.py && python -m unittest test_ajax
```

MIT licensed.
