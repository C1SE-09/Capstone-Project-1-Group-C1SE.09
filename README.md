# KinderLog — Capstone Project 1 (Group C1SE.09)

Voice-driven daily reports and kindergarten management platform for Vietnamese kindergartens, with bilingual Vietnamese/English (`vi`/`en`) UI. A teacher speaks a short summary of a child's day; the system transcribes it with **PhoWhisper**, extracts structured activities with a custom **LSTM BIO** model after human confirmation, and delivers daily reports, attendance, leave requests, health records, and two-way voice/text report discussions (including message unsend) to parents and school administrators.

**Tech Stack** — Flutter (Android / iOS / Web) · Next.js 15.5 (Admin Web) · FastAPI · PostgreSQL 16 · Redis 7 · MinIO · Celery & Celery Beat · PhoWhisper (STT) · LSTM BIO (Extraction) · Firebase FCM

---

## Repository Layout

```text
.
├── admin-web/         Next.js 15.5 Web Portal (School Admin & System/Bug-Report Admin)
├── backend/           FastAPI API, SQLAlchemy 2.0, Alembic migrations, Celery workers & Beat, RunPod STT
├── frontend/          Flutter mobile/web client for Teachers & Parents
├── load-tests/        Locust load & stress test suites (School Admin & Mobile API)
├── scripts/           VPS hardening & operational scripts
├── training/          Model training notebooks (LSTM BIO extraction)
├── docker-compose.yml
└── .github/workflows/ CI/CD pipelines (Backend, Flutter, Admin Web, VPS deploy, APK release)
```

> Local-only files (such as `.env`, model weights, `/docs/`, and `/design-system/`) are excluded via `.gitignore`.

---

## Part 1 — Live Web & Production Deployment (Current)

The live production environment is deployed across **Vercel** (Admin Web), an **Ubuntu 24.04 VPS** (Backend API, PostgreSQL, Redis, MinIO, Celery Worker & Beat), and an on-demand **RunPod GPU Pod** (PhoWhisper STT).

### Live Endpoints

| Service | URL / Host | Description |
|---|---|---|
| **Admin Web (Vercel)** | <https://web-kinderlog.vercel.app/> | Centralized web portal for **School Admin** (`/school-admin`: classes, teachers, students, parents, schedules, health exams) and **Web Admin** (`/`: system overview, system health (VPS/RunPod/AI), & bug-report triage) |
| **Backend API (HTTPS)** | <https://160.191.87.202.sslip.io> | Production FastAPI service behind HTTPS (`GET /api/health` checks PostgreSQL & Redis) |

### Production Architecture Overview

| Node | Services | Notes |
|---|---|---|
| **Vercel** | `admin-web` (Next.js 15.5, Pages Router) | Auto-deployed on push; requires `NEXT_PUBLIC_API_BASE_URL=https://160.191.87.202.sslip.io` |
| **VPS (Ubuntu 24.04)** | `api` (Uvicorn, 3 workers, `--limit-concurrency 120`), `worker` (Celery `notifications`), `beat` (Celery Beat `PersistentScheduler`), `db` (PostgreSQL 16), `redis` (Redis 7 AOF), `minio` | Managed via `docker-compose.yml` (`restart: unless-stopped`); MinIO Console is bound to `127.0.0.1:9001` only |
| **RunPod GPU Pod** | Celery GPU worker (`-Q audio`) + PhoWhisper (`faster-whisper`) | Ephemeral CUDA compute; `redispatch_stuck_audio` on Celery Beat recovers queued jobs when the pod restarts |

### Running & Deploying Admin Web (`admin-web/`)

```bash
cd admin-web
npm install
# Configure .env.local with NEXT_PUBLIC_API_BASE_URL=https://160.191.87.202.sslip.io (or http://localhost:8000)
npm run dev      # local dev server at http://localhost:3001
npm run build    # production build (verified by CI)
```

### Continuous Deployment (GitHub Actions)

Workflows in `.github/workflows/`:
- **CI:** Backend (`ruff` + `pytest`), Frontend (`flutter analyze` + `flutter test`), Admin Web (`tsc` + `eslint` + `next build`).
- **CD (`deploy.yml`):** On merge/push to `develop` or `main`, GitHub Actions deploys updates to the VPS, runs `alembic upgrade heads`, force-recreates `api`, `worker`, and `beat`, and verifies `/api/health`. All credentials and SSH keys are stored strictly in **GitHub Secrets** (never committed to Git).
- **Release:** Automated Flutter APK GitHub Releases workflow with auto-incrementing version, retaining the latest 5 APK releases.

---

## Part 2 — Local Development (Docker Compose)

> **Note:** Team production/staging work runs on the VPS + Vercel setup above. The local Docker Compose instructions below are preserved for offline development, testing, and onboarding.

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) — must be **running**
- [Git](https://git-scm.com/download/win)
- Optional (for client development): [Flutter SDK](https://docs.flutter.dev/get-started/install) (Dart ≥ 3.0) and [Node.js 20+](https://nodejs.org/)

No local Python is required for running the backend stack; the API container ships its own Python 3.11.

### Setup

```powershell
git clone https://github.com/C1SE-09/Capstone-Project-1-Group-C1SE.09.git
cd Capstone-Project-1-Group-C1SE.09

# Create your local env file from the template
Copy-Item .env.example .env

# Build and start all services
docker compose up -d --build

# Apply database migrations and load demo data
docker compose exec api alembic upgrade heads
docker compose exec api python -m scripts.seed_demo --start-date 2026-09-01
```

First build takes 3–6 minutes (downloading Python, ffmpeg, dependencies). Later starts take a couple of seconds.

### Verify

```powershell
docker compose ps
```

All containers should be `Up`; `db`, `redis`, and `minio` should show `(healthy)`.

```powershell
# API health (checks PostgreSQL + Redis)
Invoke-RestMethod http://localhost:8000/api/health     # → status: healthy

# Database
docker compose exec db pg_isready -U kinderlog          # → accepting connections

# Redis
docker compose exec redis redis-cli ping                # → PONG

# Full round-trip: api → redis → worker → back
docker compose exec api python -c "from app.tasks.celery_app import ping; print(ping.delay().get(timeout=10))"
# → pong
```

Interactive API docs (non-production): <http://localhost:8000/docs>

### Local Services

| Service | Purpose | Host address |
|---|---|---|
| `api` | FastAPI HTTP server (Uvicorn) | http://localhost:8000 |
| `worker` | Celery background jobs (`-Q notifications`; audio/STT runs on RunPod GPU Pod) | — |
| `beat` | Celery Beat scheduler (07:40 reminders, stuck-audio redispatch) | — |
| `db` | PostgreSQL 16 | localhost:5433 (`${POSTGRES_HOST_PORT}`) |
| `redis` | Session store + Celery broker & result backend (AOF) | localhost:6379 |
| `minio` | S3-compatible object storage (audio, bug & private attachments) | http://localhost:9000 (Console: `127.0.0.1:9001`) |

PostgreSQL defaults to host port **5433** locally to avoid clashing with a locally installed PostgreSQL on 5432. Inside the Docker network it is still `db:5432`.

### Common Commands

Run all of these from the repository root:

```powershell
docker compose up -d              # start
docker compose up -d --build      # start, rebuilding images
docker compose ps                 # status
docker compose logs -f api        # follow one service's logs
docker compose restart api        # restart one service
docker compose exec api bash      # shell inside the api container
docker compose down               # stop, KEEP database data
docker compose down -v            # stop, DELETE database data
docker compose config             # validate compose file + .env
```

Code changes in `backend/` are volume-mounted — run `docker compose restart api` to apply (no rebuild needed). Changes to `requirements.txt` or `backend/Dockerfile` require `--build`.

### Troubleshooting

| Symptom | Fix |
|---|---|
| `error during connect` | Docker Desktop is not running |
| `variable is not set` warnings | Missing `.env` — copy it from `.env.example` in the repository root |
| `port is already allocated` | Find the owner: `netstat -ano \| findstr :8000` |
| `database "kinderlog" does not exist` | Volume was built with other credentials: `docker compose down -v` then `up` |
| Worker runs but tasks never finish | On Windows, Celery needs `--pool=solo` |
| Everything broken | `docker compose down -v` then `docker compose up --build` |

---

## Bug Reporting

KinderLog has a built-in **bug reporting** feature that lets teachers, parents, and admins submit bug reports from inside the app, and lets Web Admins triage them in the Admin Web dashboard.

### Quick Start

1. **From the app** — go to **Settings → Help & Support → Report a bug**.
2. **From the admin dashboard** — log in as Web Admin → **Bug Reports** menu.

### API

4 endpoints under `/api/bug-reports`:

| Method | Endpoint | Role |
|---|---|---|
| `POST` | `/api/bug-reports` | teacher / parent / admin |
| `GET` | `/api/bug-reports` | admin |
| `GET` | `/api/bug-reports/{id}` | admin |
| `PATCH` | `/api/bug-reports/{id}` | admin |

Interactive Swagger UI (local): <http://localhost:8000/docs#tag/bug-reports>

### Database

3 tables (created by Alembic migration `c1c17a05262a_add_bug_report_tables`):

- `bug_report` — main table
- `bug_report_attachment` — 1:N from `bug_report` (screenshots, logs)
- `bug_report_history` — 1:N from `bug_report` (audit trail of status changes)

### Testing

```powershell
cd backend
pytest tests/test_bug_reports.py tests/test_bug_report_notifications.py -v
```

### Seed Data (Local Only)

Run `backend/seed.sql` (after `alembic upgrade head`) to get local sample data:

- 1 local admin user (`admin` / `123456`)
- 5 sample bug reports covering all 5 statuses (`open` / `in_progress` / `resolved` / `closed` / `wont_fix`)
- 12 history entries (audit trail examples)

### Configuration

| Constant | Value | Description |
|---|---|---|
| `MAX_ATTACHMENT_SIZE_BYTES` | `5 * 1024 * 1024` (5 MB) | Max size per attachment (`backend/app/services/bug_report_service.py`) |
| `MAX_ATTACHMENTS_PER_REPORT` | `5` | Max attachments per report |
| `RATE_LIMIT_REPORTS_PER_HOUR` | `10` | Rate limit per user |
