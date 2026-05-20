# Payment MVP — 系統概念圖解

> 這份文件用 mermaid 圖把專案的核心觀念視覺化。每做完一個 Step 會回來補圖。
>
> **怎麼看圖**：VS Code 用 `Cmd+Shift+V` 開 markdown preview（或裝 "Markdown Preview Mermaid Support" 擴充）。GitHub 直接 render。

---

## 1. 整體架構：你的 Mac → Docker → 三個容器

```mermaid
flowchart TB
    subgraph Mac["💻 你的 Mac (Host)"]
        client["Client<br/>curl / browser"]
        tableplus["TablePlus<br/>(DB GUI)"]
    end

    subgraph Docker["🐳 Docker Engine"]
        subgraph stack["payment-mvp compose stack"]
            app["📦 app container<br/>FastAPI + uvicorn<br/>port 8000"]
            pg["📦 postgres container<br/>PostgreSQL 16<br/>port 5432"]
            redis["📦 redis container<br/>Redis 7<br/>port 6379"]

            v1[("💾 postgres-data<br/>volume")]
            v2[("💾 redis-data<br/>volume")]
        end
    end

    client -->|"localhost:8000"| app
    tableplus -->|"localhost:5432"| pg

    app -.->|"postgres:5432<br/>(內部 DNS)"| pg
    app -.->|"redis:6379"| redis

    pg --- v1
    redis --- v2
```

**關鍵觀念**：
- 容器之間用 **service 名稱**當 hostname（`postgres:5432`、`redis:6379`）— 因為它們在同一個 compose network
- Mac 跟容器之間用 **port mapping**（`8000:8000`、`5432:5432`）— compose yaml 裡的 `ports:` 那段做的事
- 資料存在 **volume**，不存在 container — 砍 container 不會丟資料

---

## 2. Docker 三大概念：Image / Container / Volume

```mermaid
flowchart LR
    df["📄 Dockerfile<br/>(食譜)"] -->|"docker build"| img["🖼️ Image<br/>(凍結的快照)"]
    img -->|"docker run"| c1["📦 Container 1<br/>(運行的實例)"]
    img -.->|"can run many"| c2["📦 Container 2"]
    img -.-> c3["📦 Container 3"]

    c1 <-->|"mount"| vol[("💾 Volume<br/>(永久儲存)")]

    style df fill:#fef3c7
    style img fill:#dbeafe
    style c1 fill:#dcfce7
    style c2 fill:#dcfce7
    style c3 fill:#dcfce7
    style vol fill:#fce7f3
```

| 概念 | 是什麼 | 改了會怎樣 |
|------|--------|-----------|
| **Image** | 「凍結」的程式 + 依賴 | 改 `requirements.txt` / `Dockerfile` 要重 build |
| **Container** | image 的運行實例 | 砍掉重建沒事，**裡面的檔案異動會丟** |
| **Volume** | 容器外的持久儲存 | 只有 `docker compose down -v` 會清掉 |

---

## 3. 一次請求的旅程：`curl localhost:8000/index`

```mermaid
sequenceDiagram
    participant U as 你 (curl)
    participant M as Mac port 8000
    participant D as Docker port mapping
    participant A as app container :8000
    participant F as FastAPI route

    U->>M: GET /index
    M->>D: 轉發
    D->>A: 進到容器
    A->>F: uvicorn 路由
    F->>F: 執行 index() 函式
    F-->>A: return {"status":"ok"}
    A-->>D: HTTP 200
    D-->>M: 轉回 Mac
    M-->>U: {"status":"ok"}
```

**等之後加 DB 之後會變這樣（preview）**：

```mermaid
sequenceDiagram
    participant U as 你
    participant F as FastAPI
    participant DB as Postgres
    participant R as Redis

    U->>F: POST /orders {amount, currency}
    F->>R: 檢查 Idempotency-Key
    R-->>F: 沒看過這個 key
    F->>DB: INSERT INTO orders
    DB-->>F: 回傳 order_id
    F->>DB: INSERT INTO payment_events (order_created)
    F->>R: 快取 response
    F-->>U: 201 {"order_id": "..."}
```

---

## 4. 環境變數從哪來：三個來源、有優先順序

```mermaid
flowchart LR
    subgraph sources["變數來源"]
        A["🥇 docker-compose.yml<br/>environment:"]
        B["🥈 .env 檔"]
        C["🥉 Settings class 預設值"]
    end

    A -->|inject 到| OS["容器 OS env"]
    B -.->|"load_dotenv() 才會載入"| OS
    OS --> P["pydantic-settings<br/>Settings()"]
    C -.->|"如果都沒設"| P

    P --> APP["app.core.config.settings"]

    style A fill:#fef3c7
    style B fill:#e0e7ff
    style C fill:#fce7f3
```

| 你怎麼啟動 app | 變數從哪來 |
|-------------|----------|
| `docker compose up` | docker-compose 的 `environment:` |
| Mac 本機 `uvicorn ...` | `.env` 檔（要 `pydantic-settings` 設 `env_file=".env"`） |
| GCP Cloud Run | Cloud Run config → Secret Manager |
| GitHub Actions CI | repo Secrets |

> **同一份 code 跑遍四種環境**，這就是 12-Factor App 的精神。

---

## 5. ORM 映射：Python class ↔ DB table

寫 `class Order(Base):` 不是寫資料，是寫「**這張表長什麼樣子**」。

```mermaid
flowchart LR
    subgraph python["Python 端 (app/models/order.py)"]
        cls["class Order(Base):<br/>__tablename__ = 'orders'<br/><br/>id: UUID, primary_key=True<br/>amount: int<br/>status: OrderStatus<br/>..."]
    end

    subgraph db["PostgreSQL"]
        tbl["CREATE TABLE orders (<br/>  id UUID PRIMARY KEY,<br/>  amount INTEGER,<br/>  status order_status,<br/>  ...<br/>);"]
    end

    cls ==>|"Alembic migration<br/>(Step 2.5)"| tbl

    style python fill:#dbeafe
    style db fill:#fef3c7
```

**每個欄位的對應**：

```mermaid
flowchart LR
    P["amount: Mapped[int] =<br/>mapped_column(Integer, nullable=False)"]
    S["amount INTEGER NOT NULL"]
    P ==>|maps to| S

    style P fill:#dbeafe
    style S fill:#fef3c7
```

| Python 寫法 | SQL 對應 |
|------------|---------|
| `Mapped[int]` | 型別註記（給 IDE / mypy 看的） |
| `mapped_column(Integer, ...)` | DB 端真正的 column 定義 |
| `nullable=False` | `NOT NULL` |
| `unique=True` | `UNIQUE` |
| `default=uuid.uuid4` | Python 端生（INSERT 前算好） |
| `server_default=func.now()` | DB 端生（`NOW()`） |

---

## 6. 訂單狀態機（State Machine）

CLAUDE.md 紅線：**「狀態轉換照 state machine 走，禁止跨步」**。

```mermaid
stateDiagram-v2
    [*] --> pending: POST /orders

    pending --> awaiting_payment: POST /checkout<br/>(產生付款連結)

    awaiting_payment --> paid: webhook 成功
    awaiting_payment --> failed: webhook 失敗

    paid --> refund_pending: POST /refund

    refund_pending --> refunded: webhook 確認

    failed --> [*]
    refunded --> [*]

    note right of pending
        OrderStatus.pending
    end note

    note right of paid
        💰 錢真的到手了
    end note
```

**規則**：
- ❌ `pending` 不能直接跳到 `paid`（少跑 checkout 那一步）
- ❌ `failed` 訂單不能退款（沒收到錢退什麼）
- ✅ 每次轉換都寫一筆到 `payment_events`（audit log）
- ✅ 重複的 webhook 只觸發一次狀態變更（dedup）

---

## 7. DB Schema (ER 圖)

```mermaid
erDiagram
    orders ||--o{ payment_events : "1 to many"

    orders {
        UUID id PK
        UUID user_id
        INTEGER amount "以分為單位"
        VARCHAR currency "TWD/USD/..."
        ENUM status "pending/paid/refunded/..."
        VARCHAR gateway "ecpay/stripe"
        VARCHAR gateway_order_id UK "外部 ID, unique"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    payment_events {
        UUID id PK
        UUID order_id FK
        VARCHAR event_type "order_created/webhook_received/..."
        JSONB payload "raw payload for audit"
        TIMESTAMPTZ created_at
    }
```

**為什麼需要 `payment_events`？**

- 訂單表只記「現在狀態」(`status`)
- events 表記「**怎麼一路走到現在狀態的**」(audit log)
- 出 bug 時可以重建整個事件時間軸
- 對 ECPay webhook 的原始 payload 也存進來（`payload` JSONB），出爭議時有證據

---

## 8. 目前的專案結構

```mermaid
flowchart TD
    root["payment-mvp/"]
    root --> appdir["📁 app/<br/>(Python package)"]
    root --> docker["🐳 Dockerfile<br/>docker-compose.yml<br/>.dockerignore"]
    root --> env[".env / .env.example"]
    root --> docs["📁 docs/<br/>(本文件)"]
    root --> spec["payment_mvp.md<br/>(系統設計)"]
    root --> req["requirements.txt"]

    appdir --> main["main.py<br/>(FastAPI app entry)"]
    appdir --> core["📁 core/<br/>(跨 app 基礎元件)"]
    appdir --> models["📁 models/<br/>(SQLAlchemy ORM)"]

    core --> config["config.py<br/>(Settings)"]
    core --> db["db.py<br/>(engine, Base, get_db)"]

    models --> order["order.py<br/>(Order + OrderStatus)"]
    models --> event["payment_event.py<br/>(PaymentEvent)"]

    style root fill:#f0f9ff
    style appdir fill:#dbeafe
    style core fill:#fce7f3
    style models fill:#fef3c7
```

---

## 後續會補的圖（隨進度更新）

- [ ] Step 2.5：Alembic migration 流程（generate → review → upgrade）
- [ ] Step 2.6：完整 INSERT/SELECT 流程
- [ ] Phase 2：ECPay 三道防線（HMAC / order ID match / dedup）
- [ ] Phase 2：Idempotency-Key 的 Redis 流程
- [ ] Phase 3：CI/CD pipeline 完整圖
