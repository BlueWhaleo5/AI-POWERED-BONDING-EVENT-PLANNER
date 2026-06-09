# BondAI

> AI-powered Teambuilding & Event Planning Platform — Built with **zero cloud costs** in mind.

## Stack

| Layer | Tech |
|---|---|
| Frontend | Next.js 15 + TailwindCSS |
| Backend | FastAPI + Python 3.12 |
| Database | Supabase PostgreSQL |
| Vector DB | Qdrant Cloud |
| LLM | Gemini 1.5 Flash / Groq |
| Data Source | OpenStreetMap Overpass API |
| Storage | Supabase Storage |

## Quick Start

```bash
# 1. Backend
cd backend
python -m venv venv && venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env  # Fill in API keys
python scripts/seed_venues.py  # Seed initial venue data
uvicorn app.main:app --reload

# 2. Frontend
cd frontend
npm install
npm run dev
```

## Project Structure

```
BONDAI/
├── README.md                  # Hướng dẫn khởi chạy dự án, giới thiệu công nghệ & tài liệu
├── architecture.md            # Tài liệu thiết kế hệ thống chi tiết (System Architecture)
├── docker-compose.yml         # Thiết lập các container dịch vụ dưới local (PostgreSQL, Qdrant, MinIO, Redis)
├── start_dev.ps1              # Script PowerShell tự động cấu hình môi trường phát triển & chạy dự án
├── BONDAI.pdf                 # Slide/Tài liệu giới thiệu đề xuất dự án
│
├── MinIORaw/                  # Dữ liệu JSON thô cào từ OpenStreetMap qua các lần crawl
│   ├── da_nang_*.json         # Dữ liệu venue Đà Nẵng
│   ├── hanoi_*.json           # Dữ liệu venue Hà Nội
│   └── ho_chi_minh_city_*.json# Dữ liệu venue TP.HCM
│
├── backend/                   # Dự án Backend (FastAPI + Python 3.12)
│   ├── requirements.txt       # Định nghĩa các thư viện Python phụ thuộc
│   ├── alembic.ini            # Cấu hình công cụ migrations Alembic
│   ├── alembic/               # Chứa các file migrations cấu trúc cơ sở dữ liệu
│   │   └── versions/          # Bản ghi chi tiết lịch sử cập nhật bảng DB
│   ├── scripts/               # Các scripts chạy một lần hoặc định kỳ
│   │   ├── seed_venues.py     # Seed dữ liệu ban đầu cho các thành phố chính từ OSM
│   │   └── enrich_existing.py # Tối ưu & bổ sung địa chỉ (Nominatim), ảnh (Wikimedia/Goong) cho dataset cũ
│   └── app/                   # Mã nguồn ứng dụng FastAPI chính
│       ├── main.py            # Entry point - Cài đặt ứng dụng FastAPI, cấu hình middlewares, routers
│       ├── core/              # Các cấu hình hệ thống cốt lõi
│       │   ├── config.py      # Quản lý cấu hình & biến môi trường sử dụng Pydantic Settings
│       │   └── security.py    # Xử lý băm mật khẩu và mã hóa/giải mã JWT token
│       ├── db/                # Kết nối Cơ sở dữ liệu
│       │   ├── session.py     # Cấu hình engine kết nối không đồng bộ tới Supabase (PostgreSQL)
│       │   └── qdrant.py      # Client kết nối với Vector DB Qdrant Cloud
│       ├── models/
│       │   └── models.py      # Định nghĩa toàn bộ schema ORM (7 bảng hệ thống: User, Venue, Event, v.v.)
│       ├── schemas/
│       │   └── schemas.py     # Định nghĩa các Pydantic schemas (Request/Response validation)
│       ├── utils/
│       │   └── geo.py         # Hàm hỗ trợ tính toán khoảng cách địa lý (ST_DWithin, Great-Circle)
│       ├── workers/           # Quản lý Celery Background Task Worker
│       │   ├── celery_app.py  # Khởi tạo ứng dụng Celery và cấu hình Redis broker
│       │   └── embedding_tasks.py # Tác vụ nền tính toán vector embedding (Gemini) & đưa vào Qdrant
│       ├── api/v1/routers/    # Các API endpoints chia theo module
│       │   ├── auth.py        # /register, /login, /me (Đăng ký, Đăng nhập, thông tin User)
│       │   ├── venues.py      # /search (Tìm kiếm semantic), /seed/osm (Tải data OSM), /{id}
│       │   └── proposals.py   # /generate (Tạo đề xuất AI), /{id}/share, /vote (Bình chọn địa điểm)
│       └── services/          # Các tầng nghiệp vụ (Business Logic Layers)
│           ├── ai/
│           │   └── orchestrator.py # Điều phối Gemini Flash (hoặc Groq fallback) để sinh ý tưởng/lịch trình
│           ├── venue/
│           │   └── search.py  # Thực hiện truy vấn tìm kiếm Vector trên Qdrant kết hợp lọc thuộc tính
│           ├── scraper/
│           │   └── venue_scraper.py # Trình cào OSM với tích hợp làm sạch địa chỉ, tìm ảnh, đánh giá chất lượng
│           └── storage.py     # Wrapper tương tác lưu trữ (MinIO Local hoặc Cloudflare R2 công cộng)
│
└── frontend/                  # Dự án Frontend (Next.js 15 + React 19 + TailwindCSS)
    ├── package.json           # Cấu hình các lệnh scripts và dependencies của dự án Node.js
    ├── next.config.ts         # File cấu hình tùy chỉnh cho Next.js 15
    ├── tsconfig.json          # Cấu hình TypeScript compiler cho dự án
    ├── tailwind.config.ts     # Cấu hình hệ thống thiết kế (Design tokens) của TailwindCSS
    ├── public/                # Chứa các tài nguyên tĩnh như ảnh, favicon, logos
    └── src/                   # Mã nguồn chính của Frontend
        └── app/               # Next.js App Router (File-system routing)
            ├── layout.tsx     # Cấu hình layout dùng chung toàn bộ ứng dụng (fonts, providers)
            ├── page.tsx       # Trang chủ - Tìm kiếm venue & lên kế hoạch teambuilding
            └── globals.css    # Chứa định nghĩa style toàn cục & các lớp CSS Tailwind
```

## API Documentation

Start the backend and visit: http://localhost:8000/api/docs
