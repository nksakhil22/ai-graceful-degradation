import json
import os
import urllib.error
import urllib.request


def send_request(method: str, url: str, payload: dict | None = None):
    # This helper executes HTTP calls and returns status/body for both expected
    # and intentionally failing requests without terminating the whole script.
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
    # This output formatter makes endpoint pass/fail checks easy to scan.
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
    # Calls each GET/POST endpoint once for success and once for intentional fail.
    base = os.getenv("BASE_URL", f"http://localhost:{os.getenv('USER_SERVICE_PORT', '8001')}")

    print("=== user-service endpoint calls ===\n")

    print_result("GET /health/live success", "GET", f"{base}/health/live")
    print_result("GET /health/live fail (wrong method)", "POST", f"{base}/health/live")

    print_result("GET /health/ready success", "GET", f"{base}/health/ready")
    print_result("GET /health/ready fail (wrong method)", "POST", f"{base}/health/ready")

    print_result("GET / success", "GET", f"{base}/")
    print_result("GET / fail (wrong method)", "POST", f"{base}/")

    create_status, create_body = print_result(
        "POST /users/{id} success",
        "POST",
        f"{base}/users/1",
        {"name": "Test User"},
    )
    print_result(
        "POST /users/{id} fail (invalid schema)",
        "POST",
        f"{base}/users/test-invalid",
        {"bad_field": "x"},
    )

    user_id = "1"
    if create_status in (200, 201):
        try:
            user_id = json.loads(create_body).get("id", user_id)
        except Exception:
            pass

    print_result("GET /users/{id} success", "GET", f"{base}/users/{user_id}")
    print_result(
        "GET /users/{id} fail (not found)", "GET", f"{base}/users/does-not-exist"
    )


if __name__ == "__main__":
    main()
