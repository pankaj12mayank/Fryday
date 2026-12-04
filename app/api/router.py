"""Aggregate FastAPI API router."""

from fastapi import APIRouter

from app.api import auth, dashboards, employees, evaluations, operations, organization, reports, schedules, system, tasks, uploads, config_center, mcp

api_router = APIRouter(prefix="/api")
api_router.include_router(system.router)
api_router.include_router(auth.router)
api_router.include_router(organization.router)
api_router.include_router(employees.router)
api_router.include_router(uploads.router)
api_router.include_router(tasks.router)
api_router.include_router(evaluations.router)
api_router.include_router(operations.router)
api_router.include_router(dashboards.router)
api_router.include_router(reports.router)
api_router.include_router(schedules.router)
api_router.include_router(config_center.router)
api_router.include_router(mcp.router)
