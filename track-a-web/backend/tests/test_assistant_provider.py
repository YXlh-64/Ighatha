import asyncio
from dataclasses import replace
import json

import httpx
import pytest

from app.config import Settings
from app.assistant.provider import select_tool, Unavailable

SETTINGS = replace(
    Settings(),
    llm_mode="openai",
    openai_api_key="test-key",
    openai_base_url="https://model.test/v1",
    openai_model="dialog",
)
QUESTION = "日本語で explique-moi le mot entraide 🌱"


def invoke(content, mode="json"):
    def handle(req):
        assert str(req.url) == "https://model.test/v1/chat/completions"
        assert req.headers["authorization"] == "Bearer test-key"
        body = json.loads(req.content)
        assert body["model"] == "dialog"
        assert body["messages"][-1] == {"role": "user", "content": QUESTION}
        assert body["messages"][-2]["content"] == "What does entraide mean?"
        assert "test-key" not in req.content.decode()
        if mode == "native":
            assert body["tool_choice"] == "auto"
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}}]}
        )

    return asyncio.run(
        select_tool(
            replace(SETTINGS, assistant_tool_mode=mode),
            [],
            text=QUESTION,
            workspace="personal",
            history=[{"role": "user", "content": "What does entraide mean?"}],
            transport=httpx.MockTransport(handle),
        )
    )


@pytest.mark.parametrize("mode", ["json", "native"])
def test_direct_multilingual_reply(mode):
    reply = "「entraide」は助け合いという意味です。"
    assert (
        invoke(json.dumps({"answer": reply}) if mode == "json" else reply, mode).answer
        == reply
    )


@pytest.mark.parametrize(
    "content", ['prose {"name":"test"}', '{"name":"test","extra":1}', "<script>"]
)
def test_provider_output_rejected(content):
    with pytest.raises(Unavailable, match="invalid_output"):
        invoke(content)
