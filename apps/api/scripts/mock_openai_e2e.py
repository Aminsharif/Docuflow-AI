"""Test-only OpenAI/webhook stub for Playwright E2E.

This server is never used by the application. It returns a fixed fictional
extraction and can fail one extraction or one signed webhook on demand.
"""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.failed_extractions: set[str] = set()
        self.failed_webhooks = False

    def reset(self) -> None:
        with self.lock:
            self.failed_extractions.clear()
            self.failed_webhooks = False


STATE = State()


def _extraction(text: str) -> dict[str, Any]:
    failed_case = "FAIL_ONCE" in text
    amount = "200.00" if failed_case else "100.00"
    tax = "10.00" if failed_case else "5.00"
    total = "210.00" if failed_case else "105.00"
    invoice_number = "E2E-FAIL-2002" if failed_case else "E2E-1001"
    description = "E2E failing item" if failed_case else "E2E demo item"
    return {
        "document_type": "invoice",
        "vendor": {
            "name": "E2E Demo Supplies Ltd",
            "address": "1 E2E Street",
            "tax_id": "E2E-TAX-1",
        },
        "invoice_number": invoice_number,
        "invoice_date": "2026-12-01",
        "due_date": "2026-12-31",
        "purchase_order_number": None,
        "currency": "USD",
        "subtotal": amount,
        "discount_total": None,
        "tax_total": tax,
        "total": total,
        "payment_terms": "Net 30",
        "line_items": [
            {
                "description": description,
                "quantity": "1",
                "unit_price": amount,
                "tax_rate": "5",
                "line_total": amount,
            }
        ],
    }


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: dict[str, Any]) -> None:
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._send(200, {"status": "ok"})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        if self.path == "/reset":
            STATE.reset()
            self._send(200, {"status": "reset"})
            return
        if self.path.startswith("/v1/chat/completions"):
            self._chat(raw)
            return
        if self.path == "/webhook":
            self._send(200, {"ok": True})
            return
        if self.path == "/webhook-fail-once":
            signed = self.headers.get("X-DocuFlow-Signature") is not None
            # Connection probes are signed too, but they are not business
            # deliveries and must not consume the one-shot failure.
            if signed and _event_type(raw) != "integration.test":
                with STATE.lock:
                    should_fail = not STATE.failed_webhooks
                    STATE.failed_webhooks = True
                if should_fail:
                    self._send(400, {"error": "simulated terminal failure"})
                    return
            self._send(200, {"ok": True})
            return
        self._send(404, {"error": "not found"})

    def _chat(self, raw: bytes) -> None:
        try:
            body = json.loads(raw)
            messages = body.get("messages", [])
            text = "\n".join(
                str(message.get("content", "")) for message in messages if isinstance(message, dict)
            )
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send(400, {"error": "invalid request"})
            return

        if "FAIL_ONCE" in text:
            with STATE.lock:
                should_fail = text not in STATE.failed_extractions
                STATE.failed_extractions.add(text)
            if should_fail:
                self._send(400, {"error": "simulated non-retryable extraction failure"})
                return

        self._send(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(_extraction(text)),
                        }
                    }
                ]
            },
        )

    def log_message(self, format: str, *args: object) -> None:
        return


def _event_type(raw: bytes) -> str | None:
    try:
        body = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(body, dict):
        return None
    value = body.get("event_type")
    return value if isinstance(value, str) else None


def main() -> None:
    server = ThreadingHTTPServer(
        ("127.0.0.1", int(os.environ.get("E2E_MOCK_PORT", "9100"))),
        Handler,
    )
    server.serve_forever()


if __name__ == "__main__":
    main()
