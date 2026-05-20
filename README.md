# Payment MVP

> Production-grade payment gateway service built with **FastAPI + PostgreSQL + Redis**, containerized with Docker, designed for GCP Cloud Run.

**Status**: 🚧 Phase 1 — FastAPI scaffold + Docker compose + ORM models

A portfolio project demonstrating senior backend patterns for payment systems:
**idempotency**, **webhook HMAC verification**, **order state machine**, **gateway adapter pattern**, and **audit logging**.

📐 Full system design → [payment_mvp.md](payment_mvp.md)
🧠 Visual concepts (mermaid) → [docs/concepts.md](docs/concepts.md)

---

## Quick Start

```bash
git clone https://github.com/Azrialin/payment-mvp.git
cd payment-mvp

docker compose up --build
curl http://localhost:8000/index
# → {"status":"ok"}
```

**Requirements**: Docker Desktop. Postgres / Redis run as containers — no local install needed.

---

## Architecture

```mermaid
flowchart LR
    client[Client] -->|HTTP :8000| api[FastAPI]
    api -->|psycopg2| pg[(PostgreSQL<br/>orders + audit log)]
    api -->|redis-py| redis[(Redis<br/>idempotency keys)]
    api -->|HTTPS| gw[ECPay / Stripe]

    style api fill:#dbeafe
    style pg fill:#fef3c7
    style redis fill:#fee2e2
    style gw fill:#dcfce7
```

| Component | Tech | Why |
|-----------|------|-----|
| Framework | FastAPI | async, type hints, auto OpenAPI docs |
| Database | PostgreSQL 16 | JSONB for audit log, transactional DDL |
| Cache | Redis 7 | Idempotency-Key storage (`SET NX EX`) |
| ORM | SQLAlchemy 2.0 | typed `Mapped[]` API |
| Migrations | Alembic | schema-as-code, versioned |
| Deploy | Docker → Cloud Run → GKE | serverless first, then K8s |

---

## What This Demonstrates

### 💰 Money handling
All amounts stored as **integer minor units** (cents). No floats — ever. Floating-point arithmetic in payment systems is a known footgun.

### 🔁 Idempotency
`Idempotency-Key` header required on all mutation endpoints (`checkout`, `refund`).
Redis `SET NX EX 86400` — first request wins, duplicates within 24h get the cached response.

→ Protects against double-clicks, network retries, client crashes.

### 🛡️ Webhook security (3-layer defense)
1. **HMAC signature verification** (`CheckMacValue`)
2. **`gateway_order_id` match** against DB
3. **Dedup**: same `event_type + gateway_order_id` → ack but no-op

### 🔀 Order state machine
- No skip transitions (`pending → paid` directly is rejected)
- Every transition writes a row to `payment_events` (immutable audit log)
- Duplicate webhooks → idempotent state change

### 🔌 Gateway adapter pattern
```python
class PaymentGateway(Protocol):
    def create_payment(self, order: Order) -> PaymentResult: ...
    def verify_webhook(self, payload, signature) -> bool: ...
    def refund(self, order: Order) -> RefundResult: ...
```
Add Stripe = implement Protocol. Zero service-layer changes.

### 🔍 Audit log via JSONB
Every state transition + raw webhook payload stored in `payment_events.payload (JSONB)`.
Postgres GIN index makes ad-hoc queries fast — critical for debugging production issues and disputes.

→ Design rationale: [payment_mvp.md §5 Key Technical Decisions](payment_mvp.md)

---

## Project Structure

```
payment-mvp/
├── app/
│   ├── main.py              # FastAPI entry
│   ├── core/
│   │   ├── config.py        # pydantic-settings (env vars)
│   │   └── db.py            # SQLAlchemy engine + Base
│   └── models/
│       ├── order.py         # Order + OrderStatus enum
│       └── payment_event.py # audit log
├── docs/
│   └── concepts.md          # mermaid concept diagrams
├── payment_mvp.md           # system design spec
├── docker-compose.yml       # app + postgres + redis
├── Dockerfile
└── requirements.txt
```

---

## Roadmap

### Phase 1 — Foundation ⏳ in progress
- [x] FastAPI scaffold
- [x] Docker compose (app + Postgres + Redis)
- [x] SQLAlchemy ORM models
- [ ] Alembic migrations
- [ ] `POST /orders` + `GET /orders/{id}`

### Phase 2 — Payment integration
- [ ] ECPay sandbox integration
- [ ] Idempotency middleware (Redis)
- [ ] Webhook HMAC verification
- [ ] Refund flow
- [ ] Structured logging (structlog + `order_id` correlation)
- [ ] GitHub Actions CI/CD → GCP Cloud Run

### Phase 3 — Production polish
- [ ] Stripe adapter
- [ ] Per-gateway rollout percentage (gradual migration)
- [ ] GKE Autopilot migration
- [ ] Load testing + observability dashboards

---

## License

[MIT](LICENSE)
