from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request

from app.cache.client import close_redis, wait_for_redis
from app.database.db import wait_for_db
from app.utils.context_for_middleware import set_request_id
from app.utils.logger import logger, setup_logger


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logger()
    logger.info("Starting TechNest backend")
    await wait_for_db()
    await wait_for_redis()
    yield
    logger.info("Shutting down TechNest backend")
    await close_redis()


app = FastAPI(title="TechNest API", version="1.0.0", lifespan=lifespan)
api = APIRouter(prefix="/api/v1")


# Middleware для Request ID + сквозная трассировка
@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    req_id = set_request_id()
    response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    return response
