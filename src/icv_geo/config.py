"""Configuração somente por ambiente; segredos nunca entram no manifesto."""

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    database_url: str | None = field(default=None, repr=False)
    log_level: str = "INFO"

    @classmethod
    def from_env(cls):
        level = os.getenv("ICV_LOG_LEVEL", "INFO").upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("ICV_LOG_LEVEL inválido")
        return cls(os.getenv("ICV_DATABASE_URL"), level)
