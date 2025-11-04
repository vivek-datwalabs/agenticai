"""
FastAPI Application Entrypoint
Orchestrates the multi-agent system for organizational AI
"""
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
# import structlog

from app.api.routes import query_router, webhook_router, config_router, memory_router
from app.services.monitoring_service import LoggingMiddleware
from app.services.monitoring_service import AuthMiddleware
from app.services.monitoring_service import RequestTracerMiddleware
from app.database.session import init_db, close_db
from app.services.monitoring_service import MonitoringService
from app.utils.config_loader import ConfigLoader
from app.utils.logger import setup_logger
from app.core.langgraph_orchestrator import LangGraphOrchestrator

# Initialize structured logger
logger = setup_logger()

# Global instances
config_loader = ConfigLoader()
monitoring_service = MonitoringService()
orchestrator = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager"""
    logger.info("Starting Organizational AI System...")
    
    # Initialize database
    await init_db()
    logger.info("Database initialized")
    
    # Load configurations
    await config_loader.load_all_configs()
    logger.info("Configurations loaded")
    
    # Initialize orchestrator (LangGraph-based)
    global orchestrator
    orchestrator = LangGraphOrchestrator(config_loader)
    await orchestrator.initialize()
    app.state.orchestrator = orchestrator
    logger.info("LangGraph Orchestrator initialized")
    
    # Start monitoring service
    await monitoring_service.start()
    logger.info("Monitoring service started")
    
    logger.info("✅ System ready to accept requests")
    
    yield
    
    # Cleanup on shutdown
    logger.info("Shutting down Organizational AI System...")
    await monitoring_service.stop()
    await close_db()
    logger.info("System shutdown complete")


# Create FastAPI app
app = FastAPI(
    title="Organizational AI",
    description="Multi-Agent System for Jira, Confluence, Outlook Integration",
    version="1.0.0",
    lifespan=lifespan
)

# CORS Configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Custom Middlewares
app.add_middleware(RequestTracerMiddleware)
app.add_middleware(LoggingMiddleware)
app.add_middleware(AuthMiddleware)


# Include routers
app.include_router(query_router.router, prefix="/api/v1", tags=["Query"])
app.include_router(webhook_router.router, prefix="/api/v1/webhooks", tags=["Webhooks"])
app.include_router(config_router.router, prefix="/api/v1/config", tags=["Configuration"])
app.include_router(memory_router.router, prefix="/api/v1/memory", tags=["Memory"])


@app.get("/")
async def root():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "Organizational AI",
        "version": "1.0.0"
    }


@app.get("/health")
async def health_check():
    """Detailed health check"""
    health_status = await monitoring_service.get_health_status()
    return health_status


@app.get("/metrics")
async def metrics():
    """Prometheus metrics endpoint"""
    metrics_data = await monitoring_service.get_metrics()
    return metrics_data


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler"""
    logger.error(
        "Unhandled exception",
        exc_info=exc,
        path=request.url.path,
        method=request.method
    )
    
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "message": str(exc) if app.debug else "An unexpected error occurred",
            "correlation_id": getattr(request.state, "correlation_id", None)
        }
    )


if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,  # Set to False in production
        workers=4,
        log_config=None  # Use custom logger
    )