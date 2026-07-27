import importlib.util
import os
import time
import unittest

from app.security import make_signature


HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None


@unittest.skipUnless(HAS_FASTAPI, "FastAPI dependencies are not installed")
class GatewayIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["MINIMAX_API_KEY"] = "test-key"
        os.environ["DEVICE_SECRETS_JSON"] = '{"robot-test":"' + ("s" * 32) + '"}'
        from fastapi.testclient import TestClient
        from app import main

        class FakeMiniMax:
            async def chat(self, messages):
                assert messages[0]["role"] == "system"
                return '{"speech":"测试通过","expression":"happy"}'

            async def close(self):
                return None

        main.minimax = FakeMiniMax()
        cls.client_class = TestClient
        cls.main = main
        cls.secret = "s" * 32

    def test_health_and_signed_chat(self):
        body = b'{"mode":"assistant","text":"hello"}'
        timestamp = str(int(time.time()))
        nonce = "integration-nonce-0001"
        signature = make_signature(
            self.secret, timestamp, nonce, body
        )
        headers = {
            "Content-Type": "application/json",
            "X-Device-ID": "robot-test",
            "X-Timestamp": timestamp,
            "X-Nonce": nonce,
            "X-Signature": signature,
        }
        with self.client_class(self.main.app) as client:
            self.assertEqual(client.get("/healthz").json(), {"status": "ok"})
            response = client.post("/v1/device/chat", content=body, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["speech"], "测试通过")
        self.assertEqual(response.json()["expression"], "happy")

    def test_unsigned_request_is_rejected(self):
        with self.client_class(self.main.app) as client:
            response = client.post(
                "/v1/device/chat",
                json={"mode": "assistant", "text": "hello"},
            )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "authentication failed")


if __name__ == "__main__":
    unittest.main()
