import os

# env нужен до импорта app: Settings() читает окружение в момент импорта,
# иначе тесты подхватят dev-значения из .env.
os.environ.setdefault("PROD_MODE", "false")
os.environ.setdefault("POSTGRES_SERVER", "user-database")
os.environ.setdefault("REDIS_HOST", "user-redis")
os.environ.setdefault("POSTGRES_DB", "user_db")
os.environ.setdefault("POSTGRES_USER", "user_user")
os.environ.setdefault("POSTGRES_PASSWORD", "user_pass")
os.environ.setdefault("POSTGRES_PORT", "5432")

# И только теперь можно импортировать приложение и тестовые утилиты.
import pytest  # noqa: E402
from loguru import logger  # noqa: E402

from tests.factories import make_token  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _silence_loguru():
    # Убираем дефолтный вывод loguru, чтобы логи приложения не мешали pytest.
    logger.remove()
    yield
    logger.remove()


@pytest.fixture
def logs():
    # Складываем сюда все записи логов, включая debug: в тестах они тоже важны.
    records = []
    handler_id = logger.add(lambda message: records.append(message.record), level=0)
    yield records
    logger.remove(handler_id)


@pytest.fixture
def token_dto():
    # Чистый DTO для unit-тестов: ни Postgres, ни Redis тут не нужны.
    return make_token()
