"""
Tests for Step 2's app/core/llm_client.py.

GeminiClient tests mock google.genai entirely — no network calls, no API
key needed, no cost. They exist to catch wiring mistakes (wrong argument
names, wrong attribute read) against the real SDK shape, which a test
using only FakeLLMClient would never catch.

Error-translation tests build REAL google.genai.errors.APIError instances
(via the SDK's own raise_error classmethod, with a fake HTTP response),
rather than hand-rolling exceptions with guessed attributes — so these
tests fail if the SDK's error shape ever changes, instead of passing
against a mock that no longer matches reality.

FakeLLMClient tests check its own contract, since Steps 2-7 all rely on
it behaving correctly in tests.
"""

from unittest.mock import MagicMock, patch

import httpx
import pytest
from google.genai import errors as genai_errors

from app.core.errors import (
    LLMAuthError,
    LLMConfigurationError,
    LLMEmptyResponseError,
    LLMError,
    LLMQuotaExceededError,
    LLMUnavailableError,
)
from app.core.llm_client import FakeLLMClient, GeminiClient, _translate_api_error


def _make_api_error(status_code: int, payload: dict) -> genai_errors.APIError:
    """Build a real APIError the way the SDK itself does, using a minimal
    fake httpx.Response so we don't guess at APIError's internal shape."""
    request = httpx.Request("POST", "https://example.invalid/v1/generate")
    response = httpx.Response(status_code, json=payload, request=request)
    try:
        genai_errors.APIError.raise_error(status_code, payload, response)
    except genai_errors.APIError as exc:
        return exc
    raise AssertionError("raise_error did not raise")  # pragma: no cover


def _quota_payload(retry_delay: str = "60s") -> dict:
    return {
        "error": {
            "code": 429,
            "message": "You exceeded your current quota.",
            "status": "RESOURCE_EXHAUSTED",
            "details": [
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay},
            ],
        }
    }


# --- GeminiClient construction and happy path -------------------------------


def test_gemini_client_rejects_empty_api_key():
    with pytest.raises(LLMConfigurationError, match="GEMINI_API_KEY is empty"):
        GeminiClient(api_key="", model_name="gemini-2.5-flash")


@patch("google.genai.Client")
def test_gemini_client_calls_generate_content_with_model_and_prompt(mock_client_cls):
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = MagicMock(text="SELECT 1")
    mock_client_cls.return_value = mock_client

    client = GeminiClient(api_key="fake-key", model_name="gemini-2.5-flash")
    result = client.generate("How many assets?")

    assert result == "SELECT 1"
    mock_client.models.generate_content.assert_called_once_with(
        model="gemini-2.5-flash",
        contents="How many assets?",
    )


@patch("google.genai.Client")
def test_gemini_client_raises_llm_empty_response_error_on_blank_text(mock_client_cls):
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = MagicMock(text="")
    mock_client_cls.return_value = mock_client

    client = GeminiClient(api_key="fake-key", model_name="gemini-2.5-flash")
    with pytest.raises(LLMEmptyResponseError, match="returned no text"):
        client.generate("question")


# --- Error translation: HTTP/SDK errors -> our typed exceptions -------------


def test_429_translates_to_quota_exceeded_with_retry_after():
    exc = _make_api_error(429, _quota_payload(retry_delay="90s"))
    result = _translate_api_error(exc, model_name="gemini-2.5-flash")
    assert isinstance(result, LLMQuotaExceededError)
    assert result.retry_after_seconds == 90


def test_429_without_retry_info_still_translates_with_no_retry_hint():
    payload = {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}}
    exc = _make_api_error(429, payload)
    result = _translate_api_error(exc, model_name="gemini-2.5-flash")
    assert isinstance(result, LLMQuotaExceededError)
    assert result.retry_after_seconds is None


@pytest.mark.parametrize("status_code", [401, 403])
def test_401_403_translate_to_auth_error(status_code):
    payload = {"error": {"code": status_code, "message": "permission denied", "status": "X"}}
    exc = _make_api_error(status_code, payload)
    result = _translate_api_error(exc, model_name="gemini-2.5-flash")
    assert isinstance(result, LLMAuthError)


def test_404_translates_to_configuration_error_naming_the_model():
    payload = {"error": {"code": 404, "message": "model not found", "status": "NOT_FOUND"}}
    exc = _make_api_error(404, payload)
    result = _translate_api_error(exc, model_name="gemini-made-up-model")
    assert isinstance(result, LLMConfigurationError)
    assert "gemini-made-up-model" in str(result)


@pytest.mark.parametrize("status_code", [500, 503])
def test_5xx_translates_to_unavailable_error(status_code):
    payload = {"error": {"code": status_code, "message": "server error", "status": "X"}}
    exc = _make_api_error(status_code, payload)
    result = _translate_api_error(exc, model_name="gemini-2.5-flash")
    assert isinstance(result, LLMUnavailableError)


def test_unmapped_status_falls_back_to_generic_llm_error():
    payload = {"error": {"code": 418, "message": "teapot", "status": "X"}}
    exc = _make_api_error(418, payload)
    result = _translate_api_error(exc, model_name="gemini-2.5-flash")
    assert type(result) is LLMError


@patch("google.genai.Client")
def test_gemini_client_translates_api_error_raised_by_sdk(mock_client_cls):
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = _make_api_error(429, _quota_payload())
    mock_client_cls.return_value = mock_client

    client = GeminiClient(api_key="fake-key", model_name="gemini-2.5-flash")
    with pytest.raises(LLMQuotaExceededError):
        client.generate("question")


@patch("google.genai.Client")
def test_gemini_client_translates_timeout_to_unavailable(mock_client_cls):
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = httpx.TimeoutException("timed out")
    mock_client_cls.return_value = mock_client

    # retry_max_attempts=1: this test is about error TRANSLATION, not the
    # Step 12 retry loop (covered in its own section below) - without this,
    # the real default of 3 attempts would make this test sleep for real.
    client = GeminiClient(api_key="fake-key", model_name="gemini-2.5-flash", retry_max_attempts=1)
    with pytest.raises(LLMUnavailableError, match="timed out"):
        client.generate("question")


@patch("google.genai.Client")
def test_gemini_client_translates_transport_error_to_unavailable(mock_client_cls):
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = httpx.ConnectError("connection refused")
    mock_client_cls.return_value = mock_client

    client = GeminiClient(api_key="fake-key", model_name="gemini-2.5-flash", retry_max_attempts=1)
    with pytest.raises(LLMUnavailableError, match="Could not reach"):
        client.generate("question")


# --- Step 12: bounded retry with backoff on transient failures --------------


def _no_sleep_calls() -> list[float]:
    """Returns the list a fake `sleep` callable will append its delays to -
    named for what it proves: the test never actually slept."""
    return []


@patch("google.genai.Client")
def test_retries_a_timeout_and_succeeds_on_the_second_attempt(mock_client_cls):
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [
        httpx.TimeoutException("timed out"),
        MagicMock(text="SELECT 1"),
    ]
    mock_client_cls.return_value = mock_client
    sleeps = _no_sleep_calls()

    client = GeminiClient(
        api_key="fake-key",
        model_name="gemini-2.5-flash",
        retry_max_attempts=3,
        sleep=sleeps.append,
    )
    result = client.generate("question")

    assert result == "SELECT 1"
    assert mock_client.models.generate_content.call_count == 2
    assert sleeps == [0.5]  # one backoff sleep, between attempt 1 and 2


@patch("google.genai.Client")
def test_gives_up_after_max_attempts_and_raises_the_last_error(mock_client_cls):
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = httpx.TimeoutException("timed out")
    mock_client_cls.return_value = mock_client
    sleeps = _no_sleep_calls()

    client = GeminiClient(
        api_key="fake-key",
        model_name="gemini-2.5-flash",
        retry_max_attempts=3,
        sleep=sleeps.append,
    )
    with pytest.raises(LLMUnavailableError, match="timed out"):
        client.generate("question")

    assert mock_client.models.generate_content.call_count == 3
    assert sleeps == [0.5, 1.0]  # a sleep BETWEEN attempts, none after the last failure


@patch("google.genai.Client")
def test_backoff_delay_doubles_and_is_capped(mock_client_cls):
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = httpx.TimeoutException("down")
    mock_client_cls.return_value = mock_client
    sleeps = _no_sleep_calls()

    client = GeminiClient(
        api_key="fake-key",
        model_name="gemini-2.5-flash",
        retry_max_attempts=5,
        retry_base_delay_seconds=1.0,
        retry_max_delay_seconds=3.0,
        sleep=sleeps.append,
    )
    with pytest.raises(LLMUnavailableError):
        client.generate("question")

    assert sleeps == [1.0, 2.0, 3.0, 3.0]  # 1, 2, 4->capped at 3, 8->capped at 3


@patch("google.genai.Client")
def test_quota_exceeded_is_never_retried(mock_client_cls):
    """429 is a permanent-for-this-request condition the SDK already gives
    a retry_after hint for - retrying it internally, on top of that, would
    just waste a second call against the same exhausted quota."""
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = _make_api_error(429, _quota_payload())
    mock_client_cls.return_value = mock_client
    sleeps = _no_sleep_calls()

    client = GeminiClient(
        api_key="fake-key", model_name="gemini-2.5-flash", retry_max_attempts=3, sleep=sleeps.append
    )
    with pytest.raises(LLMQuotaExceededError):
        client.generate("question")

    assert mock_client.models.generate_content.call_count == 1
    assert sleeps == []


@patch("google.genai.Client")
def test_empty_response_is_never_retried(mock_client_cls):
    """A blank response is the model's own output, not a transient
    provider failure - asking again with the exact same prompt is no more
    likely to get a non-empty answer, so this fails on the first try."""
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = MagicMock(text="")
    mock_client_cls.return_value = mock_client
    sleeps = _no_sleep_calls()

    client = GeminiClient(
        api_key="fake-key", model_name="gemini-2.5-flash", retry_max_attempts=3, sleep=sleeps.append
    )
    with pytest.raises(LLMEmptyResponseError):
        client.generate("question")

    assert mock_client.models.generate_content.call_count == 1
    assert sleeps == []


@patch("google.genai.Client")
def test_retry_max_attempts_of_one_disables_retrying(mock_client_cls):
    """retry_max_attempts=1 is the documented way to turn retrying off
    entirely - must not be rejected as invalid (0 or negative are)."""
    client = GeminiClient(api_key="fake-key", model_name="gemini-2.5-flash", retry_max_attempts=1)
    assert client is not None  # construction alone must not raise


def test_rejects_a_zero_or_negative_retry_max_attempts():
    with pytest.raises(ValueError, match="at least 1"):
        GeminiClient(api_key="fake-key", model_name="gemini-2.5-flash", retry_max_attempts=0)


# --- FakeLLMClient -----------------------------------------------------------


def test_fake_llm_client_requires_response_or_responder():
    with pytest.raises(ValueError, match="needs either"):
        FakeLLMClient()


def test_fake_llm_client_returns_fixed_response():
    llm = FakeLLMClient(response="SELECT * FROM assets")
    assert llm.generate("any prompt") == "SELECT * FROM assets"


def test_fake_llm_client_records_calls():
    llm = FakeLLMClient(response="SELECT 1")
    llm.generate("first")
    llm.generate("second")
    assert llm.calls == ["first", "second"]


def test_fake_llm_client_uses_responder_when_given():
    llm = FakeLLMClient(responder=lambda prompt: f"echo: {prompt}")
    assert llm.generate("hello") == "echo: hello"


def test_fake_llm_client_responder_can_raise_to_simulate_failures():
    def responder(_prompt: str) -> str:
        raise LLMQuotaExceededError("simulated quota error", retry_after_seconds=30)

    llm = FakeLLMClient(responder=responder)
    with pytest.raises(LLMQuotaExceededError):
        llm.generate("question")
