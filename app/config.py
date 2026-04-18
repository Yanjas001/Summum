from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Twilio credentials
    twilio_account_sid: str
    twilio_auth_token: str
    twilio_phone_number: str  # E.164 format, e.g. +33612345678

    # Anthropic
    anthropic_api_key: str

    # App
    base_url: str = "https://your-domain.ngrok.io"
    garage_name: str = "Garage Auto Pro"
    garage_phone: str = "+33 1 23 45 67 89"
    garage_address: str = "12 Rue de la Mécanique, 75001 Paris"

    # Database
    database_url: str = "sqlite:///./mechanic_agent.db"

    class Config:
        env_file = ".env"


settings = Settings()
