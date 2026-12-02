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


def openai_response(content, usage=True, finish_reason="stop"):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish_reason)],
        usage=SimpleNamespace(prompt_tokens=5, completion_tokens=7) if usage else None,
        model="qwen3.5:9b",
    )


def ollama_reply(content="Résultat", status=200, **extra):
    body = {"message": {"role": "assistant", "content": content}, "done_reason": "stop",
            "prompt_eval_count": 5, "eval_count": 7} | extra
    return httpx.Response(status, json=body, request=httpx.Request("POST", "http://x/api/chat"))


@pytest.fixture
def fake_ollama(mocker):
    return mocker.patch("orchestrator.connectors.ollama.httpx.post", return_value=ollama_reply())


def test_ollama_native_call(fake_ollama, settings):
    settings.OLLAMA_URL = "http://host.docker.internal:11434/v1"
    fake_ollama.return_value = ollama_reply("<think>hmm</think>\nRésultat")
    res = connectors.call("local", "qwen3.5:9b", "sys", "q", num_ctx=65536)
    assert (res.text, res.tokens_in, res.tokens_out) == ("Résultat", 5, 7)
    url, kw = fake_ollama.call_args.args[0], fake_ollama.call_args.kwargs
    assert url == "http://host.docker.internal:11434/api/chat"
    assert kw["json"]["options"] == {"num_ctx": 65536}
    assert kw["json"]["think"] is False and kw["json"]["stream"] is False
    assert kw["json"]["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}]


def test_ollama_default_context_and_think_setting(fake_ollama, settings):
    settings.OLLAMA_NUM_CTX = 16384
    settings.OLLAMA_THINK = None
    connectors.call("local", "qwen2.5-coder:14b", "", "q")
    payload = fake_ollama.call_args.kwargs["json"]
    assert payload["options"] == {"num_ctx": 16384} and "think" not in payload and len(payload["messages"]) == 1


def test_ollama_truncated(fake_ollama):
    fake_ollama.return_value = ollama_reply("", done_reason="length")
    with pytest.raises(ConnectorError, match="tronquée.*num_ctx=16384"):
        connectors.call("local", "qwen3.5:9b", "", "q")


def test_ollama_empty_answer(fake_ollama):
    fake_ollama.return_value = ollama_reply("<think>…</think>")
    with pytest.raises(ConnectorError, match="vide"):
        connectors.call("local", "qwen3.5:9b", "", "q")


def test_ollama_http_error(fake_ollama):
    fake_ollama.return_value = ollama_reply(status=404, error='model "x" not found')
    with pytest.raises(ConnectorError, match="404.*not found"):
        connectors.call("local", "x", "", "q")


def test_ollama_unreachable(fake_ollama):
    fake_ollama.side_effect = httpx.ConnectError("refused")
    with pytest.raises(ConnectorError, match="injoignable"):
        connectors.call("local", "qwen3.5:9b", "", "q")


def test_openrouter_without_usage(fake_openai):
    fake_openai.chat.completions.create.return_value = openai_response("ok", usage=False)
    assert connectors.call("cloud", "z-ai/glm-5.3", "", "q").tokens_out == 0


def test_openrouter_truncated(fake_openai):
    fake_openai.chat.completions.create.return_value = openai_response("début…", finish_reason="length")
    with pytest.raises(ConnectorError, match="tronquée"):
        connectors.call("cloud", "z-ai/glm-5.3", "", "q")


def test_openrouter_connection_error(fake_openai):
    fake_openai.chat.completions.create.side_effect = openai.APIConnectionError(
        request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    )
    with pytest.raises(ConnectorError, match="injoignable"):
        connectors.call("cloud", "z-ai/glm-5.3", "", "q")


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
