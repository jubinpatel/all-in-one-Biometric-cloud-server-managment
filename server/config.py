from urllib.parse import quote_plus
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "PyDahua Biometric Cloud Manager"
    APP_ENV: str = "production"
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    DB_ENGINE: str = "mssql"  # 'mssql' or 'sqlite'
    MSSQL_HOST: str = "127.0.0.1"
    MSSQL_PORT: int = 1433
    MSSQL_DB: str = "PyDahuaBiometric"
    MSSQL_USER: str = "sa"
    MSSQL_PASSWORD: str = "YourStrong@Passw0rd!"
    MSSQL_ODBC_DRIVER: str = "ODBC Driver 18 for SQL Server"
    MSSQL_ENCRYPT: str = "yes"
    MSSQL_TRUST_CERT: str = "yes"
    SQLITE_URL: str = "sqlite:///./pydahua_local.db"

    FERNET_KEY: str = "8kPqW5mH9vT3xR2nL7jF4cB6yZ1aQ0sE9uI3oP5wK8M="
    JWT_SECRET_KEY: str = "change-this-super-secret-jwt-key-in-production-2026"
    JWT_EXPIRE_MINUTES: int = 720

    DEFAULT_ADMIN_USER: str = "admin"
    DEFAULT_ADMIN_PASSWORD: str = "Admin@12345"

    WORKER_THREADS: int = 30
    HEARTBEAT_INTERVAL_SEC: int = 30
    PUNCH_SYNC_INTERVAL_SEC: int = 120
    DEFAULT_INITIAL_LOOKBACK_DAYS: int = 7
    DEVICE_CONNECT_TIMEOUT_SEC: float = 3.0
    DEVICE_READ_TIMEOUT_SEC: float = 12.0

    DAHUA_WEBHOOK_TOKEN: str = "replace-with-webhook-token"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def sqlalchemy_database_uri(self) -> str:
        if self.DB_ENGINE.lower() == "sqlite":
            return self.SQLITE_URL
        odbc_conn = (
            f"DRIVER={{{self.MSSQL_ODBC_DRIVER}}};"
            f"SERVER={self.MSSQL_HOST},{self.MSSQL_PORT};"
            f"DATABASE={self.MSSQL_DB};"
            f"UID={self.MSSQL_USER};"
            f"PWD={self.MSSQL_PASSWORD};"
            f"Encrypt={self.MSSQL_ENCRYPT};"
            f"TrustServerCertificate={self.MSSQL_TRUST_CERT};"
        )
        return f"mssql+pyodbc:///?odbc_connect={quote_plus(odbc_conn)}"


settings = Settings()
