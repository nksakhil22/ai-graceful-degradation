import json
import os
import urllib.error
import urllib.request

import random


def send_request(method: str, url: str, payload: dict | None = None):
    # This helper runs an HTTP call and always returns status/body so both
    # expected successes and expected failures can be reported uniformly.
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
    # This wrapper prints readable test output so engineers can quickly verify
    # which endpoint path passed or failed as intended.
    status, body, headers = send_request(method, url, payload)
    degraded = headers.get("x-degraded")
    print(f"[{label}] {method} {url}")
    if payload is not None:
        print(f"  payload={payload}")
    print(f"  status={status}")
    if degraded:
        print(f"  x-degraded={degraded}")
    print(f"  body={body}\n")
    return status, body


def main():
    # The sequence covers every GET/POST endpoint with one success and one
    # purposely failing request to validate response behavior.
    base = os.getenv("BASE_URL", f"http://localhost:{os.getenv('ORDER_SERVICE_PORT', '8003')}")

    print("=== order-service endpoint calls ===\n")

    print_result("GET /health/live success", "GET", f"{base}/health/live")
    print_result("GET /health/live fail (wrong method)", "POST", f"{base}/health/live")

    print_result("GET /health/ready success", "GET", f"{base}/health/ready")
    print_result("GET /health/ready fail (wrong method)", "POST", f"{base}/health/ready")

    print_result("GET / success", "GET", f"{base}/")
    print_result("GET / fail (wrong method)", "POST", f"{base}/")

    randomizedIDNum = random.randrange(1, 1000000000)
    userIDStr = "u-" + str(randomizedIDNum)
    ok_payload = {"user_id": userIDStr, "items": [{"product_id": "p1", "qty": random.randrange(1, 10)}]}
    create_status, create_body = print_result(
        "POST /orders success", "POST", f"{base}/orders", ok_payload
    )
    print_result(
        "POST /orders fail (invalid schema)",
        "POST",
        f"{base}/orders",
        {"items": [{"product_id": "p1"}]},
    )

    order_id = None
    if create_status in (200, 201):
        try:
            order_id = json.loads(create_body).get("id")
        except Exception:
            order_id = None
    if not order_id:
        order_id = "missing-order"

    print_result("GET /orders/{id} success", "GET", f"{base}/orders/{order_id}")
    print_result(
        "GET /orders/{id} fail (not found)", "GET", f"{base}/orders/does-not-exist"
    )


if __name__ == "__main__":
    main()
