
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from app.core.database import (
    connect_db,
    close_db,
    check_db_connection,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and shutdown."""

    # Startup: Initialize database connection pool
    connect_db()

    yield

    # Shutdown: Close database connection pool
    close_db()


app = FastAPI(
    title="Twiggy Genie API",
    description="AI-powered customer support and order management API",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/")
def root():
    return {
        "message": "Welcome to Twiggy Genie API",
        "status": "running",
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "Twiggy Genie API",
    }


@app.get("/health/db")
def database_health():
    if not check_db_connection():
        raise HTTPException(
            status_code=503,
            detail="Database connection failed",
        )

    return {
        "status": "healthy",
        "database": "connected",
    }
