# HouseHack Crew

HouseHack Crew looks for 2-4 unit homes that a buyer could purchase with a 3.5% down FHA loan, living in one unit and renting out the rest. It searches the web, checks each listing against its source, runs the loan and rent numbers, and writes a ranked report.

It works with Claude, OpenAI, Gemini, local models through Ollama, or any OpenAI-compatible server. You choose with one setting.

**Prefer not to run code?** Paste a [ready-made prompt](prompts/) into Claude, ChatGPT Work or Gemini Agent.

> Reports are unverified leads, not financial, legal or real estate advice. Confirm everything with a licensed agent and lender.

## Try it without any keys

You need Python 3.10 to 3.13.

```bash
git clone https://github.com/rageest2023/househack-crew.git
cd househack-crew
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .

househack demo                                               # report from made-up homes
househack calc --price 560000 --beds 1,1,1,1 --state DC      # one property
```

If `python3 --version` shows 3.9 or older, which is common on a Mac, [install uv](https://docs.astral.sh/uv/getting-started/installation/) and replace the three setup lines with:

```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -e .
```

See a [sample report](examples/sample-report.md).

## Run a real scan

1. Copy the settings files, then edit both:

   ```bash
   cp .env.example .env && chmod 600 .env
   cp config/buyer.example.yaml config/buyer.yaml
   ```

   `.env` needs a model, that provider's API key, and a [Serper](https://serper.dev) search key. `buyer.yaml` holds your rent, cash and price range. Git ignores both.

2. Test your model on made-up listings. This makes about three short API calls.

   ```bash
   househack check-llm
   ```

3. Scan, then read the report in `output/` or in a browser:

   ```bash
   househack scan
   househack dashboard        # http://127.0.0.1:8501
   ```

A scan makes 3 searches for each area, up to 2 for each researched home, and one model call for every 8 useful results.

## Choose a model

Set `LLM_MODEL` in `.env` to `provider/model-id`.

| Provider | Example | Also set |
|---|---|---|
| Anthropic | `anthropic/claude-sonnet-5-6` | `ANTHROPIC_API_KEY` |
| OpenAI | `openai/gpt-6-luna` | `OPENAI_API_KEY` |
| Google | `gemini/gemini-3.8-flash` | `GEMINI_API_KEY` |
| Ollama | `ollama/llama3.1:8b` | `LLM_BASE_URL` if it is not on this computer |
| OpenRouter | `openrouter/vendor/model` | `OPENROUTER_API_KEY` |
| Any OpenAI-compatible server | `custom/model-name` | `LLM_BASE_URL`, `LLM_API_KEY` |
| Azure, Bedrock, Groq, Mistral and others | See the [CrewAI docs](https://docs.crewai.com/en/concepts/llms) | `pip install -e ".[azure]"`, `".[bedrock]"` or `".[litellm]"` |

Model names change often, so check your provider's current list. To use a different model for one step, set `LLM_MODEL_EXTRACTOR`, `LLM_MODEL_RESEARCHER` or `LLM_MODEL_WRITER`.

**What has been tested**

| | Connection and format | Quality with the live model |
|---|---|---|
| Anthropic, OpenAI, Gemini | Automated tests | Not yet run |
| Ollama, OpenRouter, custom server | Automated tests | Not yet run |
| Azure, Bedrock, LiteLLM providers | Not tested | Not yet run |

The automated tests send the real prompts to a local stand-in for each provider's API. Run `househack check-llm` to test a live model.

## How it works

```mermaid
flowchart LR
    S[Web search] --> X[Extractor<br/>LLM]
    X --> V{Verify against<br/>the source}
    V -->|not in source| R[Rejected]
    V -->|facts missing| M[Listed, not scored]
    V -->|confirmed| F[FHA maths<br/>and score]
    F --> N[Researcher<br/>LLM]
    N --> W[Writer<br/>LLM]
    W --> D[Report, dashboard<br/>and alerts]
```

LLMs read and write. Python does everything that has a right answer: checking facts, maths, scores and recommendations. That is why the model can be swapped. [Read more about the design](docs/ARCHITECTURE.md).

## Use it for another city

Copy `config/markets/TEMPLATE.yaml`, fill in local rents, tax rates and rules, then run `househack scan --market your-market`. No Python changes are needed.

The rents in the DC/MD example are planning estimates. Replace them with local comps before you rely on a result.

## Limits

- It reads search snippets, not listing pages. Real estate sites block automated visits, and this project does not try to get around that. Snippets can be days old, so a home may already be sold.
- If one snippet mentions several homes, the price can be matched to the wrong one. Always open the listing.
- FHA rules are simplified. A lender decides whether you qualify.

## More

- [Run it on a server every day](docs/DEPLOYMENT.md)
- [What QA found in the first version](docs/QA.md)

Run the tests with `pip install -e ".[dev]"`, then `pytest`.

[MIT License](LICENSE)
