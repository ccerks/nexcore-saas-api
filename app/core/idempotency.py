import hashlib
import json
import logging
from typing import Callable
import jwt
from fastapi import Request, Response, HTTPException, status
from fastapi.routing import APIRoute
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.redis_client import redis_client

logger = logging.getLogger(__name__)


def _resolve_caller_scope(request: Request) -> str:
    """Derives a stable caller scope from the JWT subject, Bearer token hash, or client IP."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        try:
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
            subject = payload.get("sub")
            if subject:
                return f"user:{hashlib.sha256(str(subject).encode('utf-8')).hexdigest()[:16]}"
        except jwt.PyJWTError:
            pass
        return f"token:{hashlib.sha256(token.encode('utf-8')).hexdigest()[:16]}"

    client_ip = request.client.host if request.client else "unknown"
    return f"ip:{hashlib.sha256(client_ip.encode('utf-8')).hexdigest()[:16]}"

class IdempotentRoute(APIRoute):
    def get_route_handler(self) -> Callable:
        original_route_handler = super().get_route_handler()

        async def custom_route_handler(request: Request) -> Response:
            idempotency_key = request.headers.get("Idempotency-Key")

            if not idempotency_key or request.method not in ["POST", "PATCH", "DELETE"]:
                return await original_route_handler(request)

            caller_scope = _resolve_caller_scope(request)
            redis_key = f"idempotency:{caller_scope}:{idempotency_key}"

            try:
                cached_data = await redis_client.get(redis_key)
            except RedisError as exc:
                logger.error("Redis read failed for idempotency key %s: %s", redis_key, exc)
                return await original_route_handler(request)

            if cached_data:
                cached_data = json.loads(cached_data)

                if cached_data.get("status") == "in_progress":
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Duplicate request detected: Previous request is still processing."
                    )

                if cached_data.get("status") == "completed":
                    response_body = cached_data.get("body", "")
                    status_code = cached_data.get("status_code", 200)
                    headers = cached_data.get("headers", {})

                    return Response(
                        content=response_body,
                        status_code=status_code,
                        headers=headers,
                        media_type=headers.get("content-type", "application/json")
                    )

            try:
                await redis_client.set(
                    redis_key,
                    json.dumps({"status": "in_progress"}),
                    ex=60
                )
            except RedisError as exc:
                logger.error("Redis lock failed for idempotency key %s: %s", redis_key, exc)
                return await original_route_handler(request)

            try:
                response: Response = await original_route_handler(request)

                response_data = {
                    "status": "completed",
                    "status_code": response.status_code,
                    "headers": dict(response.headers),
                    "body": response.body.decode("utf-8") if isinstance(response.body, bytes) else response.body
                }

                try:
                    await redis_client.set(
                        redis_key,
                        json.dumps(response_data),
                        ex=86400
                    )
                except RedisError as exc:
                    logger.error("Redis cache write failed for idempotency key %s: %s", redis_key, exc)

                return response

            except Exception:
                try:
                    await redis_client.delete(redis_key)
                except RedisError as redis_exc:
                    logger.error("Redis lock cleanup failed for idempotency key %s: %s", redis_key, redis_exc)
                raise

        return custom_route_handler
