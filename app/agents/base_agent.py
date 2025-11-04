"""
Base Agent - Abstract base class for all agents
"""
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
import structlog
from datetime import datetime

logger = structlog.get_logger()


class BaseAgent(ABC):
    """Base class for all agents with common functionality"""
    
    def __init__(self, adapter: Any, config: Dict[str, Any]):
        """
        Initialize base agent
        
        Args:
            adapter: API adapter (e.g., JiraAdapter)
            config: Agent configuration
        """
        self.adapter = adapter
        self.config = config
        self.agent_name = self.__class__.__name__
        
    @abstractmethod
    async def execute(
        self,
        parameters: Dict[str, Any],
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """
        Execute the agent's primary function
        
        Args:
            parameters: Execution parameters
            user_id: User identifier
            correlation_id: Request correlation ID
            
        Returns:
            Execution result dictionary
        """
        pass
    
    def _validate_required_params(
        self,
        parameters: Dict[str, Any],
        required_fields: list
    ) -> tuple[bool, list]:
        """
        Validate required parameters
        
        Args:
            parameters: Parameters to validate
            required_fields: List of required field names
            
        Returns:
            (is_valid, missing_fields)
        """
        missing = [
            field for field in required_fields
            if field not in parameters or parameters[field] is None
        ]
        
        return len(missing) == 0, missing
    
    def _create_success_response(
        self,
        message: str,
        data: Any,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Create a standardized success response"""
        return {
            'success': True,
            'message': message,
            'data': data,
            'metadata': {
                'agent': self.agent_name,
                'timestamp': datetime.utcnow().isoformat(),
                **(metadata or {})
            }
        }
    
    def _create_error_response(
        self,
        message: str,
        error: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Create a standardized error response"""
        return {
            'success': False,
            'message': message,
            'error': error,
            'metadata': {
                'agent': self.agent_name,
                'timestamp': datetime.utcnow().isoformat(),
                **(metadata or {})
            }
        }
    
    def _log_execution(
        self,
        action: str,
        parameters: Dict[str, Any],
        correlation_id: str,
        result: Optional[str] = None
    ):
        """Log agent execution"""
        logger.info(
            f"{self.agent_name} execution",
            action=action,
            parameters=parameters,
            correlation_id=correlation_id,
            result=result
        )
    
    def _sanitize_parameters(
        self,
        parameters: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Remove None values and empty strings from parameters"""
        return {
            k: v for k, v in parameters.items()
            if v is not None and v != ''
        }