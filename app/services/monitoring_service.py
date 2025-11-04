# app/services/monitoring_service.py
"""Monitoring and health check service"""
import asyncio
from typing import Dict, Any
import structlog
from datetime import datetime
from app.database.session import DatabaseManager

logger = structlog.get_logger()

class MonitoringService:
    """Monitors system health and metrics"""
    
    def __init__(self):
        self.db_manager = DatabaseManager()
        self.metrics = {
            'requests_total': 0,
            'requests_success': 0,
            'requests_failed': 0,
            'avg_response_time_ms': 0
        }
        self._running = False
    
    async def start(self):
        """Start monitoring service"""
        self._running = True
        logger.info("Monitoring service started")
    
    async def stop(self):
        """Stop monitoring service"""
        self._running = False
        logger.info("Monitoring service stopped")
    
    async def get_health_status(self) -> Dict[str, Any]:
        """Get system health status"""
        db_healthy = await self.db_manager.health_check()
        
        return {
            'status': 'healthy' if db_healthy else 'degraded',
            'timestamp': datetime.utcnow().isoformat(),
            'components': {
                'database': 'healthy' if db_healthy else 'unhealthy',
                'api': 'healthy'
            }
        }
    
    async def get_metrics(self) -> Dict[str, Any]:
        """Get system metrics"""
        return self.metrics
    
    def record_request(self, success: bool, response_time_ms: float):
        """Record a request metric"""
        self.metrics['requests_total'] += 1
        if success:
            self.metrics['requests_success'] += 1
        else:
            self.metrics['requests_failed'] += 1
        
        # Update average response time
        total = self.metrics['requests_total']
        current_avg = self.metrics['avg_response_time_ms']
        self.metrics['avg_response_time_ms'] = (current_avg * (total - 1) + response_time_ms) / total


# app/api/middlewares/logging_middleware.py
"""Logging middleware for requests"""
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
import structlog
import time

logger = structlog.get_logger()

class LoggingMiddleware(BaseHTTPMiddleware):
    """Logs all HTTP requests and responses"""
    
    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        
        logger.info(
            "Request started",
            method=request.method,
            path=request.url.path,
            client=request.client.host if request.client else None
        )
        
        response = await call_next(request)
        
        duration = (time.time() - start_time) * 1000
        
        logger.info(
            "Request completed",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=round(duration, 2)
        )
        
        return response


# app/api/middlewares/request_tracer.py
"""Request tracing middleware"""
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
import uuid

class RequestTracerMiddleware(BaseHTTPMiddleware):
    """Adds correlation ID to requests"""
    
    async def dispatch(self, request: Request, call_next):
        correlation_id = request.headers.get('X-Correlation-ID', str(uuid.uuid4()))
        request.state.correlation_id = correlation_id
        
        response = await call_next(request)
        response.headers['X-Correlation-ID'] = correlation_id
        
        return response


# app/api/middlewares/auth_middleware.py
"""Authentication middleware"""
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
import structlog

logger = structlog.get_logger()

class AuthMiddleware(BaseHTTPMiddleware):
    """Basic authentication middleware - extend as needed"""
    
    async def dispatch(self, request: Request, call_next):
        # Skip auth for health check endpoints
        if request.url.path in ['/health', '/metrics', '/']:
            return await call_next(request)
        
        # Add authentication logic here
        # For now, we'll pass through all requests
        # In production, validate JWT tokens, API keys, etc.
        
        return await call_next(request)