from types import SimpleNamespace

import anthropic
import httpx
import openai
import pytest

from orchestrator import connectors
from orchestrator.connectors import ConnectorError, claude, openai_compat


def claude_response(text="bonjour", stop_reason="end_turn", stop_details=None):
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason,
        stop_details=stop_details,
        usage=SimpleNamespace(input_tokens=12, output_tokens=34),
        model="claude-opus-5-5",
    )


@pytest.fixture
def fake_anthropic(mocker):
    client = mocker.MagicMock()
    mocker.patch.object(claude, "get_client", return_value=client)
    return client


@pytest.fixture
def fake_openai(mocker):
    client = mocker.MagicMock()
    mocker.patch.object(openai_compat, "get_client", return_value=client)
    return client


def test_claude_call_builds_request(fake_anthropic):
    fake_anthropic.beta.messages.create.return_value = claude_response("salut")
    res = connectors.call("claude", "claude-opus-5-5", "sys", "question", json_schema={"type": "object"}, effort="high")
    assert (res.text, res.tokens_in, res.tokens_out) == ("salut", 12, 34)
    kw = fake_anthropic.beta.messages.create.call_args.kwargs
    assert kw["model"] == "claude-opus-5-5"
    assert kw["system"] == "sys"
    assert kw["messages"] == [{"role": "user", "content": "question"}]
    assert kw["output_config"] == {"effort": "high", "format": {"type": "json_schema", "schema": {"type": "object"}}}
    assert kw["fallbacks"] == "default" and kw["betas"] == [claude.FALLBACK_BETA]


def test_claude_fallbacks_can_be_disabled(fake_anthropic, settings):
    settings.CLAUDE_FALLBACKS = ""
    fake_anthropic.beta.messages.create.return_value = claude_response()
    connectors.call("claude", "claude-opus-5-5", "", "q")
    kw = fake_anthropic.beta.messages.create.call_args.kwargs
    assert "fallbacks" not in kw and "betas" not in kw and "system" not in kw


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_claude_bad_stop_reason(fake_anthropic, stop_reason):
    fake_anthropic.beta.messages.create.return_value = claude_response(stop_reason=stop_reason)
    with pytest.raises(ConnectorError):
        connectors.call("claude", "claude-opus-5-5", "", "q")


def test_claude_api_error_wrapped(fake_anthropic):
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    fake_anthropic.beta.messages.create.side_effect = anthropic.RateLimitError(
        "trop de requêtes", response=httpx.Response(429, request=req), body=None
    )
    with pytest.raises(ConnectorError, match="429"):
        connectors.call("claude", "claude-opus-5-5", "", "q")


def openai_response(content, usage=True):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=5, completion_tokens=7) if usage else None,
        model="qwen3.5:9b",
    )


def test_ollama_call_strips_thinking(fake_openai):
    fake_openai.chat.completions.create.return_value = openai_response("<think>hmm</think>\nRésultat")
    res = connectors.call("local", "qwen3.5:9b", "sys", "q")
    assert res.text == "Résultat" and res.tokens_in == 5
    msgs = fake_openai.chat.completions.create.call_args.kwargs["messages"]
    assert msgs == [{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}]


def test_openai_compat_without_usage(fake_openai):
    fake_openai.chat.completions.create.return_value = openai_response("ok", usage=False)
    assert connectors.call("cloud", "z-ai/glm-5.3", "", "q").tokens_out == 0


def test_openai_compat_empty_answer(fake_openai):
    fake_openai.chat.completions.create.return_value = openai_response("<think>…</think>")
    with pytest.raises(ConnectorError, match="vide"):
        connectors.call("local", "qwen3.5:9b", "", "q")


def test_openai_compat_connection_error(fake_openai):
    fake_openai.chat.completions.create.side_effect = openai.APIConnectionError(
        request=httpx.Request("POST", "http://host.docker.internal:11434/v1/chat/completions")
    )
    with pytest.raises(ConnectorError, match="injoignable"):
        connectors.call("local", "qwen3.5:9b", "", "q")


def test_openrouter_requires_key(settings):
    openai_compat._clients.clear()
    settings.OPENROUTER_API_KEY = ""
    with pytest.raises(ConnectorError, match="OPENROUTER_API_KEY"):
        openai_compat.get_client("cloud")
    openai_compat._clients.clear()


def test_openrouter_error_message_hides_key(fake_openai, settings):
    req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    fake_openai.chat.completions.create.side_effect = openai.AuthenticationError(
        "bad key", response=httpx.Response(401, request=req), body=None
    )
    with pytest.raises(ConnectorError) as exc:
        connectors.call("cloud", "z-ai/glm-5.3", "", "q")
    assert settings.OPENROUTER_API_KEY not in str(exc.value)


def test_unknown_basket():
    with pytest.raises(ValueError):
        connectors.call("gpu", "x", "", "q")


def test_claude_without_credentials(fake_anthropic):
    fake_anthropic.beta.messages.create.side_effect = TypeError("Could not resolve authentication method.")
    with pytest.raises(ConnectorError, match="ANTHROPIC_API_KEY"):
        connectors.call("claude", "claude-opus-5-5", "", "q")


def test_claude_other_type_error_propagates(fake_anthropic):
    fake_anthropic.beta.messages.create.side_effect = TypeError("unexpected keyword")
    with pytest.raises(TypeError):
        connectors.call("claude", "claude-opus-5-5", "", "q")
