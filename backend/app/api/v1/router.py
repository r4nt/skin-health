from fastapi import APIRouter

from app.api.v1 import analysis, captures, cv, episodes, exports, people, spots, tools

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(tools.router)
api_router.include_router(people.router)
api_router.include_router(spots.router)
api_router.include_router(captures.router)
api_router.include_router(cv.router)
api_router.include_router(analysis.router)
api_router.include_router(exports.router)
api_router.include_router(episodes.router)
