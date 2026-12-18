from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')

    local_llm_base_url: str = 'http://localhost:11434/v1'
    local_llm_model: str = Field(default='inkling-2-mini', min_length=1)
    local_llm_timeout: float = Field(default=120, gt=0)
    data_dir: Path = Path('data')

    @field_validator('local_llm_base_url')
    @classmethod
    def require_loopback(cls, value: str) -> str:
        url = urlsplit(value)
        if (url.scheme not in {'http', 'https'} or url.hostname not in {'localhost', '127.0.0.1', '::1'}
                or url.username or url.query or url.fragment or '\\' in value):
            raise ValueError('Use a loopback Ollama or llama.cpp URL.')
        return value.rstrip('/')


settings = Settings()
