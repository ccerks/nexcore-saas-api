# NexCore SaaS API

[Leia em Português](README-pt.md)

![Version](https://img.shields.io/badge/version-3.2.0-blue.svg)
![Python](https://img.shields.io/badge/Python-3.10+-blue.svg?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-005571?logo=fastapi)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-336791?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-Upstash-DC382D?logo=redis&logoColor=white)
![RabbitMQ](https://img.shields.io/badge/RabbitMQ-CloudAMQP-FF6600?logo=rabbitmq&logoColor=white)
![AWS ECS](https://img.shields.io/badge/AWS_ECS_Fargate-us--east--2-FF9900?logo=amazonaws&logoColor=white)
![AWS S3](https://img.shields.io/badge/AWS_S3-569A31?logo=amazons3&logoColor=white)
![Stripe](https://img.shields.io/badge/Stripe-626CD9?logo=stripe&logoColor=white)
![CI/CD](https://img.shields.io/badge/CI%2FCD-GitHub_Actions-2088FF?logo=githubactions&logoColor=white)

NexCore is a multi-tenant SaaS backend built with FastAPI and PostgreSQL schema-per-tenant physical isolation, deployed on AWS ECS Fargate (`us-east-2`) with event-driven background processing, managed serverless persistence, and automated CI/CD.

## Live Production Endpoints

- **Swagger / OpenAPI:** https://nexcore-api.ccerks.com/docs
- **Health Check:** https://nexcore-api.ccerks.com/health

## Cloud Architecture (AWS `us-east-2`)

- **Compute:** AWS ECS Fargate (`us-east-2`) running a single Task Definition (`nexcore-saas-api-task`) with two containers:
  - `nexcore-api` (`essential: true`): FastAPI / Uvicorn HTTP server on port `8000`, running `alembic upgrade head` on startup.
  - `nexcore-worker` (`essential: false`): Sidecar running `python worker.py`, isolated so transient broker issues do not disrupt API availability.
- **Edge & Security:** Cloudflare Proxy fronting an AWS Application Load Balancer (ALB) with AWS ACM SSL/TLS certificates. Production secrets are injected at runtime from AWS SSM Parameter Store.
- **Database:** Neon Serverless PostgreSQL (direct connection with SSL) using physical schema isolation (`public` for global tenants/users; `tenant_<slug>` per tenant), SQLAlchemy 2.0 connection pooling (`pool_pre_ping=True`, `pool_recycle=300`), and safe transaction rollback before resetting `search_path`.
- **Cache, Rate Limiting & Idempotency:** Upstash Redis over TLS (`rediss://`) backing SlowAPI rate limiting and `IdempotentRoute` response caching scoped per caller (SHA-256 hash of JWT `sub`, Bearer token, or client IP).
- **Messaging & Background Jobs:** CloudAMQP (managed RabbitMQ over `amqps://`) with two durable queues consumed by `nexcore-worker`:
  - `nexcore_notifications`: operational alerts delivered to Discord Webhooks.
  - `nexcore_tasks`: asynchronous orphan asset cleanup on AWS S3.
- **Storage:** AWS S3 (`aioboto3` async upload with server-side magic-byte validation for JPEG, PNG, and WEBP; local filesystem fallback for development).
- **Billing:** Stripe Checkout sessions and HMAC-verified billing webhooks (`checkout.session.completed`, `invoice.payment_succeeded`, `invoice.payment_failed`, `customer.subscription.updated`, `customer.subscription.deleted`).
- **CI/CD & Observability:** GitHub Actions pipeline running Flake8, an 18-test Pytest suite against isolated PostgreSQL/Redis containers, Amazon ECR build/push, and automated ECS Task Definition registration and rolling deploy. Metrics are exposed at `/metrics` for Prometheus/Grafana, and container logs stream to AWS CloudWatch Logs (`/ecs/nexcore-saas-api`, prefixes `api` and `worker`).

```mermaid
flowchart TB
    Client[Client / Browser]
    Cloudflare[Cloudflare Proxy & DNS]
    ALB[AWS ALB + ACM SSL/TLS]

    subgraph ECS["AWS ECS Fargate (us-east-2) — nexcore-saas-api-task"]
        API[nexcore-api<br/>FastAPI / Uvicorn :8000]
        Worker[nexcore-worker<br/>python worker.py]
    end

    SSM[AWS SSM Parameter Store]
    CW[AWS CloudWatch Logs]
    Neon[(Neon Serverless PostgreSQL<br/>public + tenant_slug schemas)]
    Upstash[(Upstash Redis TLS<br/>Rate Limit & Idempotency)]
    CloudAMQP[[CloudAMQP / RabbitMQ TLS<br/>nexcore_notifications & nexcore_tasks]]
    S3[AWS S3 Bucket]
    Stripe[Stripe API & Webhooks]
    Discord[Discord Webhooks]

    Client -->|HTTPS| Cloudflare
    Cloudflare -->|HTTPS / TLS| ALB
    ALB -->|HTTP :8000| API

    SSM -.->|Runtime Secrets| API
    SSM -.->|Runtime Secrets| Worker
    API -.->|Prefix: api| CW
    Worker -.->|Prefix: worker| CW

    API <-->|SQLAlchemy Pool + SSL| Neon
    API <-->|rediss://| Upstash
    API -->|amqps:// Publish| CloudAMQP
    API <-->|Async Upload| S3
    API <-->|Checkout / Customers| Stripe
    Stripe -.->|HMAC Webhooks| API

    CloudAMQP -->|amqps:// Consume| Worker
    Worker -->|Orphan Cleanup| S3
    Worker -->|HTTPS POST| Discord
```

## Database Topology

Global records (`tenants`, `users`) reside in `public`. Each provisioned tenant gets its own schema (`tenant_<slug>`) containing `products`, `product_images`, and `audit_logs`.

```mermaid
erDiagram
    public_TENANTS ||--o{ public_USERS : "has"
    public_TENANTS ||--o{ tenant_slug_PRODUCTS : "owns"
    public_TENANTS ||--o{ tenant_slug_AUDIT_LOGS : "records"
    public_USERS ||--o{ tenant_slug_AUDIT_LOGS : "performs"
    tenant_slug_PRODUCTS ||--o{ tenant_slug_PRODUCTS : "parent/child"
    tenant_slug_PRODUCTS ||--o{ tenant_slug_PRODUCT_IMAGES : "has"

    public_TENANTS {
        uuid id PK
        string name
        string slug
        boolean is_active
        datetime created_at
        string stripe_customer_id
        string stripe_subscription_id
    }

    public_USERS {
        uuid id PK
        uuid tenant_id FK
        string username
        string email
        string hashed_password
        string full_name
        string role
        boolean is_active
        datetime password_expires_at
        datetime created_at
        datetime updated_at
        uuid created_by FK
        uuid updated_by FK
    }

    tenant_slug_PRODUCTS {
        uuid id PK
        bigint friendly_id
        uuid tenant_id FK
        uuid parent_id FK
        string name
        string description
        string sku
        string ean
        boolean is_active
        boolean is_variation
        float price
        float promotional_price
        bigint stock
        bigint reserved_stock
        jsonb attributes
        datetime created_at
        datetime updated_at
        uuid last_updated_by FK
        datetime deleted_at
        uuid last_deleted_by FK
        bigint deactivation_count
    }

    tenant_slug_PRODUCT_IMAGES {
        uuid id PK
        uuid product_id FK
        string url
        string alt_text
        boolean is_main
        datetime created_at
    }

    tenant_slug_AUDIT_LOGS {
        uuid id PK
        uuid tenant_id FK
        uuid user_id FK
        string action
        string entity_name
        string entity_id
        json changes
        datetime created_at
    }
```

## Multi-Tenant Provisioning

`POST /api/v1/tenants/` (restricted to `superadmin`) provisions a tenant record, Stripe customer, isolated PostgreSQL schema (`tenant_<slug>`), initial master administrator (with a 15-minute temporary password), audit entries, and a Discord operational alert.

The payload accepts optional `master_username` and `master_email` fields:

```json
{
  "name": "Acme Corporation",
  "slug": "acme-corp",
  "master_username": "admin.acme",
  "master_email": "admin@acme-corp.com"
}
```

- **Custom credentials:** When provided, both fields are validated (`slug` regex, username pattern/length, and `EmailStr` format) and checked for uniqueness in `public.users` **before** creating the Stripe customer or PostgreSQL schema, preventing orphan resources.
- **Automatic fallback:** When omitted, the service generates `master_<6-char-hex>` and `master@<slug>.com`.

## Core Capabilities

- **Schema-per-Tenant Isolation:** Request-level `get_tenant_db` dependency routes sessions to `tenant_<slug>` and safely resets `search_path` to `public` in `finally` (with automatic rollback on failed/aborted transactions).
- **Authentication & RBAC:** Stateless JWT auth with `superadmin`, `admin`, and `user` roles, tenant-scoped authorization on `GET /api/v1/tenants/{tenant_id}`, and audited `x-tenant-id` superadmin impersonation.
- **Product Catalog & Resolution:** CRUD, atomic bulk insert with Free Tier quota checks, soft delete with `PATCH /restore`, 1:N image gallery with magic-byte validation, eager loading via `selectinload`, and flexible lookup by UUID, sequential `friendly_id`, or SKU (`?resolve_by=auto|uuid|friendly_id|sku`).
- **Dashboard Summary:** Aggregated product counts, recently added items (ordered by `created_at`), and recent audit logs in a single endpoint (`/api/v1/dashboard/summary`).
- **Network Resilience:** Caller-scoped Redis idempotency (`Idempotency-Key` header on `POST`/`PATCH`/`DELETE`), SlowAPI rate limiting, and SQLAlchemy `pool_pre_ping`/`pool_recycle` for serverless PostgreSQL.

## Local Development

### Prerequisites

- Docker and Docker Compose (v2)
- Optional: Stripe CLI for local webhook forwarding

### Setup

1. Clone the repository and create your local environment file:
   ```bash
   git clone https://github.com/ccerks/nexcore-saas-api.git
   cd nexcore-saas-api
   cp .env.example .env
   ```
2. Start the local stack (`api`, `worker`, `db`, `redis`, `rabbitmq`, `prometheus`, `grafana`):
   ```bash
   docker compose up --build -d
   ```
3. Initialize base tables in `public` and apply Alembic migrations:
   ```bash
   docker compose exec api python scripts/init_db.py
   docker compose exec api alembic upgrade head
   ```
4. Create a global Superadmin account:
   ```bash
   docker compose run --rm api python scripts/create_superadmin.py
   ```
5. Optionally provision a sample tenant and master admin via CLI:
   ```bash
   docker compose exec api python scripts/create_admin.py
   ```

The API runs at `http://localhost:8000` and Swagger UI at `http://localhost:8000/docs`.

### Running Tests

Run the 18-test Pytest suite against the local Docker PostgreSQL (`nexcore_test`) and Redis containers:

```bash
docker compose exec api python -m pytest tests/ -v
```

> Do not run `pytest` against a production `DATABASE_URL` or `REDIS_URL`; fixtures create/drop `nexcore_test` and flush the configured Redis database between tests.

### Stripe Local Webhook Testing

```bash
stripe listen --forward-to localhost:8000/api/v1/payments/webhook
```

### Local Observability (Prometheus & Grafana)

- Prometheus metrics endpoint: `http://localhost:8000/metrics`
- Prometheus UI: `http://localhost:9090`
- Grafana UI: `http://localhost:3000` (default credentials: `admin` / `admin`; configure data source `http://prometheus:9090`).

## AWS Deployment (Adapting for Your Account)

If you fork or clone this repository to deploy on your own AWS account, update the following items before pushing to `main`:

1. **Task Definition (`infrastructure/ecs-task-definition.json`):** Replace the AWS Account ID, region (`us-east-2`), `AWS_S3_BUCKET`, and `STRIPE_PUBLISHABLE_KEY` across both `nexcore-api` and `nexcore-worker` container definitions (including `executionRoleArn`, ECR `image`, SSM `valueFrom` ARNs, and `awslogs-region`).
2. **AWS SSM Parameter Store:** Create the 9 runtime secrets under `/nexcore/prod/`:
   `database_url`, `redis_url`, `secret_key`, `stripe_secret_key`, `stripe_webhook_secret`, `discord_webhook_url`, `aws_access_key_id`, `aws_secret_access_key`, `rabbitmq_url`.
   - Use a **Direct Connection** or **Session Pooler** URI for `database_url` (Transaction Poolers such as PgBouncer transaction mode are incompatible with session-level `SET search_path`).
   - Use a clean TLS URI (`rediss://...`) for `redis_url` and `amqps://...` for `rabbitmq_url`.
3. **GitHub Actions (`.github/workflows/ci.yml`):** Configure repository secrets `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_REGION`, and match the ECR repository (`nexcore-api`), ECS cluster (`nexcore-saas-cluster`), and ECS service (`nexcore-api-service-prod`) to your AWS resources.
4. **Fresh Database Bootstrap:** On a brand-new database, run `python scripts/init_db.py` once to create the base `tenants` and `users` tables in `public` before `alembic upgrade head`.

## Project Structure

```text
app/
├── api/             # FastAPI routers and dependencies
├── core/            # Settings, JWT security, rate limiter, Redis client, idempotency
├── db/              # SQLAlchemy engine, session factory, and search_path reset
├── models/          # SQLAlchemy ORM models
├── schemas/         # Pydantic v2 request/response contracts
├── services/        # Business logic (tenants, users, products, dashboard, Stripe, S3, MQ)
└── main.py          # FastAPI application entrypoint
alembic/             # Multi-tenant Alembic configuration and migrations
infrastructure/      # AWS ECS Fargate Task Definition (nexcore-api + nexcore-worker)
prometheus/          # Prometheus scrape configuration
scripts/             # CLI utilities (init_db, create_superadmin, create_admin)
tests/               # Pytest automated test suite (18 tests)
worker.py            # RabbitMQ consumer for Discord alerts and S3 orphan cleanup
.github/workflows/   # GitHub Actions CI/CD pipeline
```

## Changelog Highlights

- **v3.2.0:** Added optional `master_username`/`master_email` on `POST /api/v1/tenants/` with pre-flight uniqueness checks; added `nexcore-worker` sidecar to ECS Fargate Task Definition (`us-east-2`); hardened `GET /api/v1/tenants/{tenant_id}` RBAC, caller-scoped idempotency, slug regex validation, Neon serverless pooling (`pool_pre_ping`/`pool_recycle`), and safe `search_path` recovery; expanded test suite to 18 tests.
- **v3.1.1:** CloudAMQP integration, Stripe webhook billing lifecycle, and flexible product lookup (`resolve_by`).
- **v3.0.0:** Prometheus `/metrics` instrumentation and Redis-backed idempotency middleware.
- **v2.0.0:** Schema-per-tenant PostgreSQL isolation, dynamic Alembic schema routing, RabbitMQ messaging, and S3 storage strategy.

---

Maintained by [Caio Cerqueira](https://github.com/ccerks).
