import stat
import tempfile
import time
import unittest
from pathlib import Path

from usage_monitor.core import (
    Limit, Problem, Sample, State, colour, countdown, dump, read, restore, write,
)


class StateTests(unittest.TestCase):
    def setUp(self):
        self.now = time.time()
        self.state = State()

    def sample(self, percent, reset=600):
        return Sample(self.now, (Limit("5 hours", percent, self.now + reset),))

    def test_idle_active_and_manual(self):
        state = self.state
        self.assertTrue(state.start(self.now))
        self.assertFalse(state.start(self.now, manual=True))
        state.finish(self.sample(1), self.now)
        self.assertFalse(state.start(self.now + 59))
        self.assertTrue(state.start(self.now + 60))
        state.finish(self.sample(2), self.now + 61)
        self.assertEqual(state.sample.limits[0].percent, 2)
        self.assertFalse(state.start(self.now + 62, manual=True))
        self.assertTrue(state.start(self.now + 71, manual=True))

    def test_expiry_offline_recovery(self):
        state = self.state
        state.finish(self.sample(20), self.now)
        for i, issue in enumerate(("Offline", "Sign in", "Timed out", "Unavailable")):
            state.finish(Problem(issue), self.now)
            self.assertEqual(state.status(self.now), issue + " · stale")
            self.assertEqual(state.sample.at, self.now)
            self.assertEqual(state.due - self.now, 60 * 2**i)
        state.start(state.due)
        state.finish(self.sample(21), self.now)
        self.assertEqual(state.status(self.now), "")
        self.assertEqual(state.fails, 0)

    def test_backoff_respected_after_restart(self):
        state = self.state
        state.finish(Problem("Throttled", 600), self.now)
        state = restore(dump({"p": state})["p"])
        self.assertFalse(state.start(self.now + 599, True))
        self.assertTrue(state.start(self.now + 600))

    def test_notifications(self):
        state = self.state
        for percent, count in ((79, 0), (80, 1), (88, 0), (95, 1), (98, 0)):
            alerts = state.finish(self.sample(percent), self.now)
            self.assertEqual(len(alerts), count)
            state = restore(dump({"p": state})["p"])
        self.assertTrue(state.finish(self.sample(80, 3600), self.now))

    def test_expired_data_is_not_zero_or_a_new_alert(self):
        sample = self.sample(96, 10)
        self.assertFalse(self.state.finish(sample, self.now + 10))
        self.assertEqual(self.state.status(self.now + 10), "Stale")
        self.assertEqual(self.state.sample.limits[0].percent, 96)
        self.assertTrue(self.sample(2).stale(self.now + 150))

    def test_bad_values(self):
        for value in (None, float("nan"), -1, 101, False, "99"):
            with self.assertRaises(ValueError):
                Limit("Weekly", value)
        self.assertIsNone(restore({"sample": {"at": "bad"}}).sample)

    def test_countdown(self):
        for seconds, label in ((0, "Reset due"), (1, "1s"), (59, "59s"),
                               (60, "1m"), (61, "2m"), (3600, "1h 00m"),
                               (90061, "1d 1h 02m")):
            self.assertEqual(countdown(self.now + seconds, self.now), label)
        self.assertEqual(countdown(None, 0), "No reset time")

    def test_colours(self):
        self.assertEqual([colour(p) for p in (0, 69.99, 70, 89.99, 90, 100)],
                         ["green"] * 2 + ["amber"] * 2 + ["red"] * 2)

    def test_private_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data" / "test"
            self.state.finish(self.sample(51), self.now)
            write(path, dump({"p": self.state}))
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(restore(read(path)["p"]).sample, self.state.sample)
            path.write_text("{")
            self.assertEqual(read(path), {})
