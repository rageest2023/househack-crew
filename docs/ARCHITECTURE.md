# Architecture

## The main decision: LLMs do not produce facts or numbers

The first version used five LLM agents in a row. Each passed text to the next, so one invented address became a scored, financed and recommended home. Three agents remain. Two became ordinary code.

| Step | Done by | File |
|---|---|---|
| 1. Search each area | Python | `search.py` |
| 2. Copy listing facts out of the results | **LLM: extractor** | `crew.py`, `config/tasks.yaml` |
| 3. Check each fact against the result it came from | Python | `verify.py` |
| 4. Model the loan, rent and cash | Python | `finance.py` |
| 5. Look up walkability, transit and rents nearby | **LLM: researcher**, then checked by Python | `pipeline.py` |
| 6. Score and recommend | Python | `scoring.py` |
| 7. Explain the results in plain words | **LLM: writer**, then checked by Python | `pipeline.py` |

[CrewAI](https://docs.crewai.com) runs the three agents. `llm.py` is the only file that knows about providers.

## How facts are checked

- The address and price must appear in the search result the model cites. If not, the listing is rejected.
- The unit count, bedrooms and rent each need a word-for-word quote. If the quote is missing or says something else, the fact is dropped.
- A home whose unit count or location is not confirmed is listed, but not scored.
- Links come from the search result, never from the model.
- The city and state in the address decide the tax rate, rents and rules. The model does not.
- A written comment is removed if it contains a dollar amount or percentage that was not calculated.

This stops invented facts. It cannot tell whether a true-looking snippet is out of date.

## Why any model can work

- Agents return plain JSON text. Tool calling and provider-specific JSON modes are not used, because small models handle them poorly.
- Code fences, reasoning tags and extra text around the JSON are accepted. One retry tells the model what was wrong.
- No temperature is sent, because several current models reject it.
- A weaker model should miss more homes, not invent them.

## Security

- Web text is treated as untrusted. The agents have no tools, so an instruction hidden in a search result has nothing to act on.
- The dashboard listens on the local computer only. It refuses to start on a public address without a password of at least 12 characters.
- Report names must match a fixed date pattern, so a web address cannot reach other files.
- Starting a scan needs a form token, so another site cannot spend your API credits.
- CrewAI telemetry and tracing are off by default.

## Score

| Criterion | Points |
|---|---:|
| Rent coverage | 30 |
| Monthly savings | 20 |
| Cash needed | 20 |
| Price per unit | 15 |
| Walkability | 10 |
| Unit count | 5 |

Unknown criteria are left out, and the report shows how much of the score is based on known facts. A home that needs too much cash, costs more than renting, fails FHA's self-sufficiency test or exceeds the loan limit is marked SKIP, whatever its score.

Crime, schools and who lives in an area are not scored.
