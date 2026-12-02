import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    DATABASE_URL = os.getenv("DATABASE_URL")
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID")
    R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY")
    R2_ENDPOINT_URL = os.getenv("R2_ENDPOINT_URL")
    R2_BUCKET_NAME = os.getenv("R2_BUCKET_NAME")

    # Cloudflare Workers AI
    CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN")
    CLOUDFLARE_EMBEDDING_MODEL = os.getenv(
        "CLOUDFLARE_EMBEDDING_MODEL", "@cf/baai/bge-m3"
    )
    CLOUDFLARE_RERANKER_MODEL = os.getenv(
        "CLOUDFLARE_RERANKER_MODEL", "@cf/baai/bge-reranker-base"
    )
    CLOUDFLARE_LLM_MODEL = os.getenv(
        "CLOUDFLARE_LLM_MODEL", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    )
    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "cloudflare")

    # CORS
    CORS_ORIGINS = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:3000,https://self-rag-b92g.vercel.app",
    )

    # Auth
    JWT_SECRET_KEY = os.getenv(
        "JWT_SECRET_KEY",
        "change-me-in-production-use-a-real-secret",
    )
    ACCESS_TOKEN_EXPIRE_MINUTES = int(
        os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "1440")
    )
    GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")

    def validate_cloudflare_credentials(self) -> None:
        """Validate that Cloudflare credentials are configured."""
        if not self.CLOUDFLARE_ACCOUNT_ID or not self.CLOUDFLARE_ACCOUNT_ID.strip():
            raise RuntimeError(
                "CLOUDFLARE_ACCOUNT_ID is missing. Please set it in your environment."
            )
        if not self.CLOUDFLARE_API_TOKEN or not self.CLOUDFLARE_API_TOKEN.strip():
            raise RuntimeError(
                "CLOUDFLARE_API_TOKEN is missing. Please set it in your environment."
            )


settings = Settings()
