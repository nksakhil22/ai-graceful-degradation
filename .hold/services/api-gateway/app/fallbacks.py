import json
from typing import Any
from fastapi.responses import JSONResponse

async def fallback_users():
    """
    Graceful degradation for users.
    How: Returns a static 'guest' JSON.
    Why: Allows UI to render a profile even if user-service is offline.
    """
    return JSONResponse(
        status_code=200,
        content={"id": "guest", "name": "guest", "guest": True},
        headers={"x-fallback": "users"}
    )

async def fallback_products(redis_client: Any, path: str):
    """
    Graceful degradation for products.
    How: Tries to fetch item from Redis (cached by product-service).
    Why: The catalog is the most critical part of the demo; it must always show data.
    """
    # `path` is everything after `/products` — empty for the list endpoint,
    # otherwise the product id. product-service writes two key shapes:
    #   - `products:all`  → whole catalog (warmed at service startup)
    #   - `product:{id}`  → individual rows (write-through on read)
    product_id = path.strip('/').split('/')[-1] if path.strip('/') else ""
    try:
        if product_id:
            cached = await redis_client.get(f"product:{product_id}")
        else:
            cached = await redis_client.get("products:all")
        if cached:
            return JSONResponse(
                status_code=200,
                content=json.loads(cached),
                headers={"x-fallback": "products-cache"},
            )
    except Exception:
        pass
    return JSONResponse(
        status_code=200,
        content={"message": "Product data from cache", "items": []},
        headers={"x-fallback": "products-static"},
    )

async def fallback_orders(redis_client: Any, request_data: dict):
    """
    Graceful degradation for orders.
    How: Queues the request body into a Redis list.
    Why: Prevents loss of sales during service outages.
    """
    try:
        await redis_client.lpush("orders:pending", json.dumps(request_data))
    except Exception:
        pass
    return JSONResponse(
        status_code=202,
        content={"status": "accepted", "message": "Order queued for processing"},
        headers={"x-fallback": "orders"}
    )

async def fallback_payments(redis_client: Any, request_data: dict):
    """
    Graceful degradation for payments.
    How: Flags the order in Redis for manual review.
    Why: Avoids blocking the checkout flow if the payment processor is down.
    """
    order_id = request_data.get("order_id")
    if order_id:
        try:
            await redis_client.set(f"order:{order_id}:status", "pending_manual")
        except Exception:
            pass
    return JSONResponse(
        status_code=202,
        content={"message": "Order marked as pending_manual"},
        headers={"x-fallback": "payments"}
    )