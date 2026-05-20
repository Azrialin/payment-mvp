# Payment MVP

> **Status**: Draft v0.1 — **Author**: Eric Lin — **Last Updated**: 2026-05-17

Production-grade payment gateway service built with **FastAPI + Python 3.11**, containerized with Docker, deployed to GCP Cloud Run. Demonstrates senior backend engineering patterns: idempotency, webhook HMAC security, order state machine, gateway adapter pattern, and full CI/CD.

---

## Motivation

- Strengthen Python + FastAPI proficiency for cloud-native backend roles
- Build a production-grade payment integration as a portfolio piece
- Demonstrate senior-level patterns: idempotency, webhook security, state machine, observability
- Extend deployment experience from Cloud Run to GKE (Kubernetes)

---

## Architecture

```
┌─────────────┐    ┌──────────────┐    ┌──────────────┐
│   Client    │───▶│   FastAPI    │───▶│  ECPay /     │
│ (curl / UI) │◀───│   Server     │◀───│  Stripe API  │
└─────────────┘    └──────┬───────┘    └──────────────┘
                          │
               ┌──────────┴──────────┐
               ▼                     ▼
      ┌──────────────┐      ┌──────────────┐
      │  PostgreSQL  │      │    Redis     │
      │  (orders /   │      │ (idempotency │
      │  audit log)  │      │   keys)      │
      └──────────────┘      └──────────────┘
```

Secrets managed via **GCP Secret Manager** (never hardcoded).

---

## Tech Stack

| Component | Technology            | Why                                              |
|-----------|-----------------------|--------------------------------------------------|
| Framework | FastAPI               | async, type hints, auto OpenAPI docs             |
| Language  | Python 3.11+          | Mature fintech / backend ecosystem               |
| Database  | PostgreSQL            | JSONB for audit log, strong consistency          |
| Cache     | Redis                 | Idempotency key storage (SET NX EX)              |
| Container | Docker                | Portability across Cloud Run / GKE               |
| Secrets   | GCP Secret Manager    | Prevents API key exposure in code/images         |
| CI/CD     | GitHub Actions        | `git push main` → auto build/deploy              |
| Deploy    | Cloud Run → GKE Autopilot | Serverless first, then K8s                   |

---

## Use Cases

| #   | Actor  | Action                    | Expected Result                            |
|-----|--------|---------------------------|--------------------------------------------|
| UC1 | Client | 建立訂單                  | 回傳 `order_id`，狀態 `pending`            |
| UC2 | Client | 對訂單發起付款            | 回傳 ECPay 付款連結                        |
| UC3 | ECPay  | 送 webhook callback       | 訂單狀態更新為 `paid` / `failed`           |
| UC4 | Client | 查詢訂單狀態              | 回傳當前狀態與付款 metadata                |
| UC5 | Client | 對已付款訂單發起退款      | 觸發 ECPay 退款 API，狀態變更              |

---

## Data Model

### `orders`

| Column             | Type         | Note                                       |
|--------------------|--------------|--------------------------------------------|
| `id`               | UUID         | PK                                         |
| `user_id`          | UUID         | 暫時 hardcoded                             |
| `amount`           | INT          | 以最小貨幣單位（分）儲存，避免浮點誤差     |
| `currency`         | VARCHAR(3)   | TWD                                        |
| `status`           | ENUM         | 見 Order State Machine                     |
| `gateway`          | VARCHAR      | `ecpay` / `stripe`                         |
| `gateway_order_id` | VARCHAR      | 外部 gateway 給的訂單 ID（unique index）   |
| `created_at`       | TIMESTAMP    |                                            |
| `updated_at`       | TIMESTAMP    |                                            |

### `payment_events`（audit log）

| Column       | Type      | Note                                                                           |
|--------------|-----------|--------------------------------------------------------------------------------|
| `id`         | UUID      | PK                                                                             |
| `order_id`   | UUID      | FK                                                                             |
| `event_type` | VARCHAR   | `order_created` / `payment_initiated` / `webhook_received` / `refunded`       |
| `payload`    | JSONB     | 完整 raw payload，做 audit 用                                                  |
| `created_at` | TIMESTAMP |                                                                                |

### `idempotency_keys`（Redis）

- Key 格式：`idem:{key}:{user_id}`
- Value：cached response body（JSON string）
- TTL：24 小時

### Order State Machine

```
   pending ──checkout──▶ awaiting_payment
                               │
                               ├─ webhook success ──▶ paid
                               └─ webhook failure ──▶ failed

   paid ──refund_request──▶ refund_pending
                                   │
                                   └─ webhook ──▶ refunded
```

規則：不允許跨步轉換；所有轉換都寫一筆到 `payment_events`；重複 webhook 只觸發一次狀態變更。

---

## API

### `GET /index`

Liveness endpoint — returns `{"status": "ok"}`.

### `POST /orders` — 建立訂單

```json
// Request
{ "amount": 150000, "currency": "TWD", "items": [{"name": "Test Product", "quantity": 1}] }

// Response 201
{ "order_id": "uuid-xxx", "status": "pending", "amount": 150000 }
```

### `POST /orders/{order_id}/checkout` — 產生付款連結

Header: `Idempotency-Key: <client-generated-uuid>` （**必填**）

```json
// Response 200
{ "payment_url": "https://payment-stage.ecpay.com.tw/...", "expires_at": "2026-05-17T18:30:00Z" }
```

### `POST /webhooks/ecpay` — 接收付款結果

安全機制（三道防線）：
1. 驗證 `CheckMacValue`（ECPay HMAC-style 簽章）
2. 比對 `MerchantTradeNo` 是否存在於 `orders.gateway_order_id`
3. Dedup：同一筆已處理過 → 直接 ack 但不重複動作

Response：`1|OK`（ECPay 規定的純文字 ack 格式）

### `GET /orders/{order_id}` — 查詢訂單

```json
// Response 200
{
  "order_id": "uuid-xxx",
  "status": "paid",
  "amount": 150000,
  "events": [
    {"event_type": "order_created", "at": "..."},
    {"event_type": "payment_initiated", "at": "..."},
    {"event_type": "webhook_received", "at": "..."}
  ]
}
```

### `POST /orders/{order_id}/refund` — 發起退款

Header: `Idempotency-Key: <client-generated-uuid>` （**必填**）

```json
// Body
{ "reason": "Customer requested" }
```

---

## Key Technical Decisions

### Idempotency（冪等性）

- 所有 mutation endpoint（`checkout` / `refund`）強制要求 `Idempotency-Key` header
- 同 key 在 24 小時內收到的 request → 直接回傳第一次的 cached response
- 實作：Redis `SET NX EX 86400`，先搶 lock 才能執行業務邏輯
- 解決問題：user 連點兩次、client retry、network glitch 造成的重複扣款

### Webhook 安全（HMAC 驗證）

- 收到 webhook → 用 shared secret 重算簽章 → 與 header 內比對
- Timestamp 防 replay：超過 5 分鐘 window 直接拒絕
- IP allowlist：ECPay 公開的固定 IP 範圍

### Gateway Adapter Pattern

```python
from typing import Protocol

class PaymentGateway(Protocol):
    def create_payment(self, order: Order) -> PaymentResult: ...
    def verify_webhook(self, payload: dict, signature: str) -> bool: ...
    def refund(self, order: Order) -> RefundResult: ...

class ECPayAdapter:   # implements PaymentGateway
    def create_payment(self, order): ...

class StripeAdapter:  # future
    def create_payment(self, order): ...
```

上層 service 只依賴 `PaymentGateway` interface，切換 gateway 只需改 DI 注入。

### Secret 管理

- **Local**：`.env` 檔（加入 `.gitignore`）
- **Production**：GCP Secret Manager → Cloud Run service account → 啟動時注入環境變數
- Code 內絕對不 hardcode

### Observability

- Structured logging（JSON format，用 `structlog`）
- 所有金流操作帶 `order_id` 作為 correlation ID
- Cloud Logging 抓 ERROR level 自動發 alert

---

## Local Setup

```bash
git clone https://github.com/Azrialin/payment-mvp.git
cd payment-mvp

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt

cp .env.example .env

uvicorn main:app --reload
```

Swagger UI: `http://localhost:8000/docs`

---

## Deployment & CI/CD

### Environments

| 環境       | Runtime        | DB                    | Cache                   |
|------------|----------------|-----------------------|-------------------------|
| Local      | docker-compose | Postgres container    | Redis container         |
| Production | GCP Cloud Run  | Cloud SQL (Postgres)  | Memorystore (Redis)     |

### CI/CD Pipeline (GitHub Actions)

```
git push main
   │
   ▼
[CI] ruff lint + pytest
   │
   ▼
[CD] docker build → push to GCR
   │
   ▼
[CD] gcloud run deploy
   │
   ▼
[Smoke test] curl /index
```

### Secrets Injection

1. 在 GCP Secret Manager 建立 secrets（`ECPAY_HASH_KEY`、`ECPAY_HASH_IV`、`DATABASE_URL`…）
2. Cloud Run service account 給予 `Secret Manager Secret Accessor` 角色
3. Cloud Run deploy config 把 secrets 映射成環境變數
4. FastAPI 透過 `os.getenv()` 讀取

---

## Open Questions / TODO

- [x] **DB 選型**：Postgres vs MySQL → **採用 Postgres**（JSONB 對 audit log 友好）
- [ ] Pydantic v2 schema 要分 `Request` / `Response` / `DBModel` 三層嗎？
- [ ] ECPay callback 後：直接在 handler 改 DB，還是 push 到 Pub/Sub？（MVP 先直接改 DB）
- [ ] 退款 webhook ECPay 怎麼通知？需研究文件
- [ ] 是否要做最簡單的 HTML form 方便手動測試？還是 Postman/curl 就好？
- [ ] Testing 策略：webhook 驗證、state machine、idempotency 三項 unit test 怎麼寫？

---

## Roadmap

- [x] Project scaffolding
- [ ] docker-compose (FastAPI + Postgres + Redis)
- [ ] Order CRUD (`POST /orders`, `GET /orders/{id}`)
- [ ] Order state machine
- [ ] ECPay sandbox integration + HMAC webhook
- [ ] Idempotency (Redis)
- [ ] Refund flow
- [ ] GitHub Actions CI/CD pipeline
- [ ] GCP Cloud Run deployment
- [ ] GKE Autopilot migration
- [ ] Stripe adapter

---

## Phasing

| Phase   | 期間          | 目標                                                          |
|---------|---------------|---------------------------------------------------------------|
| Phase 1 | 5/19 – 6/5    | FastAPI 骨架 + Docker compose + Order CRUD                    |
| Phase 2 | 6/15 – 7/15   | 串 ECPay sandbox + idempotency + HMAC + state machine + 部署  |
| Phase 3 | 7/15 – 8/15   | Stripe adapter + 退款流程 + README + 架構圖                   |

---

## References

- [ECPay 開發者文件](https://developers.ecpay.com.tw/)
- [FastAPI 官方教學](https://fastapi.tiangolo.com/tutorial/)
- [Stripe Webhooks Best Practices](https://stripe.com/docs/webhooks)

---

## License

MIT
