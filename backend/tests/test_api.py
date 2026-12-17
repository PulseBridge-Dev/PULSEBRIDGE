import unittest
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from backend.main import create_app


class ApiContractTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = create_app()

        @app.get("/test/validate")
        def validate(value: int):
            return {"value": value}

        @app.get("/test/unexpected")
        def unexpected():
            raise RuntimeError("private exception detail")

        self.client = AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        )
        self.addAsyncCleanup(self.client.aclose)

    def assert_error(self, response, status, code):
        self.assertEqual(response.status_code, status)
        request_id = response.headers["X-Request-ID"]
        self.assertEqual(UUID(request_id).version, 4)
        error = response.json()["error"]
        self.assertEqual(set(error), {"code", "message", "request_id"})
        self.assertEqual(error["code"], code)
        self.assertTrue(error["message"])
        self.assertEqual(error["request_id"], request_id)

    async def test_health_returns_ok_and_fresh_server_request_ids(self):
        first = await self.client.get("/healthz", headers={"X-Request-ID": "client-supplied"})
        second = await self.client.get("/healthz")
        for response in (first, second):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"status": "ok"})
            self.assertEqual(UUID(response.headers["X-Request-ID"]).version, 4)
        self.assertNotEqual(first.headers["X-Request-ID"], second.headers["X-Request-ID"])

    async def test_missing_route_uses_error_envelope(self):
        self.assert_error(await self.client.get("/missing"), 404, "NOT_FOUND")

    async def test_method_error_preserves_allow_header(self):
        response = await self.client.post("/healthz")
        self.assert_error(response, 405, "METHOD_NOT_ALLOWED")
        self.assertIn("GET", response.headers["Allow"])

    async def test_validation_error_omits_raw_input(self):
        response = await self.client.get("/test/validate?value=private-input")
        self.assert_error(response, 422, "VALIDATION_ERROR")
        self.assertNotIn("private-input", response.text)

    async def test_unexpected_error_is_generic_and_logs_request_id(self):
        with self.assertLogs("pulsebridge.api", level="ERROR") as records:
            response = await self.client.get("/test/unexpected")
        self.assert_error(response, 500, "INTERNAL_SERVER_ERROR")
        self.assertNotIn("private exception detail", response.text)
        self.assertIn(response.headers["X-Request-ID"], records.output[0])
