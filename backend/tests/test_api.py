import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm.api import Api, make_handler  # noqa: E402
from ascm.service import SupplyChainService  # noqa: E402


class ApiRoutingTests(unittest.TestCase):
    def setUp(self):
        self.svc = SupplyChainService(":memory:")
        self.api = Api(self.svc)

    def tearDown(self):
        self.svc.close()

    def test_health_and_unknown(self):
        status, payload = self.api.handle("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        status, payload = self.api.handle("GET", "/api/nope")
        self.assertEqual(status, 404)
        self.assertFalse(payload["ok"])
        status, _ = self.api.handle("DELETE", "/api/overview")
        self.assertEqual(status, 405)

    def test_get_collections(self):
        for path in ("/api/overview", "/api/suppliers", "/api/products", "/api/projects", "/api/requirements",
                     "/api/rfqs", "/api/orders", "/api/approvals", "/api/inventory", "/api/inventory/proposals",
                     "/api/shipments", "/api/robots", "/api/devices", "/api/protocols", "/api/policies",
                     "/api/events", "/api/audit", "/api/ip-registry", "/api/report", "/api/stock-movements"):
            status, payload = self.api.handle("GET", path)
            self.assertEqual(status, 200, path)
            self.assertTrue(payload["ok"], path)

    def test_analysis_endpoint(self):
        status, payload = self.api.handle("GET", "/api/requirements/1/analysis")
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["recommended"]["supplier"]["name"], "SteelCore Fabrication")
        status, _ = self.api.handle("GET", "/api/requirements/999/analysis")
        self.assertEqual(status, 404)

    def test_post_requirement_and_procure(self):
        status, payload = self.api.handle("POST", "/api/requirements", {}, {
            "project_id": 2, "product_id": 1008, "qty": 4, "min_quality": 0.8})
        self.assertEqual(status, 201)
        req_id = payload["data"]["requirement"]["id"]
        status, payload = self.api.handle("POST", f"/api/requirements/{req_id}/procure", {}, {})
        self.assertEqual(status, 201)
        rfq_id = payload["data"]["rfq"]["id"]
        status, payload = self.api.handle("POST", f"/api/rfqs/{rfq_id}/simulate-bid", {}, {})
        self.assertEqual(status, 200)
        self.assertIn("new_bid_id", payload["data"])
        status, bid_payload = self.api.handle("GET", f"/api/rfqs/{rfq_id}")
        bid = next(b for b in bid_payload["data"]["bids"] if b["status"] == "received")
        status, payload = self.api.handle("POST", f"/api/rfqs/{rfq_id}/award", {}, {"bid_id": bid["id"]})
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])

    def test_post_validation_errors(self):
        status, payload = self.api.handle("POST", "/api/requirements", {}, {"project_id": 1})
        self.assertEqual(status, 422)
        self.assertFalse(payload["ok"])
        status, _ = self.api.handle("POST", "/api/rfqs/1/award", {}, {})
        self.assertEqual(status, 422)

    def test_twin_protocol_and_route_endpoints(self):
        status, payload = self.api.handle("POST", "/api/twin/simulate", {}, {"scenario": "supplier_failure", "magnitude": 0.5})
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["scenario"], "supplier_failure")
        status, payload = self.api.handle("POST", "/api/protocols/select", {}, {"environment": "urban", "profile": "balanced"})
        self.assertEqual(status, 200)
        self.assertTrue(payload["data"]["ranked"])
        status, payload = self.api.handle("POST", "/api/logistics/route", {}, {"stops": [{"name": "A", "lat": 53.4, "lon": -2.3}]})
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["stops"], 1)

    def test_policy_update_via_api(self):
        status, payload = self.api.handle("POST", "/api/policies", {}, {"key": "auto_approve_limit", "value": "750"})
        self.assertEqual(status, 200)
        row = next(r for r in payload["policies"] if r["key"] == "auto_approve_limit")
        self.assertEqual(row["value"], "750.0")
        status, _ = self.api.handle("POST", "/api/policies", {}, {"key": "nope", "value": "1"})
        self.assertEqual(status, 404)


class LiveServerTests(unittest.TestCase):
    """Spins up the real HTTP server on an ephemeral localhost port."""

    @classmethod
    def setUpClass(cls):
        cls.static_dir = tempfile.mkdtemp()
        with open(os.path.join(cls.static_dir, "index.html"), "w") as fh:
            fh.write("<!doctype html><title>ASCM test</title><h1>ASCM</h1>")
        cls.svc = SupplyChainService(":memory:")
        cls.api = Api(cls.svc)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.api, cls.static_dir))
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.svc.close()

    def _request(self, path, method="GET", body=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, resp.headers.get("Content-Type", ""), resp.read().decode()
        except urllib.error.HTTPError as err:
            return err.code, err.headers.get("Content-Type", ""), err.read().decode()

    def test_http_get_overview(self):
        status, ctype, body = self._request("/api/overview")
        self.assertEqual(status, 200)
        self.assertIn("application/json", ctype)
        self.assertEqual(json.loads(body)["data"]["kpis"]["suppliers"], 19)

    def test_http_post_roundtrip(self):
        status, _, body = self._request("/api/policies", "POST", {"key": "auto_approve_limit", "value": "300"})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])

    def test_http_static_and_spa_fallback(self):
        status, ctype, body = self._request("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn("ASCM test", body)
        status, _, _ = self._request("/some/route")
        self.assertEqual(status, 200)

    def test_http_path_traversal_blocked(self):
        url = f"http://127.0.0.1:{self.port}/..%2f..%2fetc%2fpasswd"
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                status = resp.status
        except urllib.error.HTTPError as err:
            status = err.code
        self.assertIn(status, (403, 404))


if __name__ == "__main__":
    unittest.main()
