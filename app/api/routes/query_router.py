"""
Query Router - Main API endpoint for user queries
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
import structlog
import uuid

from app.database.session import get_db
from app.core.langgraph_orchestrator import LangGraphOrchestrator
from app.database.models import AuditLog
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()

router = APIRouter()


class QueryRequest(BaseModel):
    """User query request model"""
    query: str = Field(..., description="Natural language query", min_length=1, max_length=5000)
    user_id: str = Field(..., description="User identifier")
    conversation_id: Optional[str] = Field(None, description="Conversation ID for context")
    confirmed: Optional[bool] = Field(False, description="Whether user confirmed the action")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Additional metadata")


class QueryResponse(BaseModel):
    """Query response model"""
    success: bool
    message: str
    data: Optional[Dict[str, Any]] = None
    needs_confirmation: Optional[bool] = False
    needs_clarification: Optional[bool] = False
    validation: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None


@router.post("/query", response_model=QueryResponse)
async def process_query(
    request: QueryRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Main endpoint for processing user queries
    
    This endpoint:
    1. Receives natural language queries from users
    2. Routes to the Orchestrator for processing
    3. Returns structured responses
    
    Example queries:
    - "Create a bug ticket for login issue with high priority"
    - "Update PROJ-123 assignee to John"
    - "What's in the current sprint?"
    - "Delete PROJ-456"
    """
    correlation_id = str(uuid.uuid4())
    
    logger.info(
        "Received query",
        user_id=request.user_id,
        conversation_id=request.conversation_id,
        correlation_id=correlation_id,
        query_preview=request.query[:100]
    )
    
    try:
        # Get LangGraph orchestrator from app state
        orchestrator: LangGraphOrchestrator = http_request.app.state.orchestrator
        
        # Process the query through LangGraph workflow
        result = await orchestrator.process_query(
            user_query=request.query,
            user_id=request.user_id,
            conversation_id=request.conversation_id,
            correlation_id=correlation_id,
            confirmed=request.confirmed
        )
        
        # Log to audit table
        await _log_to_audit(
            db=db,
            user_id=request.user_id,
            correlation_id=correlation_id,
            action="process_query",
            agent="orchestrator",
            status="success" if result.get('success') else "failure",
            request_data={'query': request.query},
            response_data=result,
            ip_address=http_request.client.host if http_request.client else None,
            user_agent=http_request.headers.get('user-agent')
        )
        
        return QueryResponse(**result)
        
    except Exception as e:
        logger.error(
            "Query processing failed",
            error=str(e),
            correlation_id=correlation_id,
            exc_info=True
        )
        
        # Log error to audit
        await _log_to_audit(
            db=db,
            user_id=request.user_id,
            correlation_id=correlation_id,
            action="process_query",
            agent="orchestrator",
            status="failure",
            request_data={'query': request.query},
            error_message=str(e),
            ip_address=http_request.client.host if http_request.client else None
        )
        
        raise HTTPException(
            status_code=500,
            detail={
                'error': 'Internal server error',
                'message': str(e),
                'correlation_id': correlation_id
            }
        )


@router.post("/confirm")
async def confirm_action(
    request: Request,
    user_id: str,
    conversation_id: str,
    confirmed: bool,
    db: AsyncSession = Depends(get_db)
):
    """
    Endpoint for confirming pending actions
    
    When an action requires confirmation, user must call this endpoint
    with confirmed=True, and we'll re-process the query with confirmed flag
    """
    correlation_id = str(uuid.uuid4())
    
    try:
        orchestrator: LangGraphOrchestrator = request.app.state.orchestrator
        
        # Get the last query from context
        from app.core.context_manager import ContextManager
        context_manager = ContextManager()
        context = await context_manager.get_context(user_id, conversation_id)
        last_query = context.get('last_query', '')
        
        if not last_query:
            raise HTTPException(status_code=400, detail="No pending action to confirm")
        
        # Re-process with confirmed flag
        result = await orchestrator.process_query(
            user_query=last_query,
            user_id=user_id,
            conversation_id=conversation_id,
            correlation_id=correlation_id,
            confirmed=confirmed
        )
        
        await _log_to_audit(
            db=db,
            user_id=user_id,
            correlation_id=correlation_id,
            action="confirm_action",
            agent="orchestrator",
            status="success",
            request_data={'confirmed': confirmed},
            response_data=result,
            ip_address=request.client.host if request.client else None
        )
        
        return result
        
    except Exception as e:
        logger.error(f"Confirmation handling failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/health")
async def health_check(request: Request):
    """Health check endpoint for the query service"""
    try:
        orchestrator: LangGraphOrchestrator = request.app.state.orchestrator
        status = await orchestrator.get_status()
        
        return {
            'status': 'healthy',
            'service': 'query_api',
            'orchestrator_status': status
        }
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return {
            'status': 'unhealthy',
            'error': str(e)
        }


async def _log_to_audit(
    db: AsyncSession,
    user_id: str,
    correlation_id: str,
    action: str,
    agent: str,
    status: str,
    request_data: Optional[Dict[str, Any]] = None,
    response_data: Optional[Dict[str, Any]] = None,
    error_message: Optional[str] = None,
    execution_time_ms: Optional[int] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None
):
    """Helper function to log to audit table"""
    try:
        audit_log = AuditLog(
            user_id=user_id,
            correlation_id=correlation_id,
            action=action,
            agent=agent,
            status=status,
            request_data=request_data or {},
            response_data=response_data or {},
            error_message=error_message,
            execution_time_ms=execution_time_ms,
            ip_address=ip_address,
            user_agent=user_agent
        )
        db.add(audit_log)
        await db.commit()
    except Exception as e:
        logger.error(f"Failed to log to audit: {e}")
        try:
            # Ensure the session is rolled back so the outer dependency cleanup
            # doesn't encounter a pending rollback state.
            await db.rollback()
        except Exception:
            # If rollback itself fails, log and continue - audit fails shouldn't break requests
            logger.exception("Failed to rollback audit DB session")
        # Don't raise - audit logging failure shouldn't break the request