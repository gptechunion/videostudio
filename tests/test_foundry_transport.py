import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from pipeline import Production
from studio import ENV


class TransportTest(unittest.TestCase):
    def test_retry_uses_real_adapter_and_role(self):
        body = {
            "choices": [
                {"finish_reason": "stop", "message": {"content": '{"text":"Свет."}'}}
            ],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3},
        }
        usage = []
        transport = Production(
            None, {}, {}, lambda *args: usage.append(args), lambda: None
        )
        with (
            patch.dict(
                ENV,
                VS_FOUNDRY_BASE_URL="https://example.openai.azure.com/openai/v1",
                VS_FOUNDRY_API_KEY="unit-test",
            ),
            patch("providers.azure_foundry.build_opener") as mock,
            patch("pipeline.time.sleep") as wait,
        ):
            client = mock.return_value
            client.open.side_effect = [
                HTTPError("", 429, "busy", {"Retry-After": "2"}, None),
                io.BytesIO(json.dumps(body).encode()),
            ]
            result = transport.model("script", topic="Свет")
            self.assertEqual(result["text"], "Свет.")
            self.assertEqual(wait.call_count, 2)
            self.assertEqual(usage.count(("model_calls", 1)), 2)
            request = client.open.call_args.args[0]
            self.assertEqual(
                request.full_url,
                "https://example.openai.azure.com/openai/v1/chat/completions",
            )
            self.assertEqual(json.loads(request.data)["model"], "DeepSeek-V4-Pro")

    def test_no_auth_retries(self):
        with (
            patch.dict(
                ENV,
                VS_FOUNDRY_BASE_URL="https://example.openai.azure.com/openai/v1",
                VS_FOUNDRY_API_KEY="unit-test",
            ),
            patch("providers.azure_foundry.build_opener") as mock,
        ):
            client = mock.return_value
            client.open.side_effect = HTTPError("", 401, "unauthorized", {}, None)
            with self.assertRaisesRegex(RuntimeError, "HTTP 401"):
                Production(None, {}, {}, lambda *_: None, lambda: None).model(
                    "script", topic="Свет"
                )
            self.assertEqual(client.open.call_count, 1)
