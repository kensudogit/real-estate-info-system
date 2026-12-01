from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import ai, core, insights, money, work
from app.common import ApiError
from app.config import get_settings
from app.db import init_db, session_factory


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO)
    init_db()
    if get_settings().seed_demo_data:
        from app.demo import seed

        with session_factory()() as db:
            seed(db)
    yield


app = FastAPI(title="不動産情報システム PoC", version="0.1.0", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000)  # 一覧・分析の JSON を圧縮して転送量を減らす
app.include_router(core.router)
app.include_router(money.router)
app.include_router(insights.router)
app.include_router(ai.router)
app.include_router(work.router)


@app.middleware("http")
async def request_id(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Request-Id"] = request.headers.get("x-request-id") or uuid.uuid4().hex
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(ApiError)
async def api_error(_: Request, exc: ApiError):
    return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}})


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    errs = [{"loc": e.get("loc"), "msg": e.get("msg")} for e in exc.errors()]  # 入力値（個人情報を含みうる）は返さない
    return JSONResponse(status_code=422, content={"error": {"code": "VALIDATION_ERROR", "message": "入力が正しくありません", "details": {"errors": errs}}})


@app.get("/healthz")
def healthz():
    return {"ok": True}
