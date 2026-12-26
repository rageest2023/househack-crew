# Prompts for AI assistants

Use these if you would rather paste a prompt than run code. Each assistant searches the web itself.

| Assistant | Prompt |
|---|---|
| Claude (including the features once called Cowork) | [claude.md](claude.md) |
| ChatGPT Work | [chatgpt-work.md](chatgpt-work.md) |
| Gemini Agent | [gemini-agent.md](gemini-agent.md) |
| Anything else that can browse and calculate | [core.md](core.md) |

The rules and formulas match the Python code. The difference is who applies them. In the code, Python does the maths and
checks each listing against its source. With a prompt, the assistant does both, so check its results more closely.

The prompts are written from each product's published features. They have not been run in all three products yet.

To change them, edit `core.md`, then run `python prompts/build.py`.
