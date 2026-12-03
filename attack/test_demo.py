import unittest

try:
    from .demo import make_log, run_demo
    from .rules import detect_ping
except ImportError:
    from demo import make_log, run_demo
    from rules import detect_ping


class AttackTests(unittest.TestCase):
    def test_normal_input_no_alert(self):
        for ip in ("127.0.0.1", "not-an-ip", "identity", None):
            self.assertIsNone(detect_ping(make_log(ip)))

    def test_attack_creates_high_alert(self):
        payload = "127.0.0.1;whoami"
        alert = detect_ping(make_log(payload))
        self.assertEqual(alert["severity"], "HIGH")
        self.assertEqual(alert["evidence"], payload)
        self.assertEqual(alert["rule_ids"], ["ATTACK-001", "ATTACK-002"])

    def test_bad_data(self):
        self.assertIsNone(detect_ping("bad log"))
        self.assertIsNone(detect_ping({"endpoint": "/api/ping", "input": 123}))
        self.assertIsNone(detect_ping({"endpoint": "/health", "input": ";whoami"}))

    def test_simulated_demo(self):
        result = run_demo(show=False)
        self.assertEqual(result["logs"], 5)
        self.assertEqual(result["alerts"], 1)
        self.assertFalse(result["blocked_after_recovery"])


if __name__ == "__main__":
    unittest.main()
