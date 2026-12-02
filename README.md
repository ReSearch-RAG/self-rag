# Self-RAG (Self-Correcting Retrieval-Augmented Generation)

An evaluation-driven Retrieval-Augmented Generation (RAG) web application for uploading PDFs and chatting with them using hybrid search, cross-encoder reranking, automated retrieval evaluation, and query self-correction.

## Features

- **Authentication**: Email/password registration and login with JWT, plus Google Sign-In (`POST /auth/google`).
- **PDF Ingestion**: Uploads raw PDFs to Cloudflare R2, extracts and normalizes text, chunks by page/section, and stores `pgvector` embeddings + PostgreSQL full-text search indexes.
- **Hybrid Retrieval + Reranking**: Runs vector cosine similarity and PostgreSQL lexical search in parallel, merges results via Reciprocal Rank Fusion (RRF), and reranks candidates with a cross-encoder.
- **Self-Correcting Evaluation Loop**:
  - Decomposes multi-part questions into sub-queries.
  - Scores retrieved chunks for **relevance** (threshold `0.6`) and **coverage** (threshold `0.7`).
  - Automatically rewrites the query and widens the candidate pool (up to 2 retries / 3 total attempts) if evidence is insufficient.
  - Detects conflicting information across chunks before generating the final answer.
- **Persistent Chat**: Stores per-user, per-document conversation history in PostgreSQL.

## Tech Stack

- **Frontend**: React, TypeScript, Vite (`frontend/`)
- **Backend**: FastAPI, SQLAlchemy, Alembic (`backend/`)
- **Database**: PostgreSQL with `pgvector`
- **Object Storage**: Cloudflare R2 (`boto3`)
- **AI / Models (Cloudflare Workers AI)**:
  - Embeddings: `@cf/baai/bge-m3`
  - Reranker: `@cf/baai/bge-reranker-base`
  - LLM (Evaluation, Rewriting, Answer Generation): `@cf/meta/llama-3.3-70b-instruct-fp8-fast` *(configurable via `LLM_PROVIDER` / `CLOUDFLARE_LLM_MODEL`, with optional Gemini support)*

## Project Structure

```text
self-rag/
├── backend/
│   ├── alembic/                  # Database migrations
│   ├── app/
│   │   ├── api/routes/           # auth, documents, chat, queries
│   │   ├── auth/                 # JWT, password hashing, dependencies
│   │   ├── core/                 # Settings & environment config
│   │   ├── correction/           # Query decomposition, rewriting, expansion
│   │   ├── db/                   # SQLAlchemy session & models
│   │   ├── evaluation/           # Retrieval evaluator, conflict & evidence checks
│   │   ├── generation/           # LLM client, context builder, answer generator
│   │   ├── ingestion/            # PDF parser, normalizer, chunker, embedder, pipeline
│   │   ├── orchestration/        # Self-RAG loop & query tracing
│   │   ├── retrieval/            # Vector, lexical, hybrid (RRF), reranker
│   │   ├── schemas/              # Pydantic request/response schemas
│   │   ├── storage/              # Cloudflare R2 client
│   │   └── main.py               # FastAPI app & CORS setup
│   ├── tests/                    # Pytest unit & integration tests
│   └── requirements.txt
└── frontend/
    ├── src/
    │   ├── components/           # UI components
    │   ├── context/              # Auth context
    │   ├── pages/                # Auth, Dashboard, Documents, Chat
    │   ├── services/             # API client (api.ts)
    │   └── types/                # TypeScript interfaces
    ├── package.json
    └── vite.config.ts
```

## Local Setup

### 1. Backend

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create `backend/.env`:

```env
DATABASE_URL=postgresql+psycopg://user:password@host:5432/dbname
JWT_SECRET_KEY=your-secret-key
CORS_ORIGINS=http://localhost:5173,http://localhost:3000

# Cloudflare R2
R2_ACCESS_KEY_ID=your-r2-access-key
R2_SECRET_ACCESS_KEY=your-r2-secret-key
R2_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com
R2_BUCKET_NAME=your-bucket

# Cloudflare Workers AI
CLOUDFLARE_ACCOUNT_ID=your-cloudflare-account-id
CLOUDFLARE_API_TOKEN=your-cloudflare-api-token
CLOUDFLARE_LLM_MODEL=@cf/meta/llama-3.3-70b-instruct-fp8-fast
LLM_PROVIDER=cloudflare

# Optional: Google OAuth & Gemini
GOOGLE_CLIENT_ID=your-google-oauth-web-client-id.apps.googleusercontent.com
GEMINI_API_KEY=your-gemini-api-key
```

Run database migrations and start the API server on port `8009`:

```sh
alembic upgrade head
uvicorn app.main:app --reload --port 8009
```

### 2. Frontend

```sh
cd frontend
npm install
```

Create `frontend/.env`:

```env
VITE_API_URL=http://localhost:8009
VITE_GOOGLE_CLIENT_ID=your-google-oauth-web-client-id.apps.googleusercontent.com
```

Start the Vite dev server (`http://localhost:5173`):

```sh
npm run dev
```

*(Note: `vite.config.ts` also proxies `/health`, `/auth`, `/documents`, `/chat`, and `/queries` to `http://localhost:8009` when `VITE_API_URL` is omitted.)*

## API Endpoints

- `GET /health` — Health check
- `POST /auth/register`, `POST /auth/login`, `POST /auth/google`, `GET /auth/me` — Authentication
- `POST /documents/upload`, `GET /documents/`, `GET /documents/{id}`, `GET /documents/{id}/chunks` — Document management
- `POST /chat/`, `GET /chat/{document_id}/history`, `GET /chat/conversations` — Conversational RAG
- `POST /queries/search`, `POST /queries/hybrid`, `POST /queries/retrieve`, `POST /queries/answer` — Direct retrieval & full evaluation trace

## Running Tests & Checks

**Backend:**
```sh
cd backend
.venv/bin/python -m pytest -q
```

**Frontend:**
```sh
cd frontend
npm run build
npm run lint
```
