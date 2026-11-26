from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.auth import router as auth_router
from app.api.routes.documents import router as documents_router
from app.api.routes.queries import router as queries_router
from app.api.routes.chat import router as chat_router
from app.core.config import settings

app = FastAPI(
    title="Self-Correcting RAG",
    description="Evaluation-driven Retrieval-Augmented Generation system",
    version="0.2.0",
)

# Parse explicit CORS origins from settings
raw_origins = settings.CORS_ORIGINS or ""
allowed_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
if not allowed_origins:
    allowed_origins = ["http://localhost:5173", "http://localhost:3000","https://self-rag-b92g.vercel.app"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(documents_router)
app.include_router(queries_router)
app.include_router(chat_router)


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "self-correcting-rag",
    }
