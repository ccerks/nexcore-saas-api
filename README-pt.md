# NexCore SaaS API

[Read in English](README.md)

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

O NexCore é um backend SaaS multi-tenant desenvolvido com FastAPI e isolamento físico por schema no PostgreSQL, operando em produção na AWS ECS Fargate (`us-east-2`) com processamento assíncrono em background, persistência serverless gerenciada e CI/CD automatizado.

## Endpoints Públicos de Produção

- **Swagger / OpenAPI:** https://nexcore-api.ccerks.com/docs
- **Health Check:** https://nexcore-api.ccerks.com/health

## Arquitetura Cloud (AWS `us-east-2`)

- **Compute:** AWS ECS Fargate (`us-east-2`) executando uma Task Definition (`nexcore-saas-api-task`) com dois containers:
  - `nexcore-api` (`essential: true`): servidor HTTP FastAPI / Uvicorn na porta `8000`, executando `alembic upgrade head` no boot.
  - `nexcore-worker` (`essential: false`): container sidecar executando `python worker.py`, isolado para que oscilações no broker não derrubem a API.
- **Borda & Segurança:** Cloudflare Proxy à frente de um AWS Application Load Balancer (ALB) com certificado SSL/TLS via AWS ACM. Segredos de produção são injetados em runtime via AWS SSM Parameter Store.
- **Banco de Dados:** Neon Serverless PostgreSQL (conexão direta com SSL) utilizando isolamento físico por schema (`public` para tenants e usuários globais; `tenant_<slug>` por tenant), pooling SQLAlchemy 2.0 (`pool_pre_ping=True`, `pool_recycle=300`) e reset seguro de `search_path` com rollback defensivo.
- **Cache, Rate Limiting & Idempotência:** Upstash Redis sobre TLS (`rediss://`) sustentando rate limiting (SlowAPI) e `IdempotentRoute` com escopo isolado por caller (hash SHA-256 do `sub` do JWT, token Bearer ou IP do cliente).
- **Mensageria & Jobs em Background:** CloudAMQP (RabbitMQ gerenciado via `amqps://`) com duas filas duráveis consumidas pelo `nexcore-worker`:
  - `nexcore_notifications`: alertas operacionais enviados para Discord Webhooks.
  - `nexcore_tasks`: limpeza assíncrona de imagens órfãs no AWS S3.
- **Storage:** AWS S3 (upload assíncrono via `aioboto3` com validação server-side por magic bytes para JPEG, PNG e WEBP; fallback em disco local para desenvolvimento).
- **Billing:** Sessões Stripe Checkout e webhooks validados por assinatura HMAC (`checkout.session.completed`, `invoice.payment_succeeded`, `invoice.payment_failed`, `customer.subscription.updated`, `customer.subscription.deleted`).
- **CI/CD & Observabilidade:** GitHub Actions executando lint Flake8, suíte de 18 testes Pytest contra containers isolados de PostgreSQL/Redis, build/push para Amazon ECR e registro/deploy automatizado no ECS. Métricas expostas em `/metrics` para Prometheus/Grafana e logs enviados ao AWS CloudWatch Logs (`/ecs/nexcore-saas-api`, prefixos `api` e `worker`).

```mermaid
flowchart TB
    Client[Cliente / Browser]
    Cloudflare[Cloudflare Proxy & DNS]
    ALB[AWS ALB + ACM SSL/TLS]

    subgraph ECS["AWS ECS Fargate (us-east-2) — nexcore-saas-api-task"]
        API[nexcore-api<br/>FastAPI / Uvicorn :8000]
        Worker[nexcore-worker<br/>python worker.py]
    end

    SSM[AWS SSM Parameter Store]
    CW[AWS CloudWatch Logs]
    Neon[(Neon Serverless PostgreSQL<br/>public + schemas tenant_slug)]
    Upstash[(Upstash Redis TLS<br/>Rate Limit & Idempotência)]
    CloudAMQP[[CloudAMQP / RabbitMQ TLS<br/>nexcore_notifications & nexcore_tasks]]
    S3[AWS S3 Bucket]
    Stripe[Stripe API & Webhooks]
    Discord[Discord Webhooks]

    Client -->|HTTPS| Cloudflare
    Cloudflare -->|HTTPS / TLS| ALB
    ALB -->|HTTP :8000| API

    SSM -.->|Segredos Runtime| API
    SSM -.->|Segredos Runtime| Worker
    API -.->|Prefixo: api| CW
    Worker -.->|Prefixo: worker| CW

    API <-->|SQLAlchemy Pool + SSL| Neon
    API <-->|rediss://| Upstash
    API -->|amqps:// Publica| CloudAMQP
    API <-->|Upload Assíncrono| S3
    API <-->|Checkout / Customers| Stripe
    Stripe -.->|Webhooks HMAC| API

    CloudAMQP -->|amqps:// Consome| Worker
    Worker -->|Limpeza de Órfãs| S3
    Worker -->|HTTPS POST| Discord
```

## Topologia de Banco de Dados

Entidades globais (`tenants`, `users`) residem no schema `public`. Cada tenant provisionado recebe um schema dedicado (`tenant_<slug>`) contendo `products`, `product_images` e `audit_logs`.

```mermaid
erDiagram
    public_TENANTS ||--o{ public_USERS : "possui"
    public_TENANTS ||--o{ tenant_slug_PRODUCTS : "gerencia"
    public_TENANTS ||--o{ tenant_slug_AUDIT_LOGS : "registra"
    public_USERS ||--o{ tenant_slug_AUDIT_LOGS : "executa"
    tenant_slug_PRODUCTS ||--o{ tenant_slug_PRODUCTS : "pai/filho"
    tenant_slug_PRODUCTS ||--o{ tenant_slug_PRODUCT_IMAGES : "galeria"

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

## Provisionamento Multi-Tenant

O endpoint `POST /api/v1/tenants/` (restrito a `superadmin`) cria o registro do tenant, o cliente na Stripe, o schema isolado no PostgreSQL (`tenant_<slug>`), o usuário administrador inicial (com senha temporária de 15 minutos), os registros de auditoria e o alerta operacional no Discord.

O payload aceita opcionalmente `master_username` e `master_email`:

```json
{
  "name": "Acme Corporation",
  "slug": "acme-corp",
  "master_username": "admin.acme",
  "master_email": "admin@acme-corp.com"
}
```

- **Credenciais customizadas:** Quando informados, ambos os campos são validados (regex de `slug`, padrão/tamanho do username e formato `EmailStr`) e verificados quanto à unicidade em `public.users` **antes** de criar o cliente na Stripe ou o schema no PostgreSQL, evitando recursos órfãos.
- **Fallback automático:** Quando omitidos, o serviço gera `master_<hex-6>` e `master@<slug>.com`.

## Funcionalidades Principais

- **Isolamento por Schema:** Dependência `get_tenant_db` roteia sessões para `tenant_<slug>` e restaura `search_path` para `public` no `finally` (com rollback seguro em caso de transação abortada).
- **Autenticação & RBAC:** JWT stateless com perfis `superadmin`, `admin` e `user`, autorização por tenant em `GET /api/v1/tenants/{tenant_id}` e impersonação auditada via header `x-tenant-id`.
- **Catálogo & Resolução de Produtos:** CRUD, inserção em lote atômica com limite de Free Tier, soft delete com `PATCH /restore`, galeria 1:N com validação de magic bytes, eager loading via `selectinload` e busca por UUID, `friendly_id` sequencial ou SKU (`?resolve_by=auto|uuid|friendly_id|sku`).
- **Resumo de Dashboard:** Contadores de catálogo, produtos adicionados recentemente (ordenados por `created_at`) e últimos eventos de auditoria em `/api/v1/dashboard/summary`.
- **Resiliência de Rede:** Idempotência por caller no Redis (header `Idempotency-Key` em `POST`/`PATCH`/`DELETE`), rate limiting via SlowAPI e `pool_pre_ping`/`pool_recycle` para PostgreSQL serverless.

## Desenvolvimento Local

### Pré-requisitos

- Docker e Docker Compose (v2)
- Opcional: Stripe CLI para encaminhamento local de webhooks

### Instalação

1. Clone o repositório e crie o arquivo de ambiente local:
   ```bash
   git clone https://github.com/ccerks/nexcore-saas-api.git
   cd nexcore-saas-api
   cp .env.example .env
   ```
2. Suba a stack local (`api`, `worker`, `db`, `redis`, `rabbitmq`, `prometheus`, `grafana`):
   ```bash
   docker compose up --build -d
   ```
3. Inicialize as tabelas base em `public` e aplique as migrations do Alembic:
   ```bash
   docker compose exec api python scripts/init_db.py
   docker compose exec api alembic upgrade head
   ```
4. Crie o usuário Superadmin global:
   ```bash
   docker compose run --rm api python scripts/create_superadmin.py
   ```
5. Opcionalmente, provisione um tenant e admin de exemplo via CLI:
   ```bash
   docker compose exec api python scripts/create_admin.py
   ```

A API fica disponível em `http://localhost:8000` e o Swagger em `http://localhost:8000/docs`.

### Executando os Testes

Rode a suíte de 18 testes Pytest contra os containers locais de PostgreSQL (`nexcore_test`) e Redis:

```bash
docker compose exec api python -m pytest tests/ -v
```

> Não execute `pytest` apontando para `DATABASE_URL` ou `REDIS_URL` de produção; as fixtures criam/removem o banco `nexcore_test` e limpam o Redis configurado entre os testes.

### Testes Locais de Webhooks Stripe

```bash
stripe listen --forward-to localhost:8000/api/v1/payments/webhook
```

### Observabilidade Local (Prometheus & Grafana)

- Endpoint de métricas Prometheus: `http://localhost:8000/metrics`
- Prometheus UI: `http://localhost:9090`
- Grafana UI: `http://localhost:3000` (credenciais padrão: `admin` / `admin`; configure o data source `http://prometheus:9090`).

## Deploy na AWS (Adaptando para Sua Conta)

Se você fizer fork ou clonar este repositório para subir na sua própria conta AWS, ajuste os itens abaixo antes do push para `main`:

1. **Task Definition (`infrastructure/ecs-task-definition.json`):** Substitua o AWS Account ID, a região (`us-east-2`), o `AWS_S3_BUCKET` e a `STRIPE_PUBLISHABLE_KEY` nas definições dos dois containers (`nexcore-api` e `nexcore-worker`), incluindo `executionRoleArn`, `image` do ECR, ARNs `valueFrom` do SSM e `awslogs-region`.
2. **AWS SSM Parameter Store:** Crie os 9 parâmetros em `/nexcore/prod/`:
   `database_url`, `redis_url`, `secret_key`, `stripe_secret_key`, `stripe_webhook_secret`, `discord_webhook_url`, `aws_access_key_id`, `aws_secret_access_key`, `rabbitmq_url`.
   - Use uma URL de **Direct Connection** ou **Session Pooler** em `database_url` (Transaction Poolers como PgBouncer em modo transação não preservam `SET search_path` de sessão).
   - Use URIs TLS limpas (`rediss://...` para `redis_url` e `amqps://...` para `rabbitmq_url`).
3. **GitHub Actions (`.github/workflows/ci.yml`):** Configure os secrets `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` e `AWS_REGION`, e alinhe os nomes do repositório ECR (`nexcore-api`), cluster ECS (`nexcore-saas-cluster`) e serviço ECS (`nexcore-api-service-prod`) aos recursos da sua conta.
4. **Bootstrap de Banco Zerado:** Em um banco recém-criado, execute `python scripts/init_db.py` uma única vez para criar as tabelas base `tenants` e `users` em `public` antes do `alembic upgrade head`.

## Estrutura do Projeto

```text
app/
├── api/             # Rotas FastAPI e dependências
├── core/            # Configurações, segurança JWT, rate limiter, Redis e idempotência
├── db/              # Engine SQLAlchemy, sessão e reset seguro de search_path
├── models/          # Modelos ORM SQLAlchemy
├── schemas/         # Contratos de entrada/saída Pydantic v2
├── services/        # Regras de negócio (tenants, usuários, produtos, dashboard, Stripe, S3, MQ)
└── main.py          # Entrypoint da aplicação FastAPI
alembic/             # Configuração multi-tenant e migrations Alembic
infrastructure/      # AWS ECS Fargate Task Definition (nexcore-api + nexcore-worker)
prometheus/          # Configuração de scrape do Prometheus
scripts/             # Utilitários CLI (init_db, create_superadmin, create_admin)
tests/               # Suíte automatizada Pytest (18 testes)
worker.py            # Consumidor RabbitMQ para alertas Discord e limpeza de órfãs no S3
.github/workflows/   # Pipeline de CI/CD no GitHub Actions
```

## Histórico de Versões

- **v3.2.0:** Campos opcionais `master_username`/`master_email` em `POST /api/v1/tenants/` com validação preventiva de unicidade; sidecar `nexcore-worker` na Task Definition ECS Fargate (`us-east-2`); hardening de RBAC em `GET /api/v1/tenants/{tenant_id}`, idempotência por caller, regex em `slug`, pooling serverless para Neon (`pool_pre_ping`/`pool_recycle`) e reset seguro de `search_path`; suíte expandida para 18 testes.
- **v3.1.1:** Integração com CloudAMQP, ciclo de vida de billing via webhooks da Stripe e resolução flexível de produtos (`resolve_by`).
- **v3.0.0:** Instrumentação Prometheus (`/metrics`) e middleware de idempotência via Redis.
- **v2.0.0:** Isolamento físico por schema no PostgreSQL, roteamento dinâmico no Alembic, mensageria RabbitMQ e estratégia de storage S3.

---

Mantido por [Caio Cerqueira](https://github.com/ccerks).
