# BondAI — Kiến Trúc Hệ Thống Tổng Quan

> B2B SaaS Platform · AI-powered Teambuilding & Event Planning

---

## 1. Tổng Quan Hệ Thống (High-Level Architecture)

```mermaid
graph TB
    subgraph CLIENT["🖥️ CLIENT LAYER"]
        BROWSER["Browser / Mobile Web"]
    end

    subgraph FRONTEND["🎨 FRONTEND — Next.js 15 (App Router)"]
        UI_PAGES["Pages & Components\n(React Server Components)"]
        THREE["3D Viewer\n(Three.js / Babylon.js)"]
        AUTH_FE["Auth Client\n(NextAuth.js)"]
        STATE["State Management\n(Zustand + React Query)"]
    end

    subgraph GATEWAY["🔀 API GATEWAY — Kong / Nginx"]
        RATE_LIMIT["Rate Limiting"]
        JWT_VERIFY["JWT Verification"]
        LOAD_BALANCE["Load Balancing"]
    end

    subgraph BACKEND["⚙️ BACKEND — FastAPI (Python 3.12)"]
        REST_API["REST API Layer\n(FastAPI Routers)"]
        WS["WebSocket Server\n(Realtime Collab)"]
        AUTH_SVC["Auth Service\n(JWT + OAuth2)"]
        PROPOSAL_SVC["Proposal Service"]
        VENUE_SVC["Venue Search Service"]
        SPATIAL_SVC["Spatial Computing Service\n(3DGS / NeRF Processing)"]
        SCRAPER_SVC["Scraper Service\n(Venue Data Ingestion)"]
    end

    subgraph TASK_QUEUE["📋 ASYNC TASK QUEUE"]
        CELERY["Celery Workers"]
        REDIS_BROKER["Redis Broker"]
        BEAT["Celery Beat\n(Scheduled Jobs)"]
    end

    subgraph AI_ENGINE["🤖 AI ENGINE"]
        ORCHESTRATOR["LangChain Orchestrator\n(GPT-4o / GPT-4o-mini)"]
        RERANKER["Cohere Rerank v3.5"]
        EMBEDDER["OpenAI text-embedding-3-large"]
    end

    subgraph DATABASES["🗄️ DATABASE LAYER"]
        PG[("PostgreSQL 16\n(Primary DB)")]
        QDRANT[("Qdrant\n(Vector Search)")]
        REDIS_CACHE[("Redis\n(Cache + Sessions)")]
        S3["Cloudflare R2\n(Object Storage: 3D Assets, Images)"]
    end

    subgraph INFRA["☁️ INFRASTRUCTURE"]
        DOCKER["Docker Compose / K8s"]
        MONITOR["Grafana + Prometheus"]
        LOG["Loki + Promtail"]
    end

    BROWSER --> FRONTEND
    FRONTEND --> GATEWAY
    GATEWAY --> BACKEND
    BACKEND --> TASK_QUEUE
    BACKEND --> AI_ENGINE
    BACKEND --> DATABASES
    TASK_QUEUE --> AI_ENGINE
    TASK_QUEUE --> DATABASES
    AI_ENGINE --> DATABASES
```

---

## 2. Frontend Architecture

### Tech Stack
| Thành phần | Công nghệ | Lý do chọn |
|---|---|---|
| Framework | Next.js 15 (App Router) | RSC, SSR, streaming UI |
| Styling | TailwindCSS + shadcn/ui | Tốc độ build, nhất quán |
| 3D Engine | Three.js + @react-three/fiber | Web-native, ecosystem lớn |
| State | Zustand (global) + TanStack Query | Đơn giản, hiệu năng cao |
| Auth | NextAuth.js v5 (Auth.js) | Tích hợp OAuth2, JWT |
| Form | React Hook Form + Zod | Validation type-safe |
| Realtime | Socket.IO Client | Collab workspace |

> [!TIP]
> **Đề xuất tối ưu:** Thay Babylon.js bằng `@react-three/fiber + drei` — nhẹ hơn, dễ tích hợp React hơn, ecosystem plugin phong phú hơn.

### Frontend Flow

```mermaid
sequenceDiagram
    participant U as User (HR/Admin)
    participant FE as Next.js 15
    participant GW as API Gateway
    participant BE as FastAPI

    U->>FE: Truy cập /create-event
    FE->>FE: Render Input Matrix Form (RSC)
    U->>FE: Nhập thông số (ngân sách, số người, mục tiêu)
    FE->>GW: POST /api/proposals/generate
    GW->>BE: Forward + JWT verify
    BE-->>FE: 202 Accepted + task_id
    FE->>FE: Poll /api/tasks/{task_id} (React Query)
    BE-->>FE: Proposal data (streaming chunks)
    FE->>FE: Render Proposal Card + 3D Venue Viewer
    U->>FE: Click "Share voting link"
    FE->>BE: POST /api/proposals/{id}/share
    BE-->>FE: Public voting URL
    FE->>U: Copy link → Gửi cho nhân viên
```

### Component Tree (Chính)

```mermaid
graph TD
    APP["app/layout.tsx\n(RootLayout + Providers)"]
    APP --> DASH["(dashboard)/layout.tsx"]
    APP --> AUTH_PAGES["(auth)/login | register"]
    APP --> PUBLIC["(public)/vote/[token]"]

    DASH --> CREATE["/create-event\nInputMatrixForm"]
    DASH --> PROPOSALS["/proposals\nProposalList"]
    DASH --> WORKSPACE["/workspace/[id]\nCollabWorkspace"]
    DASH --> VENUES["/venues/[id]\nSpatialViewer"]

    CREATE --> INPUT_MATRIX["InputMatrixForm\n• BudgetSlider\n• TeamSizeInput\n• ObjectiveSelector\n• DateRangePicker"]

    VENUES --> VIEWER_3D["SpatialViewer\n• ThreeCanvas\n• GaussianSplatRenderer\n• VenueInfoPanel\n• VRModeToggle"]

    WORKSPACE --> COLLAB["CollabWorkspace\n• ProposalEditor\n• CommentThread\n• VersionHistory\n(Socket.IO realtime)"]
```

---

## 3. Backend Architecture

### Tech Stack
| Thành phần | Công nghệ | Lý do chọn |
|---|---|---|
| Framework | FastAPI + Python 3.12 | Async-native, OpenAPI tự động |
| Task Queue | Celery 5 + Redis | Xử lý async (Proposal gen, Scraping) |
| Auth | python-jose + passlib | JWT HS256 / RS256 |
| ORM | SQLAlchemy 2.0 async + Alembic | Type-safe, migration dễ |
| HTTP Client | httpx (async) | Gọi external APIs |
| Scraper | Playwright + BeautifulSoup4 | Dynamic page scraping |
| Validation | Pydantic v2 | Schema cực kỳ nhanh |

> [!TIP]
> **Đề xuất tối ưu:** Thêm **Temporal.io** cho workflow orchestration phức tạp (thay thế phần Celery chains) — đảm bảo durability, retry tốt hơn cho luồng tạo proposal dài.

### Backend Service Flow

```mermaid
flowchart TD
    REQ["API Request\n(JWT verified)"] --> ROUTER["FastAPI Router"]
    ROUTER --> |"POST /proposals/generate"| PROPOSAL_SVC
    ROUTER --> |"GET /venues/search"| VENUE_SVC
    ROUTER --> |"POST /venues/scrape"| SCRAPER_SVC
    ROUTER --> |"WS /ws/workspace"| WS_SVC["WebSocket Handler"]

    subgraph PROPOSAL_SVC["Proposal Service"]
        P1["1. Validate Input Matrix"] --> P2["2. Enqueue Celery Task"]
        P2 --> P3["3. Return task_id"]
    end

    subgraph CELERY_WORKER["Celery Worker (Async)"]
        C1["Receive task"] --> C2["Call AI Orchestrator"]
        C2 --> C3["Format Proposal JSON"]
        C3 --> C4["Save to PostgreSQL"]
        C4 --> C5["Notify via WebSocket"]
    end

    subgraph VENUE_SVC["Venue Search Service"]
        V1["Embed query\n(OpenAI)"] --> V2["Qdrant ANN Search"]
        V2 --> V3["Cohere Rerank"]
        V3 --> V4["Enrich from PostgreSQL"]
        V4 --> V5["Return ranked venues"]
    end

    subgraph SCRAPER_SVC["Scraper Service (Background)"]
        S1["Playwright crawl\n(foody.vn, traveloka...)"] --> S2["BeautifulSoup parse"]
        S2 --> S3["LLM normalize data"]
        S3 --> S4["Embed + Upsert Qdrant"]
        S4 --> S5["Insert PostgreSQL"]
    end

    PROPOSAL_SVC --> CELERY_WORKER
    WS_SVC --> REDIS_PUB["Redis Pub/Sub\n(broadcast updates)"]
```

### API Structure

```
api/
├── v1/
│   ├── auth/          (POST /register, /login, /refresh)
│   ├── proposals/     (CRUD + /generate + /share)
│   ├── venues/        (GET /search + /[id] + POST /scrape)
│   ├── workspaces/    (CRUD + members + comments)
│   ├── votes/         (public endpoint, no auth)
│   └── admin/         (dashboard stats, venue management)
└── ws/
    └── workspace      (WebSocket realtime collab)
```

---

## 4. Database Architecture

### PostgreSQL 16 — Schema Chính

```mermaid
erDiagram
    ORGANIZATIONS {
        uuid id PK
        string name
        string plan "free|pay_per_use|pro|enterprise"
        int monthly_credits
        timestamp created_at
    }

    USERS {
        uuid id PK
        uuid org_id FK
        string email
        string hashed_password
        string role "admin|hr|viewer"
        timestamp created_at
    }

    PROPOSALS {
        uuid id PK
        uuid org_id FK
        uuid created_by FK
        jsonb input_matrix "budget, team_size, objectives..."
        jsonb content "AI-generated full proposal"
        string status "pending|processing|done|failed"
        string share_token
        timestamp created_at
    }

    PROPOSAL_VENUES {
        uuid proposal_id FK
        uuid venue_id FK
        int rank
        float score
        jsonb customization "specific notes for this event"
    }

    VENUES {
        uuid id PK
        string name
        string city
        string address
        int capacity_min
        int capacity_max
        decimal price_per_person
        string[] amenities
        string[] venue_types
        float avg_rating
        string spatial_model_url "R2 URL to 3DGS file"
        timestamp last_scraped_at
    }

    WORKSPACES {
        uuid id PK
        uuid proposal_id FK
        jsonb editor_state "collaborative doc state"
        timestamp updated_at
    }

    COMMENTS {
        uuid id PK
        uuid workspace_id FK
        uuid user_id FK
        text content
        timestamp created_at
    }

    VOTE_SESSIONS {
        uuid id PK
        uuid proposal_id FK
        string public_token
        timestamp expires_at
    }

    VOTE_RESPONSES {
        uuid id PK
        uuid session_id FK
        string voter_name
        uuid venue_id FK
        int rating
        text feedback
    }

    ORGANIZATIONS ||--o{ USERS : "has"
    ORGANIZATIONS ||--o{ PROPOSALS : "creates"
    USERS ||--o{ PROPOSALS : "creates"
    PROPOSALS ||--o{ PROPOSAL_VENUES : "includes"
    VENUES ||--o{ PROPOSAL_VENUES : "featured_in"
    PROPOSALS ||--o| WORKSPACES : "has"
    WORKSPACES ||--o{ COMMENTS : "contains"
    PROPOSALS ||--o{ VOTE_SESSIONS : "has"
    VOTE_SESSIONS ||--o{ VOTE_RESPONSES : "receives"
```

### Qdrant — Vector Database

```mermaid
graph LR
    subgraph QDRANT["Qdrant Collections"]
        VC["venues_collection\n─────────────\nvector: 3072-dim\n(text-embedding-3-large)\n\nPayload fields:\n• venue_id (UUID)\n• city\n• capacity_range\n• price_tier\n• venue_type[]  \n• amenities[]\n• avg_rating"]
    end

    QUERY["Search Query\n'Không gian ngoài trời\n50 người, HCM,\n≤500k/người'"] --> EMBED["OpenAI Embed\n(text-embedding-3-large)"]
    EMBED --> |"3072-dim vector"| ANN["Qdrant ANN Search\nHNSW index\ntop-20 candidates"]
    ANN --> FILTER["Payload Filter\n• city = 'HCM'\n• capacity includes 50\n• price_per_person ≤ 500k"]
    FILTER --> RERANK["Cohere Rerank v3.5\ntop-5 final results"]
    RERANK --> ENRICH["Enrich from PostgreSQL\n(photos, spatial_model_url...)"]
    ENRICH --> RESPONSE["Ranked Venue List"]
```

### Geo & Scaling Strategy (towards 100M+ venues)

The product's access pattern is fixed: users always search "places to go in
**province/city X**" — every read and write is naturally scoped by `city`.
The data layer is designed around that invariant so growth only ever requires
*adding more rows/points*, not re-architecting:

| Concern | Approach | Why |
|---|---|---|
| Spatial accuracy | **PostGIS** `geography(Point, 4326)` column (`venues.location`), kept in sync with `latitude`/`longitude` via an ORM `before_insert`/`before_update` listener, backed by a **GiST index** | Enables `ST_DWithin`/`ST_Distance` (great-circle, no latitude skew) for duplicate detection and future radius search — accurate at any latitude, unlike a naive lat/lon bounding box |
| Postgres scale | **Index-first, no table partitioning** — composite B-tree `(city, district)`, GIN on array columns (`venue_types`, `amenities`, `suitable_activities`), GiST on `location`, BRIN on `created_at`/`last_scraped_at` | `venues.id` is FK-referenced by `proposal_venues` and `vote_responses`; native declarative partitioning would force a composite `(id, city)` PK and cascade composite FKs/denormalization through the schema. Good indexes alone comfortably carry a single table to ~100-200M rows |
| Search scale | **Qdrant custom sharding** keyed by province/city (`shard_number=64`, `ShardingMethod.CUSTOM`) — every upsert/search passes `shard_key_selector=<city>` | Routes ANN search straight to that province's shard instead of scanning the whole collection — query latency stays flat as total data grows. Qdrant has no FK constraints, so sharding here avoids the Postgres partitioning trade-off entirely |
| Geo filtering | `geo` payload field (`GeoPoint`) + Qdrant `geo` payload index (`PayloadSchemaType.GEO`) | Enables real `GeoRadius`/`GeoBoundingBox` filters ("within 5km of here"), beyond simple `city` string matching |
| Postgres↔Qdrant consistency | `embed_and_index_venue` Celery tasks are dispatched **only after `db.commit()` succeeds** (not after `db.flush()`) | Prevents drift: a rolled-back Postgres write can never produce an orphaned Qdrant point |

> [!NOTE]
> Deliberately **not** doing yet: Postgres table partitioning (FK cascade cost
> too high relative to benefit at this scale) and Kafka/CDC (Celery+Redis
> already matches the actual throughput — venue ingestion rate, not a
> high-frequency event stream). Both remain natural next steps if/when actual
> data volume proves index-only Postgres insufficient.

### Redis — Usage Map

```mermaid
graph LR
    subgraph REDIS["Redis 7 (Single Instance / Cluster)"]
        SESSIONS["Sessions & JWT\nKey: session:{user_id}\nTTL: 24h"]
        TASK_STATUS["Task Status\nKey: task:{task_id}\nTTL: 1h"]
        RATE["Rate Limiting\nKey: ratelimit:{ip}\nTTL: 60s"]
        PUBSUB["Pub/Sub\nChannel: workspace:{id}"]
        BROKER["Celery Broker\nQueue: default, ai, scraper"]
        CACHE["API Cache\nKey: venues:{query_hash}\nTTL: 15min"]
    end
```

---

## 5. AI/ML Pipeline — Proposal Generation

```mermaid
sequenceDiagram
    participant CW as Celery Worker
    participant ORC as LangChain Orchestrator
    participant GPT as GPT-4o
    participant VEC as Venue Search
    participant PG as PostgreSQL

    CW->>ORC: generate_proposal(input_matrix)
    
    ORC->>ORC: 1. Parse & validate input
    ORC->>GPT: 2. Expand soft params\n(objectives → activities list)
    GPT-->>ORC: Structured activity requirements

    ORC->>VEC: 3. Semantic venue search\n(expanded requirements)
    VEC-->>ORC: Top-5 ranked venues

    ORC->>PG: 4. Fetch venue details + photos
    PG-->>ORC: Full venue records

    ORC->>GPT: 5. Generate full proposal\n(venues + activities + schedule + budget breakdown)
    Note over ORC,GPT: Structured Output (JSON mode)\nusing GPT-4o function calling
    GPT-->>ORC: Proposal JSON

    ORC->>ORC: 6. Validate schema (Pydantic)
    ORC->>PG: 7. Save proposal
    ORC-->>CW: Done → notify via Redis Pub/Sub
```

---

## 6. Spatial Computing Pipeline

```mermaid
flowchart LR
    subgraph CAPTURE["📷 Data Capture"]
        PHONE["Venue Partner\nRecord video (iPhone/Android)"]
        UPLOAD["Upload to R2\n(raw video)"]
    end

    subgraph PROCESS["⚙️ Processing (GPU Server)"]
        COLMAP["COLMAP\nSfM - Camera poses"]
        TRAIN["3DGS Training\n(gaussian-splatting)\n~30min on RTX 4090"]
        EXPORT["Export .ply / .splat file"]
    end

    subgraph SERVE["🌐 Serving"]
        R2["Cloudflare R2\n(3DGS assets CDN)"]
        VIEWER["Three.js Viewer\n(@pmndrs/drei splat)"]
    end

    PHONE --> UPLOAD
    UPLOAD --> COLMAP
    COLMAP --> TRAIN
    TRAIN --> EXPORT
    EXPORT --> R2
    R2 --> VIEWER
```

> [!NOTE]
> **Đề xuất tối ưu:** Dùng **Luma AI API** thay vì self-host 3DGS training — giảm chi phí GPU, cho phép scale out nhanh hơn trong giai đoạn MVP.

---

## 7. Infrastructure & DevOps

```mermaid
graph TB
    subgraph LOCAL["💻 Local Dev"]
        DC["docker-compose.yml\n(FastAPI + Next.js + PG + Qdrant + Redis)"]
    end

    subgraph CI["🔧 CI/CD — GitHub Actions"]
        LINT["Ruff + ESLint"]
        TEST["pytest + Vitest"]
        BUILD["Docker Build + Push"]
    end

    subgraph PROD["🚀 Production"]
        VPS["Railway / Render\n(App Servers)"]
        SUPABASE["Supabase\n(Managed PostgreSQL)"]
        QDRANT_CLOUD["Qdrant Cloud\n(Managed Vector DB)"]
        REDIS_CLOUD["Upstash Redis\n(Serverless Redis)"]
        R2_CDN["Cloudflare R2\n(3D Assets + Images)"]
    end

    subgraph MONITOR["📊 Monitoring"]
        GRAFANA["Grafana Cloud\n(Metrics + Alerts)"]
        SENTRY["Sentry\n(Error Tracking)"]
        POSTHOG["PostHog\n(Product Analytics)"]
    end

    LOCAL --> CI
    CI --> PROD
    PROD --> MONITOR
```

> [!TIP]
> **Đề xuất production stack tối ưu cho startup:**
> - **Railway** (FastAPI + Celery) — dễ deploy, auto-scaling, giá cạnh tranh
> - **Supabase** (PostgreSQL) — có thêm Auth, Realtime, Storage nếu cần
> - **Qdrant Cloud** — managed, free tier 1GB
> - **Upstash Redis** — serverless, pay-per-request, phù hợp early stage

---

## 8. Tóm Tắt Tech Stack & Đề Xuất

| Layer | Spec gốc | Đề xuất tối ưu | Lý do |
|---|---|---|---|
| 3D Framework | Three.js / Babylon.js | Three.js + @react-three/fiber | Gắn kết tốt hơn với React ecosystem |
| 3DGS Training | Self-host | **Luma AI API** | Không cần GPU server, MVP nhanh hơn |
| Workflow | Celery chains | **Celery + Redis** (giữ) | Đủ tốt cho MVP; xem xét Temporal sau |
| Vector DB | Qdrant | **Qdrant** (giữ) | Hiệu năng tốt, open-source, managed cloud |
| Deployment | K8s | **Railway** | Đơn giản hơn cho team nhỏ |
| Analytics | — | **PostHog** (thêm mới) | Self-hostable, track user funnel |
| Error tracking | — | **Sentry** (thêm mới) | Thiết yếu cho production |
