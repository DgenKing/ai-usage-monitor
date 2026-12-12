import io
import json
import time
import unittest
from unittest.mock import Mock, patch

from usage_monitor import providers as api
from usage_monitor.core import Limit, Problem


class CodexTests(unittest.TestCase):
    def test_protocol(self):
        proc = Mock(stdin=io.StringIO(), stdout=io.StringIO(
            '{"id":1,"result":{}}\n{"method":"event"}\n{"id":2,"result":{"answer":1}}\n'))
        self.assertEqual(api.rpc_read(proc), {"answer": 1})
        methods = [json.loads(s)["method"] for s in proc.stdin.getvalue().splitlines()]
        self.assertEqual(methods, ["initialize", "initialized", "account/rateLimits/read"])

    def test_models_and_window_order(self):
        base = {"primary": {"usedPercent": 0, "windowDurationMins": 10080},
                "secondary": {"usedPercent": 65, "windowDurationMins": 300, "resetsAt": 99}}
        special = {"limitName": "Model", "primary": {"usedPercent": 5, "windowDurationMins": 15}}
        rows = api.codex_limits({"rateLimits": base,
                                 "rateLimitsByLimitId": {"codex": base, "test": special}})
        self.assertEqual(len(rows), 3)
        self.assertIn(Limit("5 hours", 65, 99), rows)
        self.assertIn(Limit("Model · 15 min", 5), rows)
        self.assertIn(Limit("Weekly", 0), rows)

    def test_missing_is_unavailable(self):
        with self.assertRaises(Problem):
            api.codex_limits({"rateLimits": {"primary": None}})

    def test_redacted_errors(self):
        for message, label in (("401", "Sign in"), ("retry-after: 450", "Throttled"),
                               ("DNS failure", "Offline"), ("bad schema", "Unavailable")):
            issue = api.failure(message + " private")
            self.assertEqual(issue.message, label)
            self.assertNotIn("private", str(issue))
            if label == "Throttled":
                self.assertEqual(issue.retry_after, 450)


class ClaudeTests(unittest.TestCase):
    def setUp(self):
        self.cache = {"fetchedAtMs": time.time() * 1000, "utilization": {
            "five_hour": {"utilization": 10, "resets_at": "2028-01-01T01:00:00+01:00"},
            "seven_day": {"utilization": 40}, "seven_day_sonnet": {"utilization": 55},
        }}
        self.report = ("Current session: 10% used · resets\nCurrent week (all models): 40% used\n"
                       "Current week (Sonnet only): 55% used\nWhat's contributing\n90% advice")

    def test_only_subscription_rows(self):
        sample = api.claude_limits(self.cache, self.report)
        self.assertEqual(sample.at, self.cache["fetchedAtMs"] / 1000)
        self.assertEqual(sample.limits, (Limit("5 hours", 10, 1830297600),
                                         Limit("Weekly", 40), Limit("Sonnet · Weekly", 55)))

    def test_never_use_advice(self):
        with self.assertRaises(Problem):
            api.claude_limits(self.cache, "What's contributing\n100% advice")

    def test_disagreeing_readings(self):
        with self.assertRaisesRegex(Problem, "Data mismatch"):
            api.claude_limits(self.cache, self.report.replace("10%", "11%"))

    def test_wrong_account(self):
        with patch.object(api, "read", return_value={"oauthAccount": {"accountUuid": "a"},
                                                     "cachedUsageUtilization": {"accountUuid": "b"}}):
            self.assertIsNone(api.claude_cache())

    @patch.object(api, "executable", return_value=__file__)
    def test_local_command_only(self, _):
        api.check_version.cache_clear()
        result = dict(num_turns=0, duration_api_ms=0, total_cost_usd=0, result=self.report)
        with patch.object(api, "invoke", side_effect=["2.1.332", json.dumps(result)]) as call, \
                patch.object(api, "claude_cache", return_value=self.cache):
            self.assertEqual(len(api.claude().limits), 3)
            args = call.call_args.args[0]
            self.assertIn("--safe-mode", args)
            self.assertEqual(args[-2:], ["-p", "/usage"])
        api.check_version.cache_clear()
        with patch.object(api, "invoke", return_value="1.0.0") as call:
            self.assertIsInstance(api.fetch(api.claude), Problem)
            call.assert_called_once()

    @patch.object(api, "executable", return_value=__file__)
    def test_activity_guard(self, _):
        api.check_version.cache_clear()
        with patch.object(api, "invoke", side_effect=["2.1.332", '{"num_turns":1}']):
            self.assertEqual(api.fetch(api.claude).message, "Unexpected activity")
