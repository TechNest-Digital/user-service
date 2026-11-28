from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request

from app.cache.client import close_redis, wait_for_redis
from app.database.db import wait_for_db
from app.routers.auth import router as auth_router
from app.routers.exception_handlers import setup_exception_handlers
from app.routers.session import router as sessions_router
from app.routers.account import router as account_router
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
api.include_router(auth_router)
api.include_router(account_router)
api.include_router(sessions_router)
app.include_router(api)
setup_exception_handlers(app)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    req_id = set_request_id()
    response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    return response
