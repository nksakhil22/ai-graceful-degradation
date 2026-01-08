import json
import os
import urllib.error
import urllib.request


def send_request(method: str, url: str, payload: dict | None = None):
    # This helper normalizes network responses so test code can validate both
    # normal and intentionally failing calls with the same output format.
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url=url, method=method, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8"), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8"), dict(exc.headers)
    except Exception as exc:
        return 0, str(exc), {}


def print_result(label: str, method: str, url: str, payload: dict | None = None):
    # This wrapper keeps output concise and readable across all endpoint checks.
    status, body, _ = send_request(method, url, payload)
    print(f"[{label}] {method} {url}")
    if payload is not None:
        print(f"  payload={payload}")
    print(f"  status={status}")
    print(f"  body={body}\n")
    return status, body


def main():
    # The sequence exercises each GET/POST route with both success and failure.
    base = os.getenv("BASE_URL", f"http://localhost:{os.getenv('PAYMENT_SERVICE_PORT', '8004')}")

    print("=== payment-service endpoint calls ===\n")

    print_result("GET /health/live success", "GET", f"{base}/health/live")
    print_result("GET /health/live fail (wrong method)", "POST", f"{base}/health/live")

    print_result("GET /health/ready success", "GET", f"{base}/health/ready")
    print_result("GET /health/ready fail (wrong method)", "POST", f"{base}/health/ready")

    print_result("GET / success", "GET", f"{base}/")
    print_result("GET / fail (wrong method)", "POST", f"{base}/")

    post_status, post_body = print_result(
        "POST /payments success",
        "POST",
        f"{base}/payments",
        {"order_id": "order-success", "amount": 20},
    )
    print_result(
        "POST /payments fail (invalid schema)",
        "POST",
        f"{base}/payments",
        {"amount": 20},
    )

    payment_id = "pay:order-success"
    if post_status in (200, 201):
        try:
            payment_id = json.loads(post_body).get("id", payment_id)
        except Exception:
            pass

    print_result("GET /payments/{id} success", "GET", f"{base}/payments/{payment_id}")
    print_result(
        "GET /payments/{id} fail (not found)",
        "GET",
        f"{base}/payments/pay:does-not-exist",
    )


if __name__ == "__main__":
    main()
