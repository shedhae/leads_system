from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DATABASE_URL: str

    # ── JWT Auth ────────────────────────────────────────────────────────────────
    # Generate a strong secret with: python -c "import secrets; print(secrets.token_hex(32))"
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    # Token lifetime in minutes — 1440 = 24 hours
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # ── CORS ────────────────────────────────────────────────────────────────────
    # Comma-separated list of allowed origins, e.g. "http://localhost:3000,https://myapp.com"
    CORS_ORIGINS: str = "http://localhost:3000"

    # ── Webhook auth ────────────────────────────────────────────────────────────
    # Basic-Auth credentials Postmark must send on the inbound webhook.
    # Leave both empty in dev to disable verification (a warning will be logged).
    POSTMARK_WEBHOOK_USER: str = ""
    POSTMARK_WEBHOOK_PASS: str = ""

    ANTHROPIC_API_KEY: str
    OPENAI_API_KEY: str
    GOOGLE_API_KEY: str
    GROK_API_KEY: str
    OPENROUTER_API_KEY: str
    Qwen_API_KEY: str
    TAVILY_API_KEY: str
    HUBSPOT_API_KEY: str = ""
    SENDER_EMAIL: str
    MAILTRAP_HOST: str
    MAILTRAP_PORT: str
    MAILTRAP_USER: str
    MAILTRAP_PASS: str
    CHROMA_DB_PATH: str
    APP_ENV: str
    BASE_URL: str
    
    # Agent 3: Contact Enrichment APIs
    APOLLO_API_KEY: str = ""
    APIFY_API_TOKEN: str = ""
    SCRAPINGBEE_API_KEY: str = ""
    SCRAPEDO_API_TOKEN: str = ""
    HUNTER_API_KEY: str = ""
    ABSTRACT_EMAIL_API_KEY: str = ""

    # Sequence Sender — Postmark (sequence_sender_service.py)
    POSTMARK_API_TOKEN: str = ""
    REDIS_URL: str = "redis://localhost:6379/0"

    # Sequence Sender — IMAP/SMTP (sequence_sender2.py)
    # SMTP — outbound sending
    SMTP_HOST: str = ""
    SMTP_PORT: str = "587"        # 587 = STARTTLS, 465 = SSL
    SMTP_USER: str = ""
    SMTP_PASS: str = ""
    SMTP_USE_STARTTLS: str = "true"   # "true" → STARTTLS on port 587; "false" → direct SSL

    # IMAP — reply polling
    IMAP_HOST: str = ""
    IMAP_PORT: str = "993"        # 993 = IMAP over SSL (standard)
    IMAP_USER: str = ""
    IMAP_PASS: str = ""
    IMAP_MAILBOX: str = "INBOX"   # folder to watch for replies
    IMAP_POLL_INTERVAL: str = "120"  # seconds between polls (Celery beat)

    class Config:
        env_file = ".env"
        # Allow unknown env vars (e.g. DATABASE_URL_DOCKER, used only by
        # docker-compose to rewrite the DB host for containers — not consumed
        # by the Python app).
        extra = "ignore"

settings = Settings()

