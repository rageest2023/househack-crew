"""Rebuild the prompt for each assistant from core.md. Run: python prompts/build.py"""

from pathlib import Path

HERE = Path(__file__).parent

TARGETS = {
    "claude.md": (
        "Claude",
        """\
**Use it in:** the Claude app on the web, desktop or phone. The features once called Claude Cowork are now part of
Claude.

**Set up**

1. Start a new chat. If you want Claude to use Chrome or save to a folder on your computer, use the desktop app.
2. Connect Zillow if it is offered to you, so Claude can search current listings without scraping.
3. Fill in the brackets, then paste everything below the line.

**To repeat it:** after a good first run, ask Claude to make it a scheduled task. A task that uses Chrome or a folder on
your computer needs that computer awake, with the desktop app open.""",
        "Also save the results as a spreadsheet, with formulas for each calculation so I can change the rent or rate.",
    ),
    "chatgpt-work.md": (
        "ChatGPT Work",
        """\
**Use it in:** ChatGPT, with Work selected instead of Chat.

**Set up**

1. Start a new Work task.
2. Connect a home search app such as Zillow, Redfin or Realtor.com if it is offered to you. Type `@` and its name to
   point ChatGPT to it.
3. Fill in the brackets, then paste everything below the line.

**To repeat it:** after a good first run, ask ChatGPT to make it a scheduled task.""",
        "Also save the results as a spreadsheet, with formulas for each calculation so I can change the rent or rate.",
    ),
    "gemini-agent.md": (
        "Gemini Agent",
        """\
**Use it in:** the Gemini app. Open the side panel and choose Agent. As of December 2026 it is available in the US,
Canada, Australia and South Korea.

**Set up**

1. Open Agent.
2. Fill in the brackets, then paste everything below the line.
3. Watch the first run. Gemini Agent can make calls and purchases, and this task needs neither, so decline if it asks.

**To repeat it:** after a good first run, ask it to run the task on a schedule.""",
        "Also save the results as a Google Sheet, with formulas for each calculation so I can change the rent or rate. "
        "Do not use my email, calendar, contacts or saved passwords, and do not call anyone.",
    ),
}


def render(name: str) -> str:
    title, setup, extra = TARGETS[name]
    core = (HERE / "core.md").read_text(encoding="utf-8").strip()
    return f"# House hack prompt for {title}\n\n{setup}\n\n---\n\n{core}\n\n{extra}\n"


if __name__ == "__main__":
    for target in TARGETS:
        (HERE / target).write_text(render(target), encoding="utf-8")
        print(f"Wrote {target}")
