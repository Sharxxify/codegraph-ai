"""FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.db.database import init_db
from app.api.repositories import router as repo_router
from app.api.routes import (
    ask_router,
    health_router,
    impact_router,
    insights_router,
    search_router,
)

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database tables on application startup."""
    logger.info("Initializing database...")
    init_db()
    logger.info("CodeGraph AI backend started.")
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="CodeGraph AI",
        description="AI-powered codebase intelligence with GraphRAG and change impact analysis.",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # CORS for local frontend dev (Vite default 5173, Lovable Vite 8080, CRA 3000)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list({
            settings.frontend_url,
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5174",
            "http://localhost:8080",
            "http://127.0.0.1:8080",
            "http://localhost:3000",
        }),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Routers
    app.include_router(repo_router)
    app.include_router(search_router)
    app.include_router(ask_router)
    app.include_router(impact_router)
    app.include_router(insights_router)
    app.include_router(health_router)

    return app


app = create_app()
