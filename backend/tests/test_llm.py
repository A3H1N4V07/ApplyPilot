import asyncio
import os
import unittest
from unittest import mock

import httpx
from fastapi import HTTPException

from app import llm


class FakeClient:
    """Stands in for httpx.AsyncClient and plays back scripted provider answers."""
    script: list = []
    seen: list = []

    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, headers=None, json=None):
        FakeClient.seen.append(dict(json))   # a copy: the caller may change its payload afterwards
        item = FakeClient.script.pop(0) if FakeClient.script else (200, {"x": 1}, {})
        status, body, headers = item
        content = {"choices": [{"message": {"content": __import__("json").dumps(body)}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
        return httpx.Response(status, json=content if status == 200 else {}, headers=headers)


ENV = {"LLM_API_KEY": "k", "LLM_MODEL": "main-model", "LLM_FAST_MODEL": "fast-model", "LLM_RPM": "2",
       "LLM_MAX_WAIT": "30", "LLM_CACHE_SECONDS": "60", "LLM_BASE_URL": "https://provider.example/v1"}


class ProviderLayerTests(unittest.TestCase):
    def setUp(self):
        patches = [mock.patch.dict(os.environ, ENV), mock.patch("app.llm.httpx.AsyncClient", FakeClient)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        FakeClient.script, FakeClient.seen = [], []
        self.clock = [1000.0]
        self.slept: list[float] = []

        async def fake_sleep(seconds):
            self.slept.append(seconds)
            self.clock[0] += seconds

        for p in [mock.patch("app.llm._now", lambda: self.clock[0]), mock.patch("app.llm._sleep", fake_sleep)]:
            p.start()
            self.addCleanup(p.stop)
        llm.reset()

    def call(self, user="q", **kw):
        return asyncio.run(llm.chat_json("sys", user, **kw))

    def test_identical_prompts_are_served_from_the_cache(self):
        self.assertEqual(self.call("same"), {"x": 1})
        self.assertEqual(self.call("same"), {"x": 1})
        self.assertEqual(len(FakeClient.seen), 1)
        self.assertEqual((llm.usage.calls, llm.usage.cache_hits), (1, 1))

    def test_cache_can_be_skipped_and_expires(self):
        patch = mock.patch.dict(os.environ, {"LLM_RPM": "0"})   # no spacing here, only the cache is under test
        patch.start()
        self.addCleanup(patch.stop)
        self.call("a", cache=False)
        self.call("a", cache=False)
        self.assertEqual(len(FakeClient.seen), 2)
        self.call("b")
        self.clock[0] += 61
        self.call("b")
        self.assertEqual(len(FakeClient.seen), 4)

    def test_calls_are_spaced_to_the_per_minute_limit(self):
        with mock.patch.dict(os.environ, {"LLM_MAX_WAIT": "120"}):
            for i in range(3):
                self.call(f"p{i}")
        self.assertEqual(len(FakeClient.seen), 3)
        self.assertEqual(len(self.slept), 1)                # third call waited for a slot
        self.assertAlmostEqual(self.slept[0], 60, delta=1)
        self.assertGreater(llm.usage.queued_seconds, 50)

    def test_a_queue_longer_than_the_limit_fails_clearly(self):
        with mock.patch.dict(os.environ, {"LLM_MAX_WAIT": "5"}):
            self.call("a")
            self.call("b")
            with self.assertRaises(HTTPException) as ctx:
                self.call("c")
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertIn("calls per minute", ctx.exception.detail)

    def test_fast_tier_uses_the_fast_model(self):
        self.call("x", tier="fast")
        self.call("y")
        self.assertEqual([p["model"] for p in FakeClient.seen], ["fast-model", "main-model"])

    def test_busy_provider_is_retried_and_counted(self):
        FakeClient.script = [(503, {}, {}), (200, {"ok": True}, {})]
        self.assertEqual(self.call("busy"), {"ok": True})
        self.assertEqual((llm.usage.retries, llm.usage.calls), (1, 2))

    def test_429_honours_retry_after_then_reports_quota(self):
        FakeClient.script = [(429, {}, {"retry-after": "7"}), (429, {}, {})]
        with self.assertRaises(HTTPException) as ctx:
            self.call("quota")
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertIn(7.0, self.slept)
        self.assertEqual(llm.usage.rate_limited, 2)

    def test_a_timeout_fails_once_instead_of_repeating_the_request(self):
        class Slow(FakeClient):
            async def post(self, url, headers=None, json=None):
                FakeClient.seen.append(json)
                raise httpx.ReadTimeout("slow")
        with mock.patch("app.llm.httpx.AsyncClient", Slow):
            with self.assertRaises(HTTPException) as caught:
                self.call("slow")
        self.assertEqual(caught.exception.status_code, 504)
        self.assertEqual(len(FakeClient.seen), 1)

    def test_reasoning_effort_is_sent_and_dropped_for_models_that_reject_it(self):
        FakeClient.script = [(400, {}, {}), (200, {"x": 1}, {})]
        self.assertEqual(self.call("effort", effort="low"), {"x": 1})
        self.assertEqual(FakeClient.seen[0].get("reasoning_effort"), "low")
        self.assertNotIn("reasoning_effort", FakeClient.seen[1])

    def test_env_setting_overrides_the_call_default_effort(self):
        patch = mock.patch.dict(os.environ, {"LLM_REASONING_EFFORT": "none"})
        patch.start()
        self.addCleanup(patch.stop)
        self.call("env", effort="low")
        self.assertEqual(FakeClient.seen[0]["reasoning_effort"], "none")

    def test_tokens_are_counted_and_status_reports_settings(self):
        self.call("t")
        info = llm.status()
        self.assertEqual((info["usage"]["prompt_tokens"], info["usage"]["completion_tokens"]), (10, 5))
        self.assertEqual((info["model"], info["fast_model"], info["rpm"]), ("main-model", "fast-model", 2))
        self.assertNotIn("k", [v for v in info.values() if isinstance(v, str) and v == "k"])


if __name__ == "__main__":
    unittest.main()
