from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError

import sys


REPO_ROOT = Path(__file__).resolve().parents[1]

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from runtime.config import load_runtime_config  # noqa: E402
from runtime.providers.google_ai_studio import (  # noqa: E402
    DEFAULT_ENDPOINT,
    DEFAULT_MODEL_ID,
    GoogleAIStudioConfig,
    GoogleAIStudioError,
    GoogleAIStudioHTTPError,
    GoogleAIStudioMalformedResponseError,
    GoogleAIStudioMissingKeyError,
    GoogleAIStudioMissingOutputError,
    GoogleAIStudioMissingStatusError,
    GoogleAIStudioNonCompletedStatusError,
    GoogleAIStudioProvider,
    GoogleAIStudioTimeoutError,
)


class FakeResponse:
    def __init__(self, body: str, status: int = 200) -> None:
        self._body = body.encode("utf-8")
        self.status = status

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def read(self) -> bytes:
        return self._body

    def getcode(self) -> int:
        return self.status


class RecordingOpener:
    def __init__(self, response: FakeResponse | None = None, exc: BaseException | None = None) -> None:
        self.response = response
        self.exc = exc
        self.calls: list[dict[str, object]] = []

    def __call__(self, request, timeout=None):
        self.calls.append({"request": request, "timeout": timeout})
        if self.exc is not None:
            raise self.exc
        if self.response is None:
            raise AssertionError("RecordingOpener requires a response or exception")
        return self.response


class GoogleAIStudioRuntimeTests(unittest.TestCase):
    def test_runtime_config_parses_google_ai_studio_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            runtime_config = load_runtime_config(
                {
                    "google_ai_studio": {
                        "enabled": True,
                        "model": DEFAULT_MODEL_ID,
                        "endpoint": DEFAULT_ENDPOINT,
                        "timeout_seconds": 60,
                    }
                },
                repo_root=temp_root,
            )
            self.assertTrue(runtime_config.provider_enabled)
            self.assertEqual(runtime_config.provider_model, DEFAULT_MODEL_ID)
            self.assertEqual(runtime_config.provider_endpoint, DEFAULT_ENDPOINT)
            self.assertEqual(runtime_config.provider_timeout_seconds, 60)

    def test_missing_env_key_raises_controlled_error(self) -> None:
        provider = GoogleAIStudioProvider(GoogleAIStudioConfig(), env={})
        with self.assertRaises(GoogleAIStudioMissingKeyError) as ctx:
            provider.invoke("Reply with exactly: GEMINI_OK")
        self.assertEqual(str(ctx.exception), "GEMINI_API_KEY unavailable")
        self.assertFalse(ctx.exception.response_received)
        self.assertEqual(ctx.exception.to_dict()["error_type"], "missing_api_key")

    def test_success_completed_response_normalizes_result_and_request_shape(self) -> None:
        opener = RecordingOpener(
            FakeResponse(
                json.dumps(
                    {
                        "status": "completed",
                        "model": DEFAULT_MODEL_ID,
                        "steps": [
                            {
                                "type": "model_output",
                                "content": {
                                    "text": "GEMINI_OK",
                                },
                            }
                        ],
                    }
                )
            )
        )
        provider = GoogleAIStudioProvider(
            GoogleAIStudioConfig(enabled=True, model=DEFAULT_MODEL_ID, endpoint=DEFAULT_ENDPOINT, timeout_seconds=60),
            env={"GEMINI_API_KEY": "live-test-key"},
            opener=opener,
        )

        result = provider.invoke("Reply with exactly: GEMINI_OK")

        self.assertEqual(
            result,
            {
                "provider": "google-ai-studio",
                "model_id": DEFAULT_MODEL_ID,
                "status": "completed",
                "response_received": True,
                "text": "GEMINI_OK",
            },
        )
        self.assertEqual(len(opener.calls), 1)
        call = opener.calls[0]
        request = call["request"]
        self.assertEqual(call["timeout"], 60)
        self.assertEqual(request.full_url, DEFAULT_ENDPOINT)
        self.assertEqual(request.get_method(), "POST")
        request_body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(
            request_body,
            {
                "model": DEFAULT_MODEL_ID,
                "input": "Reply with exactly: GEMINI_OK",
            },
        )
        headers = {key.lower(): value for key, value in request.header_items()}
        self.assertEqual(headers["content-type"], "application/json")
        self.assertEqual(headers["x-goog-api-key"], "live-test-key")

    def test_model_output_in_later_step_is_extracted_and_earlier_text_is_ignored(self) -> None:
        opener = RecordingOpener(
            FakeResponse(
                json.dumps(
                    {
                        "status": "completed",
                        "steps": [
                            {
                                "type": "tool_output",
                                "text": "IGNORE_ME",
                            },
                            {
                                "type": "model_output",
                                "content": {
                                    "text": "GEMINI_OK",
                                },
                            },
                        ],
                    }
                )
            )
        )
        provider = GoogleAIStudioProvider(
            GoogleAIStudioConfig(enabled=True),
            env={"GEMINI_API_KEY": "live-test-key"},
            opener=opener,
        )

        result = provider.invoke("Reply with exactly: GEMINI_OK")

        self.assertEqual(result["text"], "GEMINI_OK")

    def test_malformed_steps_do_not_break_parser_when_root_text_exists(self) -> None:
        opener = RecordingOpener(
            FakeResponse(
                json.dumps(
                    {
                        "status": "completed",
                        "model": DEFAULT_MODEL_ID,
                        "steps": "not-a-list",
                        "text": "GEMINI_OK",
                    }
                )
            )
        )
        provider = GoogleAIStudioProvider(
            GoogleAIStudioConfig(enabled=True),
            env={"GEMINI_API_KEY": "live-test-key"},
            opener=opener,
        )

        result = provider.invoke("Reply with exactly: GEMINI_OK")

        self.assertEqual(result["text"], "GEMINI_OK")

    def test_timeout_is_normalized_without_leaking_secret(self) -> None:
        secret = "super-secret-token"
        opener = RecordingOpener(exc=TimeoutError("request timed out"))
        provider = GoogleAIStudioProvider(
            GoogleAIStudioConfig(enabled=True),
            env={"GEMINI_API_KEY": secret},
            opener=opener,
        )
        with self.assertRaises(GoogleAIStudioTimeoutError) as ctx:
            provider.invoke("Reply with exactly: GEMINI_OK")
        self.assertNotIn(secret, str(ctx.exception))
        self.assertNotIn(secret, json.dumps(ctx.exception.to_dict()))
        self.assertEqual(ctx.exception.to_dict()["error_type"], "timeout")

    def test_http_errors_are_normalized(self) -> None:
        for code in (401, 403, 404, 500):
            with self.subTest(code=code):
                body = io.BytesIO(b'{"error":"denied"}')
                opener = RecordingOpener(
                    exc=HTTPError(DEFAULT_ENDPOINT, code, "error", hdrs=None, fp=body)
                )
                provider = GoogleAIStudioProvider(
                    GoogleAIStudioConfig(enabled=True),
                    env={"GEMINI_API_KEY": "live-test-key"},
                    opener=opener,
                )
                with self.assertRaises(GoogleAIStudioHTTPError) as ctx:
                    provider.invoke("Reply with exactly: GEMINI_OK")
                self.assertEqual(ctx.exception.http_status, code)
                self.assertTrue(ctx.exception.response_received)
                self.assertEqual(ctx.exception.to_dict()["http_status"], code)

    def test_malformed_json_is_normalized(self) -> None:
        opener = RecordingOpener(FakeResponse("<html>not-json</html>"))
        provider = GoogleAIStudioProvider(
            GoogleAIStudioConfig(enabled=True),
            env={"GEMINI_API_KEY": "live-test-key"},
            opener=opener,
        )
        with self.assertRaises(GoogleAIStudioMalformedResponseError) as ctx:
            provider.invoke("Reply with exactly: GEMINI_OK")
        self.assertEqual(ctx.exception.to_dict()["error_type"], "malformed_response")
        self.assertTrue(ctx.exception.response_received)

    def test_missing_status_is_normalized(self) -> None:
        opener = RecordingOpener(FakeResponse(json.dumps({"text": "GEMINI_OK"})))
        provider = GoogleAIStudioProvider(
            GoogleAIStudioConfig(enabled=True),
            env={"GEMINI_API_KEY": "live-test-key"},
            opener=opener,
        )
        with self.assertRaises(GoogleAIStudioMissingStatusError) as ctx:
            provider.invoke("Reply with exactly: GEMINI_OK")
        self.assertEqual(ctx.exception.to_dict()["error_type"], "missing_status")
        self.assertTrue(ctx.exception.response_received)

    def test_missing_output_text_is_normalized(self) -> None:
        opener = RecordingOpener(
            FakeResponse(
                json.dumps(
                    {
                        "status": "completed",
                        "steps": [
                            {
                                "type": "model_output",
                                "content": {},
                            }
                        ],
                    }
                )
            )
        )
        provider = GoogleAIStudioProvider(
            GoogleAIStudioConfig(enabled=True),
            env={"GEMINI_API_KEY": "live-test-key"},
            opener=opener,
        )
        with self.assertRaises(GoogleAIStudioMissingOutputError) as ctx:
            provider.invoke("Reply with exactly: GEMINI_OK")
        self.assertEqual(ctx.exception.to_dict()["error_type"], "missing_output")
        self.assertTrue(ctx.exception.response_received)

    def test_non_completed_status_is_normalized(self) -> None:
        opener = RecordingOpener(FakeResponse(json.dumps({"status": "running", "text": "GEMINI_OK"})))
        provider = GoogleAIStudioProvider(
            GoogleAIStudioConfig(enabled=True),
            env={"GEMINI_API_KEY": "live-test-key"},
            opener=opener,
        )
        with self.assertRaises(GoogleAIStudioNonCompletedStatusError) as ctx:
            provider.invoke("Reply with exactly: GEMINI_OK")
        self.assertEqual(ctx.exception.to_dict()["error_type"], "non_completed_status")
        self.assertTrue(ctx.exception.response_received)

    @unittest.skipUnless(os.environ.get("RUN_GEMINI_LIVE_SMOKE") == "1", "Live Gemini smoke is opt-in")
    def test_live_smoke_opt_in(self) -> None:
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            self.skipTest("GEMINI_API_KEY unavailable")
        provider = GoogleAIStudioProvider(
            GoogleAIStudioConfig(enabled=True),
            env={"GEMINI_API_KEY": api_key},
        )
        result = provider.invoke("Reply with exactly: GEMINI_OK")
        self.assertEqual(result["provider"], "google-ai-studio")
        self.assertEqual(result["model_id"], DEFAULT_MODEL_ID)
        self.assertEqual(result["status"], "completed")
        self.assertTrue(result["response_received"])
        self.assertEqual(result["text"], "GEMINI_OK")


class GoogleAIStudioErrorNormalizationTests(unittest.TestCase):
    def test_controlled_error_dict_is_sanitized(self) -> None:
        error = GoogleAIStudioError(
            "Gemini request failed",
            model_id=DEFAULT_MODEL_ID,
            response_received=False,
        )
        payload = error.to_dict()
        self.assertEqual(payload["provider"], "google-ai-studio")
        self.assertEqual(payload["model_id"], DEFAULT_MODEL_ID)
        self.assertEqual(payload["status"], "failed")
        self.assertFalse(payload["response_received"])
        self.assertNotIn("x-goog-api-key", json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
