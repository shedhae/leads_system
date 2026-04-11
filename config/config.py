from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DATABASE_URL: str
    ANTHROPIC_API_KEY: str
    OPENAI_API_KEY: str
    GOOGLE_API_KEY: str
    GROK_API_KEY: str
    OPENROUTER_API_KEY: str
    Qwen_API_KEY: str
    TAVILY_API_KEY: str
    HUBSPOT_API_KEY: str
    SENDGRID_API_KEY: str
    SENDER_EMAIL: str
    MAILTRAP_HOST: str
    MAILTRAP_PORT: str
    MAILTRAP_USER: str
    MAILTRAP_PASS: str
    CHROMA_DB_PATH: str
    APP_ENV: str
    BASE_URL: str
    
    # Agent 3: Contact Enrichment APIs
    APOLLO_API_KEY: str = ""  # Optional: Apollo contact search
    APIFY_API_TOKEN: str = ""  # Optional: Apify for LinkedIn scraping
    SCRAPINGBEE_API_KEY: str = ""  # Optional: ScrapingBee for web scraping
    SCRAPEDO_API_TOKEN: str = ""  # Optional: Scrape.do for proxy-based scraping

    class Config:
        env_file = ".env"

settings = Settings()

