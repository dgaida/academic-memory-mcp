"""Tests for robust OKF model-response parsing."""

from unittest.mock import MagicMock

import pytest

from okf.extractor import _parse_json_response, ask_llm


def test_parse_json_response_accepts_markdown_fence() -> None:
    """Verify that a fenced JSON object is accepted.

    Returns:
        None
    """
    assert _parse_json_response('```json\n{"concepts": []}\n```') == {"concepts": []}


def test_parse_json_response_rejects_empty_content() -> None:
    """Verify that an empty completion gets a meaningful error.

    Returns:
        None
    """
    with pytest.raises(ValueError, match="empty response"):
        _parse_json_response("   ")


def test_ask_llm_retries_empty_response_once() -> None:
    """Verify that an empty first completion is retried once.

    Returns:
        None
    """
    config = MagicMock()
    config.llm = "openai-gpt-5.6-sol"
    config.invalid_response_retries = 1
    config.client.chat_completion.side_effect = ["", '{"concepts": []}']

    result = ask_llm(config, "system", "user")

    assert result == {"concepts": []}
    assert config.client.chat_completion.call_count == 2


def test_ask_llm_switches_model_on_quota_error() -> None:
    """Verify that a quota error activates the same-provider fallback model.

    Returns:
        None
    """
    config = MagicMock()
    config.llm = "openai-gpt-5.6-sol"
    config.fallback_model = "gemma4:31b-it"
    config.invalid_response_retries = 0
    config.client.chat_completion.side_effect = [
        RuntimeError("RateLimitError: user_quota_exceeded"),
        '{"concepts": []}',
    ]
    config.switch_to_fallback_model.side_effect = [True]

    result = ask_llm(config, "system", "user")

    assert result == {"concepts": []}
    assert config.switch_to_fallback_model.called
