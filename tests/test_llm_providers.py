"""Send the real pipeline prompts through CrewAI to a local server that speaks each provider's API.

This proves that model selection, request format and reply handling work for each provider.
It does not measure how well a model does the job. `househack check-llm` does that.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from househack_crew.cli import main
from househack_crew.crew import HouseHackCrew, format_results
from househack_crew.demo import EXTRACTED, demo_search, fixture
from househack_crew.llm import LLMOutputError, build_llm, parse_json
from househack_crew.models import ExtractedListings
from househack_crew.settings import SettingsError

ROOT = Path(__file__).resolve().parents[1]
GOOD = "Here you go:\n```json\n" + json.dumps(EXTRACTED) + "\n```"


class FakeProvider(BaseHTTPRequestHandler):
    replies: list[str] = []
    seen: list[tuple[str, dict, dict]] = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/search":
            return self.reply({"organic": demo_search(body["q"])})
        self.seen.append((self.path, body, {k.lower(): v for k, v in self.headers.items()}))
        text = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if "messages" in self.path:
            out = {
                "id": "m",
                "type": "message",
                "role": "assistant",
                "model": "x",
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "content": [{"type": "text", "text": text}],
                "usage": {"input_tokens": 1, "output_tokens": 1},
            }
        elif "generateContent" in self.path:
            out = {
                "candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1, "totalTokenCount": 2},
            }
        else:
            out = {
                "id": "c",
                "object": "chat.completion",
                "created": 1,
                "model": "x",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        self.reply(out)

    def reply(self, out):
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def server(monkeypatch):
    s = ThreadingHTTPServer(("127.0.0.1", 0), FakeProvider)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    FakeProvider.replies, FakeProvider.seen = [GOOD], []
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()
    s.server_close()


PROVIDERS = {
    "anthropic/claude-sonnet-5-6": (lambda u: {"ANTHROPIC_API_KEY": "k", "ANTHROPIC_BASE_URL": u}, "/v1/messages"),
    "openai/gpt-6-luna": (lambda u: {"OPENAI_API_KEY": "k", "OPENAI_BASE_URL": f"{u}/v1"}, "/v1/chat/completions"),
    "gemini/gemini-3.8-flash": (lambda u: {"GEMINI_API_KEY": "k", "GOOGLE_GEMINI_BASE_URL": u}, "generateContent"),
    "ollama/llama3.1:8b": (lambda u: {"LLM_BASE_URL": u}, "/v1/chat/completions"),
    "openrouter/vendor/model": (
        lambda u: {"OPENROUTER_API_KEY": "k", "OPENROUTER_BASE_URL": f"{u}/v1"},
        "/v1/chat/completions",
    ),
    "custom/my-model": (lambda u: {"LLM_BASE_URL": f"{u}/v1", "LLM_API_KEY": "k"}, "/v1/chat/completions"),
}


def run():
    return HouseHackCrew().run("extractor", ExtractedListings, results=format_results(fixture()))


@pytest.mark.parametrize("model", PROVIDERS)
def test_each_provider_end_to_end(model, server, monkeypatch):
    env, path = PROVIDERS[model]
    monkeypatch.setenv("LLM_MODEL", model)
    for k, v in env(server).items():
        monkeypatch.setenv(k, v)
    assert len(run().listings) == 5
    sent_path, body, _ = FakeProvider.seen[0]
    assert path in sent_path
    assert "100 Sample St NE" in json.dumps(body) and "<<" not in json.dumps(body)
    assert "temperature" not in json.dumps(body)  # rejected by several current models
    assert not body.get("tools")  # models without tool calling must work


def test_bad_json_gets_one_retry_with_the_reason(server, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "custom/m")
    monkeypatch.setenv("LLM_BASE_URL", f"{server}/v1")
    FakeProvider.replies = ["Sorry, I cannot.", GOOD]
    assert len(run().listings) == 5
    assert "could not be used" in json.dumps(FakeProvider.seen[-1][1])
    FakeProvider.replies = ["Sorry, I cannot."]
    with pytest.raises(LLMOutputError, match="after 2 tries"):
        run()


def test_whole_scan_from_the_command_line(server, monkeypatch, tmp_path):
    """Real CLI, CrewAI and HTTP calls. Only the servers at the other end are stand-ins."""
    (tmp_path / "config").symlink_to(ROOT / "config")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_MODEL", "custom/m")
    monkeypatch.setenv("LLM_BASE_URL", f"{server}/v1")
    monkeypatch.setenv("SERPER_API_KEY", "k")
    monkeypatch.setattr("househack_crew.search.SERPER_URL", f"{server}/search")
    FakeProvider.replies = [
        GOOD,
        '{"walk_score": 91, "walk_score_result_id": 1, "facts": []}',
        '{"comments": {"1": "Confirm the rents. The monthly cost is $620."}}',
    ]
    assert main(["scan"]) == 0
    saved = json.loads(next((tmp_path / "output").glob("*.json")).read_text())
    assert [x["recommendation"] for x in saved["leads"]] == ["SHORTLIST", "SKIP"]
    assert saved["leads"][0]["walk_score"] == 91 and "$620" in saved["leads"][0]["comment"]
    assert next((tmp_path / "output").glob("*.md")).read_text().count("## 100 Sample St NE") == 1


def test_each_role_can_use_its_own_model(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "ollama/small")
    monkeypatch.setenv("LLM_MODEL_WRITER", "ollama/big")
    assert build_llm("extractor").model == "small" and build_llm("writer").model == "big"


@pytest.mark.parametrize(
    "env,message",
    [
        ({}, "Set LLM_MODEL"),
        ({"LLM_MODEL": "gpt"}, "Set LLM_MODEL"),
        ({"LLM_MODEL": "anthropic/claude-sonnet-5-6"}, "ANTHROPIC_API_KEY"),
        ({"LLM_MODEL": "gemini/gemini-3.8-flash"}, "GEMINI_API_KEY"),
        ({"LLM_MODEL": "custom/x"}, "LLM_BASE_URL"),
    ],
)
def test_setup_mistakes_are_explained(monkeypatch, env, message):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(SettingsError, match=message):
        build_llm()


@pytest.mark.parametrize(
    "reply",
    [
        '{"listings": []}',
        '```json\n{"listings": []}\n```',
        '<think>{"listings": 1}</think>{"listings": []}',
        'Format is {like this}. {"note": 1} {"listings": []} Done.',
    ],
)
def test_json_is_found_in_messy_replies(reply):
    assert parse_json(reply, ExtractedListings).listings == []


@pytest.mark.parametrize("reply", ["", "none", "{", '{"other": 1}', '{"listings": [{"address": "x"}]}'])
def test_unusable_replies_raise(reply):
    with pytest.raises(LLMOutputError):
        parse_json(reply, ExtractedListings)
