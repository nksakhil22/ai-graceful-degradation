import requests
import time
import json

BASE_URL = "http://localhost:8080"

def test_gateway_metadata():
    """
    Tests the management and health endpoints of the gateway.
    How: Performs GET requests to /health/live, /health/ready, /status, and /metrics.
    Why: Verifies the gateway's own operational endpoints are correctly implemented per contract.
    """
    print("--- Testing Gateway Metadata Endpoints ---")
    
    # Test Liveness
    resp = requests.get(f"{BASE_URL}/health/live")
    print(f"GET /health/live: {resp.status_code} - {resp.json()}")

    # Test Readiness
    resp = requests.get(f"{BASE_URL}/health/ready")
    print(f"GET /health/ready: {resp.status_code} - {resp.json()}")

    # Test Status
    resp = requests.get(f"{BASE_URL}/status")
    print(f"GET /status: {resp.status_code} - {resp.json()}")

    # Test Metrics
    resp = requests.get(f"{BASE_URL}/metrics")
    print(f"GET /metrics: {resp.status_code} (Length: {len(resp.text)})")

def test_proxy_and_fallbacks():
    """
    Tests the proxying capability and fallback mechanisms for each service prefix.
    How: Sends GET/POST requests to defined prefixes (/users, /products, /orders, /payments).
    Why: Confirms that the gateway correctly routes traffic and handles failures via fallbacks.
    """
    print("\n--- Testing Proxy and Resilience Routing ---")
    
    # 1. Users
    resp = requests.get(f"{BASE_URL}/users/1")
    print(f"Proxy GET /users/1: {resp.status_code} - Fallback: {resp.headers.get('x-fallback', 'None')}")

    # 2. GET Case: Products
    resp = requests.get(f"{BASE_URL}/products/")
    print(f"Proxy GET /products/: {resp.status_code} - Fallback: {resp.headers.get('x-fallback', 'None')}")

    # 3. Orders (POST)
    order_payload = {"user_id": "1", "items": ["p1"]}
    resp = requests.post(f"{BASE_URL}/orders/", json=order_payload)
    print(f"Proxy POST /orders/: {resp.status_code} - Fallback: {resp.headers.get('x-fallback', 'None')}")

    # 4. Payments (POST)
    pay_payload = {"order_id": "order123", "amount": 99.99}
    resp = requests.post(f"{BASE_URL}/payments/", json=pay_payload)
    print(f"Proxy POST /payments/: {resp.status_code} - Fallback: {resp.headers.get('x-fallback', 'None')}")

def test_error_handling():
    """
    Tests how the gateway handles invalid requests or non-existent routes.
    How: Sends a request to a non-existent service prefix.
    Why: Ensures the gateway returns a proper 404 when no route match is found.
    """
    print("\n--- Testing Error Handling ---")
    resp = requests.get(f"{BASE_URL}/ghost-service/test")
    print(f"GET /ghost-service/test: {resp.status_code} (Expected 404)")

def test_circuit_breaker_behavior():
    """
    Simulates repeated failures to verify circuit breaker transitions.
    How: Makes 6 sequential requests to a route expected to fail.
    Why: Verifies the 'fail_max=5' requirement where the 6th request should be blocked by an open breaker.
    """
    print("\n--- Testing Breaker State Transition ---")
    for i in range(6):
        resp = requests.get(f"{BASE_URL}/products/999")
        fallback = resp.headers.get('x-fallback')
        print(f"Attempt {i+1}: Status {resp.status_code}, Fallback: {fallback}")
    
    resp = requests.get(f"{BASE_URL}/status")
    state = resp.json()['breakers'].get('products', {}).get('state', 'unknown')
    print(f"Final status for 'products': {state}")

if __name__ == "__main__":
    test_gateway_metadata()
    test_proxy_and_fallbacks()
    test_error_handling()
    test_circuit_breaker_behavior()
