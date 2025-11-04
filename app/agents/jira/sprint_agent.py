# app/agents/jira/sprint_agent.py
"""Jira Sprint Agent - Handles sprint-related operations"""
from typing import Dict, Any
import structlog
from app.agents.base_agent import BaseAgent
from app.adapters.jira_adapter import JiraAdapter

logger = structlog.get_logger()

class SprintAgent(BaseAgent):
    """Agent responsible for sprint operations"""
    
    def __init__(self, adapter: JiraAdapter, config: Dict[str, Any]):
        super().__init__(adapter, config)
        self.sprint_config = config.get('sub_agents', {}).get('sprint', {})
        
    async def execute(
        self,
        parameters: Dict[str, Any],
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """Execute sprint-related operations"""
        try:
            self._log_execution("sprint_operation", parameters, correlation_id)
            
            operation = parameters.get('operation', 'get_current')
            board_id = parameters.get('board_id')
            
            if operation == 'get_current' and board_id:
                sprint_data = await self.adapter.get_current_sprint(board_id)
                
                if sprint_data:
                    return self._create_success_response(
                        message=f"Retrieved current sprint: {sprint_data.get('sprint_name')}",
                        data=sprint_data,
                        metadata={'correlation_id': correlation_id, 'action': 'get_current_sprint'}
                    )
                else:
                    return self._create_success_response(
                        message="No active sprint found",
                        data={'sprint': None},
                        metadata={'correlation_id': correlation_id}
                    )
            else:
                return self._create_error_response(
                    "Invalid sprint operation or missing board_id",
                    error="INVALID_OPERATION"
                )
                
        except Exception as e:
            logger.error(f"Sprint operation failed: {e}", correlation_id=correlation_id, exc_info=True)
            return self._create_error_response("Sprint operation failed", error=str(e), metadata={'correlation_id': correlation_id})