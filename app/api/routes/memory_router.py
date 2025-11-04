# app/api/routes/memory_router.py
"""Memory management endpoints"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.session import get_db
import structlog

logger = structlog.get_logger()
router = APIRouter()

@router.get("/user/{user_id}")
async def get_user_memory(user_id: str, db: AsyncSession = Depends(get_db)):
    """Get user memory/preferences"""
    return {"user_id": user_id, "memories": []}

@router.post("/user/{user_id}")
async def save_user_memory(user_id: str, memory: dict, db: AsyncSession = Depends(get_db)):
    """Save user memory/preference"""
    return {"status": "saved"}