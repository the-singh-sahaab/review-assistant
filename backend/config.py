from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')

    local_llm_base_url: str = 'http://localhost:11434/v1'
    local_llm_model: str = Field(default='qwen3-vl:4b-instruct', min_length=1)
    local_llm_timeout: float = Field(default=120, gt=0)
    # Blank means: use the chat model if it can see images, else any installed model that can.
    local_vision_model: str = ''
    # Ollama model that embeds text for search. Blank uses the small built-in MiniLM instead, as does
    # any setup without Ollama. Changing it re-indexes the library at the next start.
    text_model: str = 'embeddinggemma:300m'
    # Reloading weights costs far more than generating an answer, so keep them resident.
    model_keep_alive: str = '30m'
    data_dir: Path = Path('data')
    # Papers indexed in parallel. 0 indexes inside the upload request (tests, tiny hosts).
    index_workers: int = Field(default=3, ge=0, le=8)
    image_model_dir: Path = Path.home() / '.cache' / 'litflow' / 'siglip-384'
    pilot: bool = False
    app_origin: str = 'http://localhost:8080'
    supabase_url: str = ''
    supabase_publishable_key: str = ''
    database_url: SecretStr = SecretStr('')
    pilot_emails: str = ''
    daily_generations: int = Field(default=40, ge=1)
    container_ollama: bool = False
    ollama_service_url: str = ''
    # Extra Host headers for split hosting (backend domain differs from APP_ORIGIN).
    allowed_hosts: str = ''

    @field_validator('local_llm_base_url')
    @classmethod
    def require_loopback(cls, value: str) -> str:
        url = urlsplit(value)
        if (url.scheme not in {'http', 'https'} or url.hostname not in {'localhost', '127.0.0.1', '::1'}
                or url.username or url.query or url.fragment or '\\' in value):
            raise ValueError('Use a loopback Ollama or llama.cpp URL.')
        return value.rstrip('/')

    @field_validator('app_origin')
    @classmethod
    def require_origin(cls, value: str) -> str:
        url = urlsplit(value.strip())
        if (url.scheme not in {'http', 'https'} or not url.hostname or url.username or url.password
                or url.path not in {'', '/'} or url.query or url.fragment or '\\' in value):
            raise ValueError('APP_ORIGIN must be an http(s) origin, for example https://litflow.example.com.')
        return f'{url.scheme.lower()}://{url.netloc.lower()}'

    @field_validator('supabase_url')
    @classmethod
    def require_supabase_url(cls, value: str) -> str:
        if not value.strip():
            return ''
        url = urlsplit(value.strip().rstrip('/'))
        if (url.scheme != 'https' or not url.hostname or url.username or url.password
                or url.path not in {'', '/'} or url.query or url.fragment or '\\' in value):
            raise ValueError('SUPABASE_URL must be the https project URL from Supabase.')
        return f'https://{url.netloc.lower()}'

    @field_validator('ollama_service_url')
    @classmethod
    def require_ollama_service_url(cls, value: str) -> str:
        value = value.strip().rstrip('/')
        if not value:
            return ''
        url = urlsplit(value)
        if (url.scheme not in {'http', 'https'} or not url.hostname or url.username or url.password
                or url.path != '/v1' or url.query or url.fragment or '\\' in value):
            raise ValueError('OLLAMA_SERVICE_URL must include /v1, for example http://ollama:11434/v1.')
        return value


settings = Settings()
