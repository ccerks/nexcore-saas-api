# NexCore SaaS API 🚀

[🇺🇸 Read in English](README.md)

![Version](https://img.shields.io/badge/version-3.1.0-blue.svg)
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

O NexCore é um backend SaaS Multi-Tenant robusto e pronto para produção. Na versão 3.1.0, a arquitetura foi concluída com um **deploy Cloud-Native totalmente orientado a eventos**: um Serviço Worker dedicado no ECS Fargate consumindo um broker RabbitMQ gerenciado (CloudAMQP), ciclo de vida completo de billing via Webhooks da Stripe, e segredos injetados em runtime via AWS SSM Parameter Store — garantindo isolamento físico absoluto de dados, Segurança de Borda, Observabilidade em tempo real e Resiliência de Rede.

## 🏗️ Arquitetura & Stack
- **Framework:** [FastAPI](https://fastapi.tiangolo.com/) (Assíncrono, Type Safety, OpenAPI)
- **Banco de Dados:** [PostgreSQL](https://www.postgresql.org/) com [SQLAlchemy 2.0](https://www.sqlalchemy.org/)
- **Multi-Tenancy:** Schemas Dedicados no PostgreSQL (Isolamento Físico)
- **Observabilidade:** Métricas Prometheus & Alertas via Discord
- **Testes:** [Pytest](https://docs.pytest.org/) & [Faker](https://faker.readthedocs.io/) (Abordagem TDD com Roteamento Dinâmico de Schema)
- **Migrações:** [Alembic](https://alembic.sqlalchemy.org/) (Roteamento Dinâmico de Schema)
- **Cache & Rate Limiting:** [Redis](https://redis.io/)
- **Message Broker:** [RabbitMQ](https://www.rabbitmq.com/) via [CloudAMQP](https://www.cloudamqp.com/) (Gerenciado, Orientado a Eventos — 2 filas dedicadas: `nexcore_notifications` & `nexcore_tasks`)
- **Armazenamento Assíncrono:** `aiofiles` para manipulação de mídia local sem bloqueios (non-blocking)
- **Infraestrutura Cloud & Storage:** AWS ECS Fargate (Serverless Compute — 2 serviços: API + Worker), AWS ALB (Load Balancing), AWS ACM (SSL), Cloudflare DNS, AWS S3, AWS SSM Parameter Store e CloudAMQP
- **Containerização:** [Docker](https://www.docker.com/) & [Docker Compose](https://docs.docker.com/compose/)
- **Validação:** [Pydantic V2](https://docs.pydantic.dev/)
- **Segurança:** Autenticação JWT, Sniper Queries Cross-Schema e Chaves de Idempotência (Escudos contra Retentativas de Rede)
- **Pagamentos:** [Stripe Python SDK](https://stripe.com/docs/api)
- **Front-End:** Landing Page Premium em Vanilla HTML/CSS/JS

### ☁️ Arquitetura Cloud & Topologia
O NexCore opera em uma arquitetura Serverless de alta disponibilidade na AWS, com o Cloudflare atuando na borda para cache e proteção contra DDoS.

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
    ElastiCache[(Redis Cache & Idempotência)]
    RabbitMQ[[RabbitMQ Message Broker]]
    S3[AWS S3 Bucket]
    Stripe[Stripe Webhooks & API]
    Discord[Discord BI Alerts]
    
    Client -->|HTTPS| Cloudflare
    Cloudflare -->|HTTPS / TLS 1.3| ALB
    ALB -->|Port 8000| API
    
    API <-->|Queries Assíncronas| RDS
    API <-->|Rate Limit & Lock Distribuído| ElastiCache
    API -->|Publicar Eventos| RabbitMQ
    
    RabbitMQ -->|Consumir Eventos| Worker
    API <-->|Pre-signed URLs / Uploads| S3
    Worker -->|Cleanups Async / Thumbnails| S3
    API <-->|Checkout / Sync| Stripe
    Stripe -.->|Webhooks| API
    Worker -->|BI Analytics| Discord
```

### 🗄️ Relacionamento de Entidades do Banco (Isolamento Físico de Schemas)
O NexCore utiliza uma rigorosa topologia de banco de dados multidimensional. Entidades globais residem no schema `public`, enquanto cada tenant recebe um schema isolado gerado dinamicamente (`tenant_<slug>`). Chaves estrangeiras cruzam essas fronteiras de forma segura.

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

## 🌟 Principais Funcionalidades
- **Multi-tenancy Enterprise:** Isolamento físico de dados via schemas dinâmicos do PostgreSQL por tenant. Previne o vazamento de dados no nível do motor do banco de dados utilizando um roteador restrito de dependências `get_tenant_db`.
- **Resiliência de Rede & Idempotência:** Middleware `IdempotentRoute` via Redis para armazenar em cache respostas HTTP exatas, garantindo que operações críticas POST/PATCH (ex. checkouts) nunca sejam executadas duas vezes durante falhas na rede ou repetições do frontend.
- **Segurança de Borda & HTTPS:** Implantação de produção atrás de um AWS Application Load Balancer com criptografia estrita SSL/TLS e proxy Cloudflare.
- **Observabilidade (APM):** Exposição de `/metrics` no Prometheus monitorando latência das requisições, códigos de status HTTP e distribuições de métodos em tempo real.
- **Validação Cross-Schema:** Emprega "Sniper Queries" em SQL puro para validar estados globais (ex. Limites do Plano Gratuito) diretamente do schema `public` sem perder o contexto transacional do tenant.
- **Impersonação de Superadmin:** Troca de contexto avançada (Injeção Efêmera de DNA) permitindo que superadmins globais operem dentro dos limites de tenants específicos com segurança.
- **Continuous Deployment (CI/CD):** Workflow do GitHub Actions 100% automatizado focado no Amazon Elastic Container Registry (ECR) e AWS ECS Fargate para atualizações contínuas com zero downtime (rolling updates). Segredos são injetados em memória com segurança em tempo de execução via AWS SSM Parameter Store.
- **Cloud Storage Assíncrono:** Integração AWS S3 totalmente desacoplada via Serviço Worker dedicado no ECS Fargate (CloudAMQP). Uploads em massa `Multipart Form-Data` são processados instantaneamente através de uma Estratégia de Storage flexível, enquanto a exclusão de assets no S3 roda em background sem bloqueio.
- **Otimização de Consultas:** Implementação de `selectinload` do SQLAlchemy (Eager Loading) para eliminar gargalos de N+1 queries em relacionamentos 1:N aninhados.
- **Gateway de Pagamento & Cobrança:** Integração do Stripe SDK para provisionamento de clientes usando Transações de Banco de Dados Atômicas, unida a um ouvinte de Webhook seguro.
- **Ingestão de Alta Performance (Bulk Insert):** Processamento em lote atômico para catálogos, garantindo integridade no banco com rollbacks totais automáticos em caso de conflitos de SKUs.
- **Arquitetura Orientada a Eventos & BI:** Processamento assíncrono totalmente desacoplado via CloudAMQP (RabbitMQ). Um Serviço Worker dedicado no ECS Fargate consome duas filas — `nexcore_notifications` (alertas BI no Discord) e `nexcore_tasks` (limpeza de S3). Eventos de Webhook da Stripe (checkout, pagamento, cancelamento) são processados em tempo real e atualizam o estado do tenant atomicamente.
- **Catálogo Avançado:** Gestão de produtos complexos suportando variações hierárquicas de SKUs, atributos dinâmicos baseados em JSON, preços promocionais, proteções de estoque reservado, e IDs amigáveis autoincrementais usando sequências do PostgreSQL.
- **Idempotent Soft-Delete & Rastreabilidade:** Mecanismo robusto de `PATCH /restore` aliado a trilhas de auditoria (audit logs) imutáveis salvas com segurança dentro da dimensão isolada do tenant.
- **Backend-For-Frontend (BFF):** Endpoint de métricas de dashboard agregado projetado para reduzir o número de conexões partindo do frontend e otimizar os tempos de carregamento inicial.
- **Performance & Segurança:** Rate limiting global usando o algoritmo *Sliding Window Counter* via Redis. Tratamento centralizado de exceções que envia rastros de erros (stack traces) em tempo real para o Discord.

## 🚀 Como Começar

### Pré-requisitos
- Docker & Docker Compose instalados.
- Conta no Stripe (Chaves em Test Mode).
- Conta AWS (ECS Cluster, ALB, Repositório ECR, S3 Bucket & Chaves IAM).

### Instalação (Desenvolvimento Local)
O projeto está containerizado para facilitar a replicação. Qualquer desenvolvedor pode subir a arquitetura completa localmente:

1. Clone o repositório:
   ```bash
   git clone https://github.com/ccerks/nexcore-saas-api.git
   cd nexcore-saas-api
   ```
2. Configure as variáveis de ambiente:
   ```bash
   cp .env.example .env
   ```
3. Inicie a infraestrutura:
   ```bash
   docker-compose up --build -d
   ```
4. Rode as migrações:
   ```bash
   docker-compose exec api alembic upgrade head
   ```
5. Provisione o Administrador inicial:
   ```bash
   docker-compose exec api python scripts/create_admin.py
   ```
6. Provisione o Superadmin Global:
   ```bash
   docker-compose exec api python scripts/create_superadmin.py
   ```

A API estará disponível em `http://localhost:8000`
Confira a documentação interativa em `http://localhost:8000/docs`

### 🧪 Rodando os Testes
O projeto inclui um Ambiente de Testes dedicado com lógica de isolamento de banco de dados determinística para simular operações cross-schema no ambiente de produção.
```bash
docker compose exec api python -m pytest tests/
```

## 💳 Configuração do Stripe & Testes Locais
Para lidar com eventos de cobrança em tempo real (Webhooks) no desenvolvimento:

1. **Configure as API Keys:** Adicione a sua `STRIPE_SECRET_KEY` e `STRIPE_WEBHOOK_SECRET` no arquivo `.env`.
2. **Inicie o Túnel de Webhook:** Use o CLI do Stripe para encaminhar eventos:
   ```bash
   stripe listen --forward-to localhost:8000/api/v1/payments/webhook
   ```

## 📡 Observabilidade & Monitoramento
O sistema conta com um Tratador de Exceções Global e exposição de Métricas Prometheus aliado a um dashboard APM local do Grafana.

- **Integração com Discord:** Qualquer erro `500` ou reinicialização do sistema aciona um alerta automático de webhook. A sanitização de payloads garante que os usuários finais vejam uma mensagem segura, enquanto os engenheiros recebem o rastro completo do erro.
- **Prometheus APM & Grafana:** Métricas das requisições são expostas em `/metrics` para rastrear a saúde da API, latência, e distribuição de códigos de status em tempo real.

### Setup APM Local (Grafana)
Para ver as métricas de forma visual:
1. Suba os containers de observabilidade:
   ```bash
   docker-compose up -d prometheus grafana
   ```
2. Acesse o Grafana em `http://localhost:3000` (Login padrão: `admin` / `admin`).
3. Adicione uma nova Data Source -> Prometheus -> Defina a URL como `http://prometheus:9090`.
4. Importe um Dashboard -> Clique "Import" e use o ID `14691` (FastAPI Observability) ou crie painéis customizados para `http_request_duration_seconds` a fim de rastrear Requests por Segundo (RPS) e Latência em Tempo Real.

## 🛠️ Estrutura do Projeto
```text
  app/
  ├── api/         # Route handlers (Endpoints)
  ├── core/        # Configurações Globais (Segurança, Env, Métricas, Idempotência)
  ├── db/          # Motor & Sessão do Banco
  ├── models/      # Modelos de banco de dados do SQLAlchemy
  ├── schemas/     # Contratos de dados Pydantic
  ├── services/    # Lógica de negócio (Service layer)
tests/             # Suite de testes automatizada (Pytest + Faker)
scripts/           # Utilitários de setup inicial do sistema
infrastructure/    # AWS ECS Fargate JSON Task Definitions
.github/workflows/ # Pipelines de Deploy CI/CD
```

## 🗺️ Roadmap de Desenvolvimento

- [x] **Fase 1: Fundação**
  - [x] Clean Architecture & Orquestração Docker
  - [x] Integração PostgreSQL, Redis & RabbitMQ
        
- [x] **Fase 2: Identidade & Multi-Tenancy**
  - [x] Modelos de Tenant e User com lógica de Isolamento Físico
  - [x] Autenticação JWT & RBAC (Superadmin, Admin, User)
        
- [x] **Fase 3: E-commerce & Core de Pagamentos**
  - [x] Modelos de Produto, SKUs consolidados & Integração Stripe
  - [x] Funcionalidade de Bulk Insert (Horde Encounters)
  - [x] Arquitetura de Imagens de Produto 1:N (Multipart & S3)
  - [x] Restauração Soft-Delete Idempotente
        
- [x] **Fase 4: Core de Performance & Observabilidade**
  - [x] Redis Rate Limiting & Tratador Global de Exceções
  - [x] Suíte de Testes Automatizados (Pytest + Faker)
        
- [x] **Fase 5: Enterprise Architecture (v2.0.0)**
  - [x] Isolamento físico de banco de dados (Dedicated Schemas)
  - [x] Lógica de roteamento dinâmico no Alembic para multi-tenancy
  - [x] Mensageria Assíncrona via RabbitMQ
  - [x] Dashboard Analytics Backend for Frontend (BFF)
  - [x] Alertas Business Intelligence (BI) no Discord Orientados a Eventos

- [x] **Fase 6: Evolução Cloud-Native (v2.1.0)**
  - [x] Offloading de Assets para AWS S3 (Strategy Pattern)
  - [x] Pipeline de Continuous Deployment (CD) via GitHub Actions
  - [x] Integração da pipeline com AWS Elastic Container Registry (ECR)
  - [x] Escalabilidade de infraestrutura (AWS ECS Fargate Serverless)
  
- [x] **Fase 7: Segurança de Borda & Domínio (v2.1.1)**
  - [x] Cloudflare DNS & Edge Caching
  - [x] Application Load Balancer (ALB) & Integração de SSL Customizado
  - [x] Showcase da Landing Page Premium

- [x] **Fase 8: Observabilidade & APM (v3.0.0)**
  - [x] Exposição `/metrics` do Prometheus
  - [x] Rastreamento de Latência, Status HTTP, e Volume de Requisições

- [x] **Fase 9: Confiabilidade (Concluído)**
  - [x] Chaves de Idempotência (Redis)
  - [x] Caching Semântico de Respostas via Middleware

- [x] **Fase 10: Mensageria Totalmente Cloud-Native (v3.1.0)**
  - [x] Integração com CloudAMQP (RabbitMQ gerenciado)
  - [x] URL dinâmica do broker via AWS SSM Parameter Store
  - [x] Troca de ambiente cloud/local sem alteração de código
  - [x] Serviço Worker dedicado no ECS Fargate (alertas BI no Discord & limpeza S3 assíncronos)
  - [x] Ciclo de vida de billing em produção via Webhooks da Stripe (checkout, pagamento, cancelamento)

**Desenvolvido por** [Caio Cerqueira](https://github.com/ccerks) 🚀
