"""The three LLM agents, run through CrewAI."""

from __future__ import annotations

from importlib.resources import files
from typing import TypeVar

import yaml
from pydantic import BaseModel

from .llm import LLMOutputError, build_llm, parse_json
from .models import SearchResult

M = TypeVar("M", bound=BaseModel)


def _config(name: str) -> dict:
    return yaml.safe_load(files("househack_crew").joinpath("config", name).read_text(encoding="utf-8"))


def format_results(results: list[SearchResult]) -> str:
    return "\n\n".join(f"[id {r.id}]\nTitle: {r.title}\nText: {r.snippet}\nURL: {r.url}" for r in results)


class HouseHackCrew:
    """Runs one agent at a time and returns validated data, whichever model is configured."""

    def __init__(self, llm_factory=build_llm, verbose: bool = False):
        self._agents = _config("agents.yaml")
        self._tasks = _config("tasks.yaml")
        self._llm_factory = llm_factory
        self._verbose = verbose

    def run(self, role: str, schema: type[M], **values: str) -> M:
        from crewai import Agent, Crew, Process, Task

        description = self._tasks[role]["description"]
        for key, value in values.items():
            description = description.replace(f"<<{key.upper()}>>", value)

        problem = ""
        for _ in range(2):  # one retry, telling the model what was wrong
            agent = Agent(
                **self._agents[role],
                llm=self._llm_factory(role),
                allow_delegation=False,
                memory=False,
                max_iter=3,
                verbose=self._verbose,
            )
            task = Task(
                description=description + problem, expected_output=self._tasks[role]["expected_output"], agent=agent
            )
            crew = Crew(agents=[agent], tasks=[task], process=Process.sequential, memory=False, verbose=self._verbose)
            reply = crew.kickoff().raw
            try:
                return parse_json(reply, schema)
            except LLMOutputError as e:
                problem = f"\n\nYour last reply could not be used ({e}). Return only the JSON object."
                error = e
        raise LLMOutputError(f"The {role} model did not return usable JSON after 2 tries: {error}")
