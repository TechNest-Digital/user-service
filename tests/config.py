"""Единый источник тестовой конфигурации.

Значения читаются строго из переменных окружения. Их выставляет
``tests/conftest.py`` до импорта ``app``; production-дефолтов здесь нет.
"""

import os

# Postgres. Дефолтов специально нет: лучше упасть на старте,
# чем молча подключиться не к той базе.
POSTGRES_SERVER = os.environ["POSTGRES_SERVER"]
POSTGRES_PORT = int(os.environ["POSTGRES_PORT"])
POSTGRES_USER = os.environ["POSTGRES_USER"]
POSTGRES_PASSWORD = os.environ["POSTGRES_PASSWORD"]
POSTGRES_DB = os.environ["POSTGRES_DB"]

# Redis. Тесты сидят в отдельной базе (по умолчанию 1), приложение — в 0,
# чтобы не чистить и не читать его ключи.
REDIS_HOST = os.environ["REDIS_HOST"]
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
REDIS_DB = int(os.environ.get("TEST_REDIS_DB", "1"))
