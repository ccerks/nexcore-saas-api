import logging
import os
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from prometheus_fastapi_instrumentator import Instrumentator

from app.core.limiter import limiter
from app.api import tenant, user, auth, product, payment, audit, dashboard
from app.services.discord import DiscordService

logger = logging.getLogger(__name__)

api_description = """
Multi-tenant SaaS backend built with FastAPI and PostgreSQL schema-per-tenant isolation.

### Core Capabilities
* **Schema Isolation:** Dedicated PostgreSQL schema per tenant with global identity and billing tables in `public`.
* **Authentication & RBAC:** Stateless JWT auth with role-based access control (`superadmin`, `admin`, `user`).
* **Product Resolution:** Flexible lookup by UUID, sequential numeric ID, or SKU (`?resolve_by=`).
* **Aggregated Metrics:** Tenant-scoped dashboard summaries computed directly in PostgreSQL.
* **Billing Lifecycle:** Idempotent Stripe checkout and HMAC-verified webhook processing.
* **Observability:** Prometheus metrics exposed at `/metrics`.
"""

tags_metadata = [
    {"name": "Authentication", "description": "JWT authentication and token issuance."},
    {"name": "Tenants", "description": "Tenant provisioning, lifecycle, and billing status."},
    {"name": "Users", "description": "Tenant-scoped user management and role administration."},
    {"name": "Products", "description": "Catalog CRUD, bulk creation, media management, and soft delete."},
    {"name": "Dashboard", "description": "Aggregated tenant metrics and recent activity."},
    {"name": "Payments & Webhooks", "description": "Stripe Checkout sessions and billing webhooks."},
    {"name": "Audit & Logs", "description": "Tenant audit trail queries."},
]

app = FastAPI(
    title="NexCore SaaS API",
    description=api_description,
    version="3.1.1",
    openapi_url="/api/v1/openapi.json",
    openapi_tags=tags_metadata,
    contact={
        "name": "Backend Engineering",
        "url": "https://github.com/ccerks/nexcore-saas-api",
    },
    license_info={
        "name": "Enterprise License",
    },
)

# Initialize Prometheus Instrumentator
Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)

if os.getenv("STORAGE_TYPE", "local").lower() == "local":
    os.makedirs("uploads/products", exist_ok=True)
    app.mount("/static", StaticFiles(directory="uploads"), name="static")

# Register SlowAPI rate-limit middleware.
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """
    Catches all unhandled exceptions and sanitises the public response.
    """
    safe_summary = (
        f"Path: {request.method} {request.url.path}\n"
        f"Exception type: {type(exc).__name__}\n"
        f"Message: {str(exc)[:200]}"
    )
    DiscordService.send_alert(safe_summary)

    logger.error(
        "Unhandled exception on %s %s",
        request.method,
        request.url.path,
        exc_info=exc,
    )

    return JSONResponse(
        status_code=500,
        content={"detail": "Internal Server Error. Our engineering team has been notified."},
    )


# Router registration
app.include_router(auth.router, prefix="/api/v1/auth", tags=["Authentication"])
app.include_router(tenant.router, prefix="/api/v1/tenants", tags=["Tenants"])
app.include_router(user.router, prefix="/api/v1/users", tags=["Users"])
app.include_router(product.router, prefix="/api/v1/products", tags=["Products"])
app.include_router(dashboard.router, prefix="/api/v1/dashboard", tags=["Dashboard"])
app.include_router(payment.router, prefix="/api/v1/payments", tags=["Payments & Webhooks"])
app.include_router(audit.router, prefix="/api/v1/audit", tags=["Audit & Logs"])


@app.get("/")
async def root() -> dict:
    return {"message": "NexCore API is online and operational."}


@app.get("/health")
async def health_check() -> dict:
    """Liveness probe endpoint consumed by Docker and load balancers."""
    return {"status": "healthy"}
