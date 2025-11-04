# app/api/routes/webhook_router.py
"""Webhook endpoints for Jira/Confluence events"""
from fastapi import APIRouter, Request, HTTPException
import structlog

logger = structlog.get_logger()
router = APIRouter()

@router.post("/jira")
async def jira_webhook(request: Request):
    """Handle Jira webhook events"""
    try:
        payload = await request.json()
        event_type = payload.get('webhookEvent')
        
        logger.info(f"Received Jira webhook: {event_type}")
        
        # Process webhook based on event type
        # Future: Sync to Pinecone, update cache, trigger workflows
        
        return {"status": "received", "event": event_type}
    except Exception as e:
        logger.error(f"Webhook processing failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))