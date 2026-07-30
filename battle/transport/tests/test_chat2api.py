from __future__ import annotations

import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError, URLError


REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from battle.transport.base import (  # noqa: E402
    BattleTransportRequest,
    Chat2APITransportConfig,
    OpenAICompatibleClient,
    TransportError,
    TransportTimeoutError,
    TransportUnavailableError,
    normalize_response,
)
from battle.transport.chat2api import health_check, list_models, send_battle_request  # noqa: E402


class FakeResponse:
    def __init__(self, *, body: dict[str, object], status: int = 200, headers: dict[str, str] | None = None) -> None:
        self.body = body
        self.status = status
        self.code = status
        self.headers = headers or {"Content-Type": "application/json"}

    def read(self) -> bytes:
        return json.dumps(self.body, ensure_ascii=False).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class RawResponse:
    def __init__(self, *, body: bytes, status: int = 200, headers: dict[str, str] | None = None) -> None:
        self.body = body
        self.status = status
        self.code = status
        self.headers = headers or {"Content-Type": "text/plain"}

    def read(self) -> bytes:
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class FakeOpener:
    def __init__(self, *, responses: dict[tuple[str, str], object]) -> None:
        self.responses = responses
        self.requests: list[object] = []

    def __call__(self, request, timeout: int = 30):
        key = (request.get_method(), request.full_url)
        self.requests.append(SimpleNamespace(request=request, timeout=timeout))
        response = self.responses[key]
        if isinstance(response, Exception):
            raise response
        return response


class Chat2APITransportTests(unittest.TestCase):
    def _build_client(self, opener: FakeOpener) -> OpenAICompatibleClient:
        return OpenAICompatibleClient(
            base_url="http://chat2api.local/v1",
            timeout_seconds=12,
            api_key="secret-token",
            opener=opener,
        )

    def test_health_check_passes_with_model_list(self) -> None:
        opener = FakeOpener(
            responses={
                ("GET", "http://chat2api.local/v1/models"): FakeResponse(
                    body={
                        "object": "list",
                        "data": [
                            {"id": "qwen3-coder", "object": "model", "owned_by": "openai"},
                            {"id": "deepseek-v4-pro", "object": "model", "owned_by": "openai"},
                        ],
                    }
                )
            }
        )
        client = self._build_client(opener)
        result = health_check(client=client)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "healthy")
        self.assertEqual(result["details"]["model_count"], 2)
        self.assertEqual(opener.requests[0].timeout, 12)

    def test_list_models_returns_normalized_models(self) -> None:
        opener = FakeOpener(
            responses={
                ("GET", "http://chat2api.local/v1/models"): FakeResponse(
                    body={
                        "object": "list",
                        "data": [{"id": "kimi-k2.6", "object": "model", "owned_by": "openai"}],
                    }
                )
            }
        )
        client = self._build_client(opener)
        result = list_models(client=client)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["model_count"], 1)
        self.assertEqual(result["models"][0]["id"], "kimi-k2.6")

    def test_send_battle_request_uses_single_mock_transport_request(self) -> None:
        opener = FakeOpener(
            responses={
                ("POST", "http://chat2api.local/v1/chat/completions"): FakeResponse(
                    body={
                        "id": "chatcmpl-123",
                        "object": "chat.completion",
                        "model": "qwen3-coder",
                        "choices": [
                            {
                                "index": 0,
                                "finish_reason": "stop",
                                "message": {"role": "assistant", "content": "BATTLE_VALIDATION_OK qwen3-coder"},
                            }
                        ],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
                    }
                )
            }
        )
        client = self._build_client(opener)
        request = BattleTransportRequest(
            model="qwen3-coder",
            messages=[{"role": "user", "content": "Return exactly one line: BATTLE_VALIDATION_OK qwen3-coder"}],
            request_id="run-001",
            max_output_tokens=32,
            timeout_seconds=12,
            metadata={"purpose": "battle_connectivity_validation", "risk": "green"},
        )
        result = send_battle_request(request, client=client)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["model"], "qwen3-coder")
        self.assertEqual(result["content"], "BATTLE_VALIDATION_OK qwen3-coder")
        self.assertEqual(result["request"]["model"], "qwen3-coder")
        self.assertEqual(len(opener.requests), 1)

    def test_timeout_is_mapped_to_transport_timeout_error(self) -> None:
        opener = FakeOpener(
            responses={
                ("GET", "http://chat2api.local/v1/models"): TimeoutError("timed out"),
            }
        )
        client = self._build_client(opener)
        with self.assertRaises(TransportTimeoutError):
            client.list_models()

    def test_unavailable_is_mapped_to_transport_unavailable_error(self) -> None:
        opener = FakeOpener(
            responses={
                ("GET", "http://chat2api.local/v1/models"): HTTPError(
                    "http://chat2api.local/v1/models",
                    503,
                    "Service Unavailable",
                    hdrs=None,
                    fp=None,
                )
            }
        )
        client = self._build_client(opener)
        with self.assertRaises(TransportUnavailableError):
            client.list_models()

    def test_non_json_body_raises_transport_error_without_jsondecodeerror(self) -> None:
        opener = FakeOpener(
            responses={
                ("GET", "http://chat2api.local/v1/models"): RawResponse(
                    body=b"<html><body>Service Unavailable</body></html>",
                    status=200,
                    headers={"Content-Type": "text/html"},
                )
            }
        )
        client = self._build_client(opener)
        with self.assertRaises(TransportError) as ctx:
            client.list_models()
        self.assertNotIsInstance(ctx.exception, json.JSONDecodeError)
        self.assertIn("valid JSON", str(ctx.exception))
        self.assertNotIn("Service Unavailable", str(ctx.exception))

    def test_normalize_response_keeps_sanitized_summary(self) -> None:
        payload = {
            "status_code": 200,
            "response_headers": {"Authorization": "Bearer secret", "Content-Type": "application/json"},
            "id": "chatcmpl-abc",
            "model": "deepseek-v4-pro",
            "choices": [{"finish_reason": "stop", "message": {"content": "OK"}}],
            "usage": {"total_tokens": 4},
        }
        result = normalize_response(payload, response_type="chat", request_model="deepseek-v4-pro", request_id="rid-1")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["content"], "OK")
        self.assertNotIn("Authorization", result["response_headers"])
        self.assertEqual(result["request_id"], "rid-1")


if __name__ == "__main__":
    unittest.main()
