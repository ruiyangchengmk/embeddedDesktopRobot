import json
import unittest

from app.policy import PolicyError, parse_model_output, validate_request
from app.security import AuthenticationError, DeviceGuard, RateLimitError, make_signature


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.secret = "s" * 32
        self.guard = DeviceGuard({"robot-1": self.secret}, 120, 2, 3)
        self.body = b'{"mode":"assistant","text":"hello"}'

    def authenticate(self, nonce, now=1_800_000_000):
        timestamp = str(int(now))
        signature = make_signature(self.secret, timestamp, nonce, self.body)
        self.guard.authenticate(
            "robot-1", timestamp, nonce, signature, self.body, now=now
        )

    def test_valid_signature(self):
        self.authenticate("nonce-0000000001")

    def test_replay_is_rejected(self):
        self.authenticate("nonce-0000000001")
        with self.assertRaises(AuthenticationError):
            self.authenticate("nonce-0000000001")

    def test_body_tampering_is_rejected(self):
        timestamp = "1800000000"
        signature = make_signature(self.secret, timestamp, "nonce-0000000001", self.body)
        with self.assertRaises(AuthenticationError):
            self.guard.authenticate(
                "robot-1",
                timestamp,
                "nonce-0000000001",
                signature,
                self.body + b" ",
                now=1_800_000_000,
            )

    def test_minute_limit(self):
        self.authenticate("nonce-0000000001")
        self.authenticate("nonce-0000000002")
        with self.assertRaises(RateLimitError):
            self.authenticate("nonce-0000000003")


class PolicyTests(unittest.TestCase):
    def test_valid_sensor_context(self):
        value = validate_request(
            {
                "mode": "status_explain",
                "text": "现在安全吗？",
                "context": {"angle": 90, "distance_cm": 12.345},
            },
            512,
            (),
        )
        self.assertEqual(value.context, {"angle": 90, "distance_cm": 12.35})

    def test_device_cannot_set_model_or_prompt(self):
        with self.assertRaises(PolicyError):
            validate_request(
                {"mode": "assistant", "text": "hi", "model": "other"}, 512, ()
            )

    def test_blocked_term(self):
        with self.assertRaises(PolicyError):
            validate_request(
                {"mode": "assistant", "text": "prefix SECRET suffix"},
                512,
                ("secret",),
            )

    def test_output_is_strict_and_bounded(self):
        result = parse_model_output(
            json.dumps({"speech": "a" * 20, "expression": "invalid"}), 10
        )
        self.assertEqual(result["expression"], "neutral")
        self.assertLessEqual(len(result["speech"]), 10)

    def test_blocked_model_output_is_rejected(self):
        with self.assertRaises(PolicyError):
            parse_model_output(
                '{"speech":"contains SECRET","expression":"neutral"}',
                100,
                ("secret",),
            )


if __name__ == "__main__":
    unittest.main()
