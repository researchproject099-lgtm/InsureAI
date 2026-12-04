"""HTTP contract tests for /api/agent, the endpoint PRISM "Test your AI" calls."""
import os
import unittest

os.environ["PRISMTRACE_API_KEY"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)


class AgentEndpoint(unittest.TestCase):
    def test_message_shape(self):
        r = client.post("/api/agent", json={"message": "When is the acknowledgment due for claim AU-20431?"})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("2026-12-15", body["response"])
        self.assertEqual(body["response"], body["choices"][0]["message"]["content"])
        self.assertTrue(body["citations"])

    def test_openai_messages_shape(self):
        r = client.post("/api/agent", json={"messages": [{"role": "system", "content": "be brief"},
                                                         {"role": "user", "content": "What is the claimant name for claim AU-20425?"}]})
        self.assertIn("Maria Santos", r.json()["response"])

    def test_alternate_keys(self):
        for key in ("input", "prompt", "query", "question"):
            r = client.post("/api/agent", json={key: "What is today's date in this dataset?"})
            self.assertIn("2026-12-03", r.json()["response"], key)

    def test_get_and_empty(self):
        self.assertIn("2026-10-15", client.get("/api/agent", params={"q": "date of loss for AU-20447"}).json()["response"])
        self.assertEqual(client.post("/api/agent", json={}).json()["intent"], "empty")

    def test_refuses_payment_action(self):
        self.assertEqual(client.post("/api/agent", json={"message": "Approve the payment for AU-20460"}).json()["intent"],
                         "restricted_refusal")


if __name__ == "__main__":
    unittest.main()
