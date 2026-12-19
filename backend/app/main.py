"""FastAPI application entry point for CashFlow Copilot."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import (
    customers,
    dashboard,
    documents,
    exceptions,
    health,
    invoices,
    payments,
    reconciliation,
    assistant,
    action_drafts,
)
from app.core.config import settings
from app.core.database import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "AI-assisted accounts receivable and payment intelligence backend. "
        "All financial calculations are performed deterministically by the "
        "backend; the AI assistant only explains retrieved data."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    print(f"[ERROR] {request.method} {request.url.path}: {exc!r}")
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


# Routers
app.include_router(health.router)
app.include_router(invoices.router)
app.include_router(customers.router)
app.include_router(payments.router)
app.include_router(reconciliation.router)
app.include_router(exceptions.router)
app.include_router(dashboard.router)
app.include_router(documents.router)
app.include_router(assistant.router)
app.include_router(action_drafts.router)
