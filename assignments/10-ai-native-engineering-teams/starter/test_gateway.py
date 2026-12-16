"""Unit tests for gateway_app.py routing, fallback loop guards, and cost calculation.

Run with:
    python -m unittest test_gateway.py -v
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

import gateway_app


def _fake_response(text: str, prompt_tokens: int = 100, completion_tokens: int = 50) -> dict:
    return {
        "choices": [{"message": {"content": text}}],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }


class TestGatewayRoutingAndFallback(unittest.TestCase):
    def test_route_easy_uses_easy_model(self) -> None:
        with patch("gateway_app.litellm.completion", return_value=_fake_response("positive")) as mock_comp:
            out = gateway_app.route("easy", "Great product!")

        self.assertEqual(out, "positive")
        mock_comp.assert_called_once()
        self.assertEqual(mock_comp.call_args.kwargs["model"], gateway_app.EASY_MODEL)

    def test_route_hard_uses_hard_model(self) -> None:
        with (
            patch("gateway_app.litellm.completion", return_value=_fake_response("Check for empty list.")) as mock_comp,
            patch("gateway_app.litellm.completion_cost", return_value=0.000155),
        ):
            out = gateway_app.route("hard", "def avg(xs): return sum(xs) / len(xs)")

        self.assertEqual(out, "Check for empty list.")
        mock_comp.assert_called_once()
        self.assertEqual(mock_comp.call_args.kwargs["model"], gateway_app.HARD_MODEL)

    def test_route_unknown_task_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            gateway_app.route("medium", "hello")

    def test_primary_error_falls_back_to_fallback_model(self) -> None:
        side_effects = [
            RuntimeError("503 Service Unavailable"),
            _fake_response("Recovered via fallback"),
        ]
        with patch("gateway_app.litellm.completion", side_effect=side_effects) as mock_comp:
            metrics = gateway_app.call_model_with_metrics(gateway_app.HARD_MODEL, "Explain bug")

        self.assertEqual(metrics.output, "Recovered via fallback")
        self.assertTrue(metrics.fallback_used)
        self.assertEqual(metrics.requested_model, gateway_app.HARD_MODEL)
        self.assertEqual(metrics.used_model, gateway_app.FALLBACK_MODEL)
        self.assertIn("RuntimeError", metrics.fallback_reason or "")
        self.assertEqual(mock_comp.call_count, 2)
        self.assertEqual(mock_comp.call_args_list[0].kwargs["model"], gateway_app.HARD_MODEL)
        self.assertEqual(mock_comp.call_args_list[1].kwargs["model"], gateway_app.FALLBACK_MODEL)

    def test_primary_timeout_falls_back_to_fallback_model(self) -> None:
        side_effects = [
            TimeoutError("Request timed out after 60s"),
            _fake_response("Fallback after timeout"),
        ]
        with patch("gateway_app.litellm.completion", side_effect=side_effects) as mock_comp:
            out = gateway_app.call_model(gateway_app.HARD_MODEL, "Explain bug")

        self.assertEqual(out, "Fallback after timeout")
        self.assertEqual(mock_comp.call_count, 2)

    def test_loop_guard_when_primary_equals_fallback(self) -> None:
        with patch("gateway_app.litellm.completion", side_effect=RuntimeError("Ollama down")) as mock_comp:
            with self.assertRaises(RuntimeError):
                gateway_app.call_model(gateway_app.FALLBACK_MODEL, "hello")

        # Must NOT recurse when primary == FALLBACK_MODEL.
        self.assertEqual(mock_comp.call_count, 1)

    def test_loop_guard_when_both_primary_and_fallback_fail(self) -> None:
        side_effects = [
            TimeoutError("Cloud timeout"),
            ConnectionError("Local Ollama unreachable"),
        ]
        with patch("gateway_app.litellm.completion", side_effect=side_effects) as mock_comp:
            with self.assertRaises(ConnectionError):
                gateway_app.call_model(gateway_app.HARD_MODEL, "Explain bug")

        # Exactly 2 attempts: primary once, fallback once, then raise.
        self.assertEqual(mock_comp.call_count, 2)

    def test_cost_calculation_local_vs_cloud(self) -> None:
        resp = _fake_response("ok", prompt_tokens=1_000, completion_tokens=500)
        local_cost = gateway_app.estimate_cost_usd("ollama/llama3.1:8b", resp, 1_000, 500)
        self.assertEqual(local_cost, 0.0)

        # Fallback pricing check: Gemini 3.5 Flash-Lite ($0.30/1M in, $2.50/1M out).
        with patch("gateway_app.litellm.completion_cost", side_effect=Exception("not mapped")):
            cloud_cost = gateway_app.estimate_cost_usd("gemini/gemini-3.5-flash-lite", resp, 1_000, 500)
        expected = (1_000 * 0.30 + 500 * 2.50) / 1_000_000.0
        self.assertAlmostEqual(cloud_cost, expected, places=9)


if __name__ == "__main__":
    unittest.main()
