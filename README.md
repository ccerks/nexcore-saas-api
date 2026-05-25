# NexCore SaaS API 🚀

[🇧🇷 Leia em Português](README-pt.md)

![Version](https://img.shields.io/badge/version-3.1.1-blue.svg)
![Python](https://img.shields.io/badge/Python-3.10+-blue.svg?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-005571?logo=fastapi)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-336791?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-DC382D?logo=redis&logoColor=white)
![RabbitMQ](https://img.shields.io/badge/RabbitMQ-FF6600?logo=rabbitmq&logoColor=white)
![Prometheus](https://img.shields.io/badge/Prometheus-E6522C?logo=prometheus&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![AWS S3](https://img.shields.io/badge/AWS_S3-569A31?logo=amazons3&logoColor=white)
![AWS ECS](https://img.shields.io/badge/AWS_Fargate-FF9900?logo=amazonaws&logoColor=white)
![Stripe](https://img.shields.io/badge/Stripe-626CD9?logo=Stripe&logoColor=white)
![Pytest](https://img.shields.io/badge/Pytest-Certified-brightgreen.svg?logo=pytest)
![CI/CD](https://img.shields.io/badge/CI%2FCD-GitHub_Actions-2088FF?logo=githubactions&logoColor=white)

NexCore is a robust, production-ready Multi-Tenant SaaS backend. In version 3.1.1, the architecture was elevated with a **Universal Resolver Pattern** and a **fully Event-Driven Cloud-Native deployment**: a dedicated ECS Fargate Worker Service consuming a managed RabbitMQ broker (CloudAMQP), a full Stripe billing lifecycle via Webhooks, and secrets injected at runtime via AWS SSM Parameter Store — ensuring absolute physical data isolation, Edge Security, real-time Observability, and Network Resilience.

## 🏗️ Architecture & Stack
- **Framework:** [FastAPI](https://fastapi.tiangolo.com/) (Async, Type Safety, OpenAPI)
- **Database:** [PostgreSQL](https://www.postgresql.org/) with [SQLAlchemy 2.0](https://www.sqlalchemy.org/)
- **Multi-Tenancy:** Dedicated PostgreSQL Schemas (Physical Isolation)
- **Observability:** Prometheus Metrics & Discord Alerts
- **Testing:** [Pytest](https://docs.pytest.org/) & [Faker](https://faker.readthedocs.io/) (TDD Approach with Dynamic Schema Routing)
- **Migrations:** [Alembic](https://alembic.sqlalchemy.org/) (Dynamic Schema Routing)
- **Cache & Rate Limiting:** [Redis](https://redis.io/)
- **Message Broker:** [RabbitMQ](https://www.rabbitmq.com/) via [CloudAMQP](https://www.cloudamqp.com/) (Managed, Event-Driven — 2 dedicated queues: `nexcore_notifications` & `nexcore_tasks`)
- **Async I/O Storage:** `aiofiles` for non-blocking local media handling
- **Cloud Infrastructure & Storage:** AWS ECS Fargate (Serverless Compute — 2 services: API + Worker), AWS ALB (Load Balancing), AWS ACM (SSL), Cloudflare DNS, AWS S3, AWS SSM Parameter Store, and CloudAMQP
- **Containerization:** [Docker](https://www.docker.com/) & [Docker Compose](https://docs.docker.com/compose/)
- **Validation:** [Pydantic V2](https://docs.pydantic.dev/)
- **Security:** JWT Authentication, Cross-Schema SQL Sniper Queries, and Idempotency Keys (Network Retry Shields)
- **Payments:** [Stripe Python SDK](https://stripe.com/docs/api)

### ☁️ Cloud Architecture & Topology
NexCore operates within a highly available Serverless architecture on AWS, fronted by Cloudflare for edge caching and DDoS protection.

```mermaid
flowchart TB
    Client((Client App / Browser))
    Cloudflare[Cloudflare DNS & WAF]
    ALB[AWS Application Load Balancer]
    
    subgraph "AWS ECS Fargate Cluster (Serverless)"
        API[FastAPI Container]
        Worker[RabbitMQ Worker]
    end
    
    RDS[(PostgreSQL Multi-Tenant)]
    ElastiCache[(Redis Cache & Idempotency)]
    RabbitMQ[[RabbitMQ Message Broker]]
    S3[AWS S3 Bucket]
    Stripe[Stripe Webhooks & API]
    Discord[Discord BI Alerts]
    
    Client -->|HTTPS| Cloudflare
    Cloudflare -->|HTTPS / TLS 1.3| ALB
    ALB -->|Port 8000| API
    
    API <-->|Async Queries| RDS
    API <-->|Rate Limit & Distributed Lock| ElastiCache
    API -->|Publish Events| RabbitMQ
    
    RabbitMQ -->|Consume Events| Worker
    API <-->|Pre-signed URLs / Uploads| S3
    Worker -->|Async Cleanups / Thumbnails| S3
    API <-->|Checkout / Sync| Stripe
    Stripe -.->|Webhooks| API
    Worker -->|BI Analytics| Discord
```

### 🗄️ Database Entity-Relationship (Physical Schema Isolation)
NexCore utilizes a strict multi-dimensional database topology. Global entities reside in the `public` schema, while each tenant gets a dynamically provisioned isolated schema (`tenant_<slug>`). Foreign keys securely cross these boundaries.

```mermaid
erDiagram
    public_TENANTS ||--o{ public_USERS : "has"
    public_TENANTS ||--o{ tenant_slug_PRODUCTS : "manages"
    public_TENANTS ||--o{ tenant_slug_AUDIT_LOGS : "has records"
    public_USERS ||--o{ tenant_slug_AUDIT_LOGS : "performs"
    tenant_slug_PRODUCTS ||--o{ tenant_slug_PRODUCTS : "parent/child"
    tenant_slug_PRODUCTS ||--o{ tenant_slug_PRODUCT_IMAGES : "gallery"

    public_TENANTS {
        uuid id PK
        string name
        string slug
        boolean is_active
        datetime created_at
        string stripe_customer_id "Billing"
        string stripe_subscription_id "Billing"
    }

    public_USERS {
        uuid id PK
        uuid tenant_id FK "Global Anchor"
        string username "Unique Identity"
        string email
        string hashed_password
        string full_name
        string role "RBAC"
        boolean is_active
        datetime password_expires_at
        datetime created_at
        datetime updated_at
        uuid created_by FK
        uuid updated_by FK
    }

    tenant_slug_PRODUCTS {
        uuid id PK
        bigint friendly_id "Auto-increment Sequence"
        uuid tenant_id FK "Cross-Schema Ref"
        uuid parent_id FK "Variations"
        string name
        string description
        string sku "Unique Store Identifier"
        string ean
        boolean is_active "Business State"
        boolean is_variation
        float price
        float promotional_price
        bigint stock
        bigint reserved_stock "Anti-Overselling Guard"
        jsonb attributes
        datetime created_at
        datetime updated_at
        uuid last_updated_by FK
        datetime deleted_at "Soft Delete (Infra State)"
        uuid last_deleted_by FK
        bigint deactivation_count
    }
    
    tenant_slug_PRODUCT_IMAGES {
        uuid id PK
        uuid product_id FK
        string url "S3 Object Link"
        string alt_text
        boolean is_main
        datetime created_at
    }

    tenant_slug_AUDIT_LOGS {
        uuid id PK
        uuid tenant_id FK "Cross-Schema Ref"
        uuid user_id FK "Actor Ref"
        string action "CREATE/UPDATE/DELETE"
        string entity_name
        string entity_id
        json changes "Snapshot"
        datetime created_at
    }
```

## 🌟 Key Features
- **Enterprise Multi-tenancy:** Physical data isolation via dynamically generated PostgreSQL schemas per tenant. Prevents data leakage at the database engine level via a strict `get_tenant_db` dependency router.
- **Universal Resolver Pattern (Clean Code):** Eliminated endpoint redundancy by implementing dynamic route strategies, allowing precise, collision-free resource lookups via UUID, numerical IDs, or exact SKUs using Query Parameters.
- **Network Resilience & Idempotency:** Implemented `IdempotentRoute` Middleware via Redis to cache exact HTTP responses, guaranteeing that critical POST/PATCH operations (e.g. checkouts) are never executed twice during network retries or frontend hiccups.
- **Edge Security & HTTPS:** Production deployment behind an AWS Application Load Balancer with strict SSL/TLS encryption and Cloudflare Proxy.
- **Observability (APM):** Prometheus `/metrics` exposition tracking request latency, status codes, and HTTP method distributions in real-time.
- **Cross-Schema Validation:** Employs raw SQL "Sniper Queries" to validate global states (e.g., Free Tier limits) directly from the `public` schema without losing the tenant's transaction context.
- **Superadmin Impersonation:** Advanced contextual switching (Ephemeral DNA Injection) allowing global superadmins to operate within specific tenant boundaries securely.
- **Continuous Deployment (CI/CD):** Fully automated GitHub Actions workflow targeting Amazon Elastic Container Registry (ECR) and AWS ECS Fargate for zero-downtime rolling updates. Secrets are securely injected in-memory at runtime via AWS SSM Parameter Store.
- **Asynchronous Cloud Storage:** AWS S3 integration fully decoupled via a dedicated ECS Fargate Worker Service (CloudAMQP). Bulk Multipart Form-Data uploads are processed instantly using a flexible Storage Strategy, while S3 asset deletion runs non-blocking in the background.
- **Query Optimization:** Implemented SQLAlchemy Eager Loading (`selectinload`) to eliminate N+1 query bottlenecks on nested 1:N relationships.
- **Payment Gateway & Billing:** Stripe SDK integration for customer provisioning using Atomic Database Transactions, paired with a secure Webhook listener.
- **High-Performance Ingestion (Bulk Insert):** Atomic batch processing for catalogs, ensuring database integrity with automatic full-batch rollbacks on SKU conflicts.
- **Event-Driven Architecture & BI:** Fully decoupled async processing via CloudAMQP (RabbitMQ). A dedicated ECS Fargate Worker Service consumes two queues — `nexcore_notifications` (Discord BI alerts) and `nexcore_tasks` (S3 cleanup). Stripe Webhook events (checkout, payment, cancellation) are processed in real-time and update tenant state atomically.
- **Advanced Catalog:** Complex product management supporting hierarchical SKU variations, JSON-based dynamic attributes, promotional pricing, reserved stock guards, and auto-incrementing friendly IDs via PostgreSQL sequences.
- **Idempotent Soft-Delete & Traceability:** Robust `PATCH /restore` mechanism paired with immutable audit logging stored safely within the tenant's isolated dimension.
- **Backend-For-Frontend (BFF):** Aggregated dashboard metrics endpoint designed to reduce client-side network round-trips and optimize initial load times.
- **Performance & Security:** Global rate limiting using the Sliding Window Counter algorithm via Redis. Centralized exception handler that dispatches real-time stack traces to Discord.

## 🚀 Getting Started

### Prerequisites
- Docker & Docker Compose installed.
- Stripe account (Test Mode Keys).
- AWS Account (ECS Cluster, ALB, ECR Repository, S3 Bucket & IAM Keys).

### Installation (Local Development)
The project is containerized for seamless replication. Any developer can spin up the entire architecture locally:

1. Clone the repository:
   ```bash
   git clone https://github.com/ccerks/nexcore-saas-api.git
   cd nexcore-saas-api
   ```
2. Configure environment variables:
   ```bash
   cp .env.example .env
   ```
3. Spin up the infrastructure:
   ```bash
   docker-compose up --build -d
   ```
4. Run migrations:
   ```bash
   docker-compose exec api alembic upgrade head
   ```
5. Provision the initial Administrator:
   ```bash
   docker-compose exec api python scripts/create_admin.py
   ```
6. Provision the Global Superadmin:
   ```bash
   docker-compose exec api python scripts/create_superadmin.py
   ```

The API will be available at `http://localhost:8000`
Check the interactive docs at `http://localhost:8000/docs`

### 🧪 Running Tests
The project includes a dedicated Test Environment with deterministic database isolation logic to simulate production cross-schema operations.
```bash
docker compose exec api python -m pytest tests/
```

## 💳 Stripe Setup & Local Testing
To handle real-time billing events (Webhooks) during development:

1. **Configure API Keys:** Add your `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` to `.env`.
2. **Start the Webhook Tunnel:** Use the Stripe CLI to forward events:
   ```bash
   stripe listen --forward-to localhost:8000/api/v1/payments/webhook
   ```

## 📡 Observability & Monitoring
The system features a Global Exception Handler and Prometheus Metrics exposition paired with a local Grafana APM dashboard.

- **Discord Integration:** Any `500` error or system bootstrap triggers an automated webhook alert. Payload Sanitization ensures end-users see a safe message, while engineers get the full stack trace.
- **Prometheus APM & Grafana:** Request metrics are exposed at `/metrics` to track API health, latency, and status code distributions in real-time.

### Local APM Setup (Grafana)
To view the metrics visually:
1. Spin up the observability containers:
   ```bash
   docker-compose up -d prometheus grafana
   ```
2. Access Grafana at `http://localhost:3000` (Default login: `admin` / `admin`).
3. Add a new Data Source -> Prometheus -> Set the URL to `http://prometheus:9090`.
4. Import a Dashboard -> Click "Import" and use ID `14691` (FastAPI Observability) or build custom panels for `http_request_duration_seconds` to track Real-Time RPS and Latency.

## 🛠️ Project Structure
```text
  app/
  ├── api/         # Route handlers (Endpoints)
  ├── core/        # Global configs (Security, Env, Metrics, Idempotency)
  ├── db/          # Session management & engine
  ├── models/      # SQLAlchemy database models
  ├── schemas/     # Pydantic data contracts
  ├── services/    # Business logic (Service layer)
tests/             # Automated test suite (Pytest + Faker)
scripts/           # Utility for initial system setup
infrastructure/    # AWS ECS Fargate JSON Task Definitions
.github/workflows/ # CI/CD Deployment pipelines
```

## 🗺️ Development Roadmap

- [x] **Phase 1: Foundation**
  - [x] Clean Architecture & Docker Orchestration
  - [x] PostgreSQL, Redis & RabbitMQ integration
        
- [x] **Phase 2: Identity & Multi-Tenancy**
  - [x] Tenant and User models with Physical Isolation logic
  - [x] JWT Authentication & RBAC (Superadmin, Admin, User)
        
- [x] **Phase 3: E-commerce & Payments Core**
  - [x] Product models, consolidated SKUs & Stripe integration
  - [x] Bulk Insert functionality (Horde Encounters)
  - [x] 1:N Product Images Architecture (Multipart & S3)
  - [x] Idempotent Soft-Delete Restoration
        
- [x] **Phase 4: Performance & Observability Core**
  - [x] Redis Rate Limiting & Global Exception Handling
  - [x] Automated Testing Suite (Pytest + Faker)
        
- [x] **Phase 5: Enterprise Architecture (v2.0.0)**
  - [x] Physical database isolation (Dedicated Schemas)
  - [x] Alembic dynamic routing logic for multi-tenancy
  - [x] Asynchronous messaging via RabbitMQ
  - [x] Backend for Frontend (BFF) Dashboard Analytics
  - [x] Event-Driven Discord Business Intelligence (BI) Alerts

- [x] **Phase 6: Cloud-Native Evolution (v2.1.0)**
  - [x] AWS S3 Asset Offloading (Strategy Pattern)
  - [x] Continuous Deployment (CD) pipeline via GitHub Actions
  - [x] AWS Elastic Container Registry (ECR) pipeline integration
  - [x] Infrastructure scaling (AWS ECS Fargate Serverless)
  
- [x] **Phase 7: Edge Security & Domain (v2.1.1)**
  - [x] Cloudflare DNS & Edge Caching
  - [x] Application Load Balancer (ALB) & Custom SSL Integration
  - [x] Premium Landing Page Showcase

- [x] **Phase 8: Observability & APM (v3.0.0)**
  - [x] Prometheus `/metrics` exposition
  - [x] Latency, HTTP status, and Request volume tracking

- [x] **Phase 9: Reliability (Completed)**
  - [x] Idempotency Keys (Redis)
  - [x] Semantic Response Caching via Middleware

- [x] **Phase 10: Full Cloud-Native Messaging (v3.1.1)**
  - [x] CloudAMQP (Managed RabbitMQ) integration
  - [x] Dynamic broker URL via AWS SSM Parameter Store
  - [x] Dedicated ECS Fargate Worker Service (async Discord BI alerts & S3 cleanup)
  - [x] Stripe Webhook production billing lifecycle (checkout, payment, cancellation)
  - [x] Universal Resolver Pattern for collision-free SKU/ID dynamic lookups

**Developed by** [Caio Cerqueira](https://github.com/ccerks) 🚀
