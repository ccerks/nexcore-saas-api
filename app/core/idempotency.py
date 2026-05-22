import json
from typing import Callable
from fastapi import Request, Response, HTTPException, status
from fastapi.routing import APIRoute

from app.core.redis_client import redis_client

class IdempotentRoute(APIRoute):
    def get_route_handler(self) -> Callable:
        original_route_handler = super().get_route_handler()

        async def custom_route_handler(request: Request) -> Response:
            idempotency_key = request.headers.get("Idempotency-Key")

            if not idempotency_key or request.method not in ["POST", "PATCH", "DELETE"]:
                return await original_route_handler(request)

            # Extract tenant_id or user_id for isolation (from JWT payload if available)
            user_id = "anonymous"
            if request.state and hasattr(request.state, "user"):
                user_id = str(request.state.user.id)
            
            redis_key = f"idempotency:{user_id}:{idempotency_key}"

            # Check if key exists
            cached_data = await redis_client.get(redis_key)
            if cached_data:
                cached_data = json.loads(cached_data)
                
                if cached_data.get("status") == "in_progress":
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Duplicate request detected: Previous request is still processing."
                    )
                
                if cached_data.get("status") == "completed":
                    # Reconstruct the original response
                    response_body = cached_data.get("body", "")
                    status_code = cached_data.get("status_code", 200)
                    headers = cached_data.get("headers", {})
                    
                    return Response(
                        content=response_body,
                        status_code=status_code,
                        headers=headers,
                        media_type=headers.get("content-type", "application/json")
                    )

            # Lock the request
            await redis_client.set(
                redis_key,
                json.dumps({"status": "in_progress"}),
                ex=60 # 1 minute max lock to prevent deadlocks
            )

            try:
                # Execute original handler
                response: Response = await original_route_handler(request)
                
                # Cache the successful response (TTL 24h)
                response_data = {
                    "status": "completed",
                    "status_code": response.status_code,
                    "headers": dict(response.headers),
                    "body": response.body.decode("utf-8") if isinstance(response.body, bytes) else response.body
                }
                
                await redis_client.set(
                    redis_key,
                    json.dumps(response_data),
                    ex=86400 # 24 hours
                )
                
                return response
                
            except Exception as e:
                # If exception happens, delete the lock so client can retry
                await redis_client.delete(redis_key)
                raise e

        return custom_route_handler
