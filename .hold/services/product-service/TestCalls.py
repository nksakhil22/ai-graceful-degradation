import os
import urllib.error
import urllib.request


def send_request(method: str, url: str):
    # This helper runs GET/POST calls and captures HTTPError bodies so negative
    # tests can confirm endpoint failures instead of crashing the script.
    req = urllib.request.Request(url=url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8"), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8"), dict(exc.headers)
    except Exception as exc:
        return 0, str(exc), {}


def print_result(label: str, method: str, url: str):
    # This printer keeps each endpoint check readable and consistent.
    status, body, headers = send_request(method, url)
    degraded = headers.get("x-degraded")
    print(f"[{label}] {method} {url}")
    print(f"  status={status}")
    if degraded:
        print(f"  x-degraded={degraded}")
    print(f"  body={body}\n")


def main():
    # Every GET endpoint has one success and one intentional failure invocation.
    base = os.getenv("BASE_URL", f"http://localhost:{os.getenv('PRODUCT_SERVICE_PORT', '8002')}")

    print("=== product-service endpoint calls ===\n")

    print_result("GET /health/live success", "GET", f"{base}/health/live")
    print_result("GET /health/live fail (wrong method)", "POST", f"{base}/health/live")

    print_result("GET /health/ready success", "GET", f"{base}/health/ready")
    print_result("GET /health/ready fail (wrong method)", "POST", f"{base}/health/ready")

    print_result("GET / success", "GET", f"{base}/")
    print_result("GET / fail (wrong method)", "POST", f"{base}/")

    print_result("GET /products success", "GET", f"{base}/products")
    print_result("GET /products fail (wrong method)", "POST", f"{base}/products")

    print_result("GET /products/{id} success", "GET", f"{base}/products/fallback-1")
    print_result(
        "GET /products/{id} fail (not found)", "GET", f"{base}/products/does-not-exist"
    )


if __name__ == "__main__":
    main()
