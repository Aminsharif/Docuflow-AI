"""API v1 route registration."""

from fastapi import APIRouter

from app.api.v1.routes import operations

api_router = APIRouter()
api_router.include_router(operations.router)
