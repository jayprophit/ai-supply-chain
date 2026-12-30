"""HTTP API + static file server for ASCM (stdlib http.server)."""
from __future__ import annotations

import json
import mimetypes
import os
import re
from threading import RLock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__
from .service import ServiceError, SupplyChainService


class Api:
    """Transport-agnostic router. Tests can call handle() directly."""

    def __init__(self, service: SupplyChainService):
        self.svc = service
        self._request_lock = RLock()

    # -- helpers ---------------------------------------------------------- #
    @staticmethod
    def _int(value, name="id"):
        try:
            return int(value)
        except (TypeError, ValueError):
            raise ServiceError(f"Invalid {name}", 422)

    def handle(self, method: str, path: str, query: dict | None = None, body: dict | None = None):
        query = query or {}
        body = body or {}
        path = path.rstrip("/") or "/"
        parts = [p for p in path.split("/") if p]
        try:
            with self._request_lock:
                status, payload = self._route(method.upper(), parts, query, body)
        except ServiceError as exc:
            return exc.status, {"ok": False, "error": exc.message}
        except Exception as exc:  # pragma: no cover - defensive
            return 500, {"ok": False, "error": f"Internal error: {exc}"}
        return status, payload

    def _route(self, method, parts, query, body):
        svc = self.svc
        if not parts or parts[0] != "api":
            return 404, {"ok": False, "error": "Not found"}

        seg = parts[1:]
        limit = self._int(query.get("limit", 60), "limit") if "limit" in query else 60

        if method == "GET":
            if seg == ["health"]:
                return 200, {"ok": True, "status": "healthy", "service": "ascm", "version": __version__}
            if seg == ["overview"]:
                return 200, {"ok": True, "data": svc.overview()}
            if seg == ["suppliers"]:
                return 200, {"ok": True, "data": svc.list_suppliers()}
            if seg == ["products"]:
                return 200, {"ok": True, "data": svc.list_products()}
            if seg == ["projects"]:
                return 200, {"ok": True, "data": svc.list_projects()}
            if seg == ["requirements"]:
                return 200, {"ok": True, "data": svc.list_requirements()}
            if len(seg) == 3 and seg[0] == "requirements" and seg[2] == "analysis":
                analysis = svc.analyze_requirement(self._int(seg[1]))
                if not analysis:
                    raise ServiceError("Requirement not found", 404)
                return 200, {"ok": True, "data": analysis}
            if seg == ["rfqs"]:
                return 200, {"ok": True, "data": svc.list_rfqs()}
            if len(seg) == 2 and seg[0] == "rfqs":
                detail = svc.rfq_detail(self._int(seg[1]))
                if not detail:
                    raise ServiceError("RFQ not found", 404)
                return 200, {"ok": True, "data": detail}
            if seg == ["orders"]:
                return 200, {"ok": True, "data": svc.list_orders()}
            if seg == ["approvals"]:
                return 200, {"ok": True, "data": svc.list_approvals()}
            if seg == ["inventory"]:
                return 200, {"ok": True, "data": svc.list_inventory()}
            if seg == ["inventory", "proposals"]:
                return 200, {"ok": True, "data": svc.inventory_proposals()}
            if seg == ["stock-movements"]:
                inv_id = self._int(query["inventory_id"]) if "inventory_id" in query else None
                return 200, {"ok": True, "data": svc.stock_movements(inv_id, limit)}
            if seg == ["shipments"]:
                return 200, {"ok": True, "data": svc.list_shipments()}
            if seg == ["robots"]:
                return 200, {"ok": True, "data": svc.list_robots()}
            if seg == ["robot-tasks"]:
                return 200, {"ok": True, "data": svc.list_robot_tasks()}
            if seg == ["devices"]:
                return 200, {"ok": True, "data": svc.list_devices()}
            if seg == ["protocols"]:
                return 200, {"ok": True, "data": svc.list_protocols()}
            if seg == ["policies"]:
                return 200, {"ok": True, "data": svc.policy_rows()}
            if seg == ["events"]:
                return 200, {"ok": True, "data": svc.events(limit)}
            if seg == ["audit"]:
                return 200, {"ok": True, "data": svc.audit(limit)}
            if seg == ["ip-registry"]:
                return 200, {"ok": True, "data": svc.ip_registry()}
            if seg == ["report"]:
                return 200, {"ok": True, "data": svc.report_meta()}
            if seg == ["channels"]:
                return 200, {"ok": True, "data": svc.list_channels()}
            if seg == ["marketplace-offers"]:
                pid = self._int(query["product_id"], "product_id") if "product_id" in query else None
                return 200, {"ok": True, "data": svc.list_marketplace_offers(pid)}
            if seg == ["workers"]:
                return 200, {"ok": True, "data": svc.list_workers()}
            if seg == ["labour-bookings"]:
                return 200, {"ok": True, "data": svc.list_labour_bookings()}
            if seg == ["delivery-services"]:
                return 200, {"ok": True, "data": svc.list_delivery_services()}
            if seg == ["commerce", "summary"]:
                return 200, {"ok": True, "data": svc.commerce_summary()}
            if seg == ["market", "signals"]:
                return 200, {"ok": True, "data": svc.list_market_signals()}
            if seg == ["market", "advice"]:
                if "product_id" not in query:
                    raise ServiceError("product_id is required", 422)
                data = svc.price_advice(
                    self._int(query["product_id"], "product_id"), query.get("qty", 1),
                    required_by=query.get("required_by") or None, channel_id=query.get("channel_id"),
                    lat=query.get("lat"), lon=query.get("lon"))
                return 200, {"ok": True, "data": data}
            if seg == ["fulfilment", "options"]:
                if "product_id" not in query:
                    raise ServiceError("product_id is required", 422)
                try:
                    qty = float(query.get("qty", 1) or 1)
                except (TypeError, ValueError):
                    raise ServiceError("qty must be numeric", 422)
                data = svc.fulfilment_options(
                    self._int(query["product_id"], "product_id"), qty,
                    channel_id=query.get("channel_id"), required_by=query.get("required_by") or None,
                    lat=query.get("lat"), lon=query.get("lon"))
                return 200, {"ok": True, "data": data}
            if seg == ["sales-orders"]:
                return 200, {"ok": True, "data": svc.list_sales_orders()}
            if seg == ["rental-agreements"]:
                return 200, {"ok": True, "data": svc.list_rental_agreements()}
            if seg == ["subscriptions"]:
                return 200, {"ok": True, "data": svc.list_subscriptions()}
            if seg == ["contracts"]:
                return 200, {"ok": True, "data": svc.list_contracts()}
            if seg == ["returns"]:
                return 200, {"ok": True, "data": svc.list_returns_full()}
            if seg == ["quarantine"]:
                return 200, {"ok": True, "data": svc.list_quarantine(query.get("status"))}
            if seg == ["suppliers", "scorecards"]:
                return 200, {"ok": True, "data": svc.list_scorecards()}
            if len(seg) == 3 and seg[0] == "suppliers" and seg[2] == "scorecard":
                return 200, {"ok": True, "data": svc.supplier_scorecard(self._int(seg[1]))}
            if seg == ["supplier-applications"]:
                return 200, {"ok": True, "data": svc.list_supplier_applications()}
            if seg == ["price-alerts"]:
                return 200, {"ok": True, "data": svc.list_price_alerts(query.get("status"))}
            if seg == ["price-history"]:
                pid = self._int(query["product_id"], "product_id") if "product_id" in query else None
                return 200, {"ok": True, "data": svc.list_price_history(pid, limit)}
            if seg == ["dispatches"]:
                return 200, {"ok": True, "data": svc.list_dispatches()}
            if seg == ["commitment-reconciliation"]:
                return 200, {"ok": True, "data": svc.list_commitment_reconciliation()}
            if len(seg) == 3 and seg[0] == "inventory" and seg[2] == "commitments":
                return 200, {"ok": True, "data": svc.inventory_commitments(self._int(seg[1]))}
            if seg == ["jurisdictions"]:
                return 200, {"ok": True, "data": svc.list_jurisdictions()}
            if len(seg) == 3 and seg[0] == "products" and seg[2] == "lifecycle":
                return 200, {"ok": True, "data": svc.get_product_lifecycle(self._int(seg[1]))}
            if seg == ["stock-batches"]:
                pid = self._int(query["product_id"], "product_id") if "product_id" in query else None
                return 200, {"ok": True, "data": svc.list_stock_batches(pid)}
            if seg == ["recalls"]:
                return 200, {"ok": True, "data": svc.list_recalls()}
            if seg == ["integration", "systems"]:
                return 200, {"ok": True, "data": svc.list_integration_systems()}
            if seg == ["integration", "contracts"]:
                return 200, {"ok": True, "data": svc.integration_contracts()}
            if seg == ["integration", "outbox"]:
                return 200, {"ok": True, "data": svc.list_integration_outbox(limit)}
            if seg == ["recommerce"]:
                return 200, {"ok": True, "data": svc.list_recommerce()}
            if seg == ["surplus"]:
                return 200, {"ok": True, "data": svc.surplus_opportunities()}
            if len(seg) == 2 and seg[0] == "sales-orders":
                d = svc._sales_order_detail(self._int(seg[1]))
                if not d:
                    raise ServiceError("Sales order not found", 404)
                return 200, {"ok": True, "data": d}
            return 404, {"ok": False, "error": "Endpoint not found"}

        if method == "POST":
            if seg == ["requirements"]:
                return 201, {"ok": True, "data": svc.create_requirement(body)}
            if len(seg) == 3 and seg[0] == "requirements" and seg[2] == "procure":
                return 201, {"ok": True, "data": svc.create_rfq(self._int(seg[1]))}
            if len(seg) == 3 and seg[0] == "rfqs" and seg[2] == "simulate-bid":
                return 200, {"ok": True, "data": svc.simulate_bid(self._int(seg[1]))}
            if len(seg) == 3 and seg[0] == "rfqs" and seg[2] == "award":
                bid_id = self._int(body.get("bid_id"), "bid_id")
                return 200, svc.award_rfq(self._int(seg[1]), bid_id)
            if len(seg) == 3 and seg[0] == "orders" and seg[2] == "approve":
                return 200, svc.approve_order(self._int(seg[1]), body.get("actor") or "J. Powell")
            if len(seg) == 3 and seg[0] == "orders" and seg[2] == "reject":
                return 200, svc.reject_order(self._int(seg[1]), body.get("actor") or "J. Powell",
                                             body.get("reason") or "Rejected by approver")
            if len(seg) == 3 and seg[0] == "orders" and seg[2] == "receive":
                return 200, svc.receive_order(self._int(seg[1]))
            if len(seg) == 3 and seg[0] == "inventory" and seg[2] == "replenish":
                return 200, svc.replenish(self._int(seg[1]))
            if len(seg) == 3 and seg[0] == "inventory" and seg[2] == "adjust":
                return 200, svc.adjust_inventory(self._int(seg[1]), body.get("delta"),
                                                 body.get("reason") or "Manual adjustment")
            if len(seg) == 3 and seg[0] == "robots" and seg[2] == "assign":
                return 200, svc.assign_robot(self._int(seg[1]), body)
            if seg == ["protocols", "select"]:
                return 200, {"ok": True, "data": svc.select_protocol(body)}
            if seg == ["twin", "simulate"]:
                return 200, {"ok": True, "data": svc.twin_simulate(body)}
            if seg == ["policies"]:
                if "key" not in body:
                    raise ServiceError("key is required", 422)
                return 200, svc.update_policy(body["key"], body.get("value"))
            if seg == ["logistics", "route"]:
                return 200, {"ok": True, "data": svc.route_plan(body)}
            if seg == ["demo", "reset"]:
                svc.reset()
                return 200, {"ok": True, "message": "Demo data reset"}
            if seg == ["sales-orders"]:
                return 201, {"ok": True, "data": svc.create_sales_order(body)}
            if len(seg) == 3 and seg[0] == "sales-orders" and seg[2] == "fulfil":
                return 200, svc.fulfil_sales_order(self._int(seg[1]), body)
            if len(seg) == 3 and seg[0] == "workers" and seg[2] == "book":
                return 200, svc.book_worker(self._int(seg[1]), body)
            if len(seg) == 3 and seg[0] == "workers" and seg[2] == "release":
                return 200, svc.release_worker(self._int(seg[1]))
            if len(seg) == 3 and seg[0] == "rental-agreements" and seg[2] == "return":
                return 200, svc.return_rental(self._int(seg[1]), body)
            if len(seg) == 3 and seg[0] == "subscriptions" and seg[2] == "status":
                return 200, svc.subscription_action(self._int(seg[1]), body)
            if len(seg) == 3 and seg[0] == "subscriptions" and seg[2] == "deliver":
                return 200, svc.deliver_subscription(self._int(seg[1]))
            if seg == ["contracts"]:
                return 201, {"ok": True, "data": svc.create_contract(body)}
            if len(seg) == 3 and seg[0] == "contracts" and seg[2] == "calloff":
                return 200, svc.calloff_contract(self._int(seg[1]), body)
            if seg == ["returns"]:
                result = svc.create_return(body)
                return (409 if result.get("code") == "RETURN_QUANTITY_EXCEEDED" else 201), result
            if len(seg) == 3 and seg[0] == "returns" and seg[2] == "approve":
                return 200, svc.approve_return(self._int(seg[1]), body.get("actor") or "J. Powell")
            if len(seg) == 3 and seg[0] == "returns" and seg[2] == "reject":
                return 200, svc.reject_return(self._int(seg[1]), body.get("actor") or "J. Powell", body.get("reason") or "Rejected")
            if len(seg) == 3 and seg[0] == "recommerce" and seg[2] == "reconcile":
                return 200, svc.reconcile_listing(self._int(seg[1]), body)
            if seg == ["stock-batches"]:
                return 201, svc.add_stock_batch(body)
            if seg == ["recalls"]:
                return 201, svc.issue_recall(body)
            if len(seg) == 3 and seg[0] == "recalls" and seg[2] == "close":
                return 200, svc.close_recall(self._int(seg[1]))
            if seg == ["inventory", "allocate"]:
                return 200, svc.allocate_stock(body)
            if len(seg) == 3 and seg[0] == "inventory" and seg[2] == "hold":
                return 200, svc.set_warehouse_hold(self._int(seg[1]), body)
            if seg == ["dispatch"]:
                return 201, svc.dispatch_stock(body)
            if len(seg) == 3 and seg[0] == "dispatches" and seg[2] == "receipt":
                return 201, svc.record_receipt(self._int(seg[1]), body)
            if seg == ["commitment-overlaps"]:
                return 201, svc.add_commitment_overlap(body)
            if len(seg) == 3 and seg[0] == "commitment-overlaps" and seg[2] == "release":
                return 200, svc.release_commitment_overlap(self._int(seg[1]))
            if len(seg) == 3 and seg[0] == "reservations" and seg[2] == "release":
                return 200, svc.release_reservation(self._int(seg[1]))
            if len(seg) == 3 and seg[0] == "quarantine" and seg[2] == "resolve":
                return 200, svc.resolve_quarantine(self._int(seg[1]), body)
            if seg == ["suppliers", "onboard"]:
                return 201, svc.onboard_supplier(body)
            if len(seg) == 3 and seg[0] == "supplier-applications" and seg[2] == "decide":
                return 200, svc.decide_supplier_application(self._int(seg[1]), body)
            if seg == ["price-alerts", "scan"]:
                return 200, svc.scan_price_alerts()
            if len(seg) == 3 and seg[0] == "price-alerts" and seg[2] == "ack":
                return 200, svc.ack_price_alert(self._int(seg[1]), body)
            if len(seg) == 4 and seg[0] == "integration" and seg[1] == "systems" and seg[3] == "ping":
                return 200, svc.ping_integration_system(seg[2])
            if seg == ["integration", "invoke"]:
                return 200, svc.invoke_integration(body)
            if len(seg) == 3 and seg[0] == "surplus" and seg[2] == "act":
                return 200, svc.act_surplus(self._int(seg[1]), body)
            return 404, {"ok": False, "error": "Endpoint not found"}

        return 405, {"ok": False, "error": "Method not allowed"}


def make_handler(api: Api, static_dir: str | None = None):
    static_root = os.path.abspath(static_dir) if static_dir else None

    class Handler(BaseHTTPRequestHandler):
        server_version = "ASCM/1.0"

        def log_message(self, fmt, *args):  # quiet by default
            if os.environ.get("ASCM_VERBOSE"):
                super().log_message(fmt, *args)

        def _send_json(self, status, payload):
            raw = json.dumps(payload, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            self.wfile.write(raw)

        def _send_file(self, file_path):
            ctype = mimetypes.guess_type(file_path)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            try:
                with open(file_path, "rb") as fh:
                    data = fh.read()
            except OSError:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        def _serve(self, method):
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            if path.startswith("/api/"):
                length = int(self.headers.get("Content-Length") or 0)
                body = {}
                if length:
                    raw = self.rfile.read(length)
                    try:
                        body = json.loads(raw.decode("utf-8") or "{}")
                    except (ValueError, UnicodeDecodeError):
                        self._send_json(400, {"ok": False, "error": "Invalid JSON body"})
                        return
                query = {k: v[-1] for k, v in parse_qs(parsed.query).items()}
                status, payload = api.handle(method, path, query, body if isinstance(body, dict) else {})
                self._send_json(status, payload)
                return

            if method != "GET":
                self._send_json(405, {"ok": False, "error": "Method not allowed"})
                return
            if not static_root:
                self._send_json(404, {"ok": False, "error": "Static frontend not configured"})
                return
            rel = path.lstrip("/") or "index.html"
            candidate = os.path.abspath(os.path.join(static_root, rel))
            if not (candidate == static_root or candidate.startswith(static_root + os.sep)):
                self.send_error(403)
                return
            if os.path.isdir(candidate):
                candidate = os.path.join(candidate, "index.html")
            if not os.path.isfile(candidate):
                # SPA-style fallback for extension-less paths
                if "." not in os.path.basename(rel):
                    candidate = os.path.join(static_root, "index.html")
                else:
                    self.send_error(404)
                    return
            self._send_file(candidate)

        def do_GET(self):
            self._serve("GET")

        def do_POST(self):
            self._serve("POST")

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

    return Handler


def serve(service: SupplyChainService, host="127.0.0.1", port=8787, static_dir=None):
    api = Api(service)
    httpd = ThreadingHTTPServer((host, port), make_handler(api, static_dir))
    return httpd
